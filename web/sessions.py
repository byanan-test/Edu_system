"""登录会话存储：进程内存态、2 小时滑动过期。

会话中保存当前请求使用的 DatabaseManager（及其连接配置）和已序列化的用户字典。
MySQL 密码只存在于当前服务进程内存中，不会写入磁盘。
"""

import secrets
import time

# token -> {db, config, user, expires_at}
SESSIONS = {}
SESSION_TTL = 2 * 60 * 60


def cleanup_sessions(now=None):
    """清理已过期的会话。"""
    now = time.time() if now is None else now
    expired_keys = [key for key, session in SESSIONS.items() if session.get("expires_at", 0) <= now]
    for key in expired_keys:
        SESSIONS.pop(key, None)


def create_session(db, config, user):
    """为登录成功的用户创建会话并返回 token。"""
    token = secrets.token_hex(24)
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
    SESSIONS.pop(token, None)


def drop_user_sessions(user_id, keep_token=None):
    """使某个账号的已有会话全部失效；keep_token 指定的当前会话可保留。"""
    for key, session in list(SESSIONS.items()):
        if key != keep_token and session.get("user", {}).get("id") == user_id:
            SESSIONS.pop(key, None)


def refresh_user_sessions(user_id, user_data):
    """当账号资料变化时，同步刷新该账号所有在线会话中的用户信息。"""
    for session in SESSIONS.values():
        if session.get("user", {}).get("id") == user_id:
            session["user"] = user_data
