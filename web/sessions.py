"""登录会话存储：进程内存态、2 小时滑动过期。

会话中保存当前请求使用的 DatabaseManager（及其连接配置）和已序列化的用户字典。
MySQL 密码只存在于当前服务进程内存中，不会写入磁盘。

Web 服务使用 ThreadingHTTPServer 并发处理请求，多个线程会同时读写 SESSIONS，
因此所有访问都通过模块级可重入锁串行化，避免迭代时字典被修改或计数丢失。
"""

import secrets
import threading
import time

# token -> {db, config, user, expires_at}
SESSIONS = {}
SESSION_TTL = 2 * 60 * 60

# 保护 SESSIONS 的并发读写；使用可重入锁，便于 resolve_session 等函数内部复用
_SESSIONS_LOCK = threading.RLock()


def cleanup_sessions(now=None):
    """清理已过期的会话。"""
    now = time.time() if now is None else now
    with _SESSIONS_LOCK:
        expired_keys = [key for key, session in SESSIONS.items() if session.get("expires_at", 0) <= now]
        for key in expired_keys:
            SESSIONS.pop(key, None)


def create_session(db, config, user):
    """为登录成功的用户创建会话并返回 token。"""
    token = secrets.token_hex(24)
    with _SESSIONS_LOCK:
        SESSIONS[token] = {
            "db": db,
            "config": config,
            "user": user,
            "expires_at": time.time() + SESSION_TTL,
        }
    return token


def resolve_session(token):
    """读取会话并处理过期；每次访问刷新过期时间（滑动过期）。"""
    now = time.time()
    with _SESSIONS_LOCK:
        cleanup_sessions(now)
        session = SESSIONS.get(token)
        if session is None:
            return None
        if session.get("expires_at", 0) <= now:
            SESSIONS.pop(token, None)
            return None
        session["expires_at"] = now + SESSION_TTL
        return session


def drop_session(token):
    """注销单个会话。"""
    with _SESSIONS_LOCK:
        SESSIONS.pop(token, None)


def drop_user_sessions(user_id, keep_token=None):
    """使某个账号的已有会话全部失效；keep_token 指定的当前会话可保留。"""
    with _SESSIONS_LOCK:
        for key, session in list(SESSIONS.items()):
            if key != keep_token and session.get("user", {}).get("id") == user_id:
                SESSIONS.pop(key, None)


def refresh_user_sessions(user_id, user_data):
    """当账号资料变化时，同步刷新该账号所有在线会话中的用户信息。"""
    with _SESSIONS_LOCK:
        for session in SESSIONS.values():
            if session.get("user", {}).get("id") == user_id:
                session["user"] = user_data
