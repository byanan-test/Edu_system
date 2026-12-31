"""进程级数据库运行时：服务端统一持有 DatabaseManager。

MySQL 连接由服务端在启动时按 db_config 的配置（环境变量 / db_secret.json /
终端输入）建立并初始化，整个服务进程共享同一个 DatabaseManager（每次查询自行
开关连接）。Web 登录只验证应用账号，会话与请求上下文都不再保存数据库密码。
"""

import getpass
import threading

from database import DatabaseManager
from db_config import DB_CONFIG, DB_NAME

_database = None
_lock = threading.Lock()


def set_database(db):
    """设置进程共享的数据库管理器（服务启动或测试注入）。"""
    global _database
    with _lock:
        _database = db


def get_database():
    """返回当前共享的数据库管理器；尚未初始化时为 None。"""
    return _database


def resolve_database(handler=None):
    """取本次请求使用的数据库：优先处理器自身的 database，其次进程共享实例。"""
    db = getattr(handler, "database", None)
    if db is not None:
        return db
    return get_database()


def prompt_db_password(user):
    """在服务启动的终端中提示输入 MySQL 密码（不回显、不落盘）。"""
    return getpass.getpass(f"请输入 MySQL 用户 {user} 的密码（直接回车表示空密码）：")


def open_database(config=None, db_name=None, password_prompt=None):
    """按服务端配置连接并初始化数据库，成功后设为共享实例并返回。"""
    settings = dict(DB_CONFIG if config is None else config)
    if not settings.get("password"):
        prompt = password_prompt or prompt_db_password
        settings["password"] = prompt(settings.get("user", "root"))
    db = DatabaseManager(settings, db_name or DB_NAME)
    db.init_database()
    set_database(db)
    return db
