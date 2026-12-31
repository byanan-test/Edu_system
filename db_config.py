"""MySQL 数据库连接配置：由服务端统一加载，数据库凭据不经过浏览器。

优先级：环境变量 > 项目根目录的 db_secret.json（已加入 .gitignore）> 默认值。
    MYSQL_HOST / MYSQL_PORT / MYSQL_USER / MYSQL_PASSWORD / MYSQL_CHARSET / MYSQL_DATABASE

db_secret.json 示例（可只写需要覆盖的字段）：
    {"user": "cms_app", "password": "数据库密码"}

这样网页端只负责应用账号登录（users 表），MySQL 账号密码只留在服务端：
既可以用环境变量临时传入，也可以写进本地凭据文件，或由启动脚本在终端提示输入。
"""

import json
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
SECRET_FILE = PROJECT_ROOT / "db_secret.json"

# 配置字段 -> 对应环境变量
_ENV_KEYS = {
    "host": "MYSQL_HOST",
    "port": "MYSQL_PORT",
    "user": "MYSQL_USER",
    "password": "MYSQL_PASSWORD",
    "charset": "MYSQL_CHARSET",
}

DEFAULT_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "",
    "charset": "utf8mb4",
}
DEFAULT_DB_NAME = "student_cms"


def _read_secret_file(path):
    """读取本地凭据文件；不存在、不是合法 JSON 对象时返回空字典。"""
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except OSError:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _to_port(value, default):
    try:
        port = int(value)
    except (TypeError, ValueError):
        return default
    return port if 1 <= port <= 65535 else default


def load_db_config(env=None, secret_file=None):
    """合并环境变量与本地凭据文件，返回可直接传给 pymysql 的连接配置。"""
    env = os.environ if env is None else env
    secret = _read_secret_file(SECRET_FILE if secret_file is None else secret_file)
    config = dict(DEFAULT_CONFIG)
    for key, env_name in _ENV_KEYS.items():
        env_value = env.get(env_name)
        if env_value:
            config[key] = env_value
            continue
        secret_value = secret.get(key)
        if secret_value not in (None, ""):
            config[key] = secret_value
    config["port"] = _to_port(config["port"], DEFAULT_CONFIG["port"])
    return config


def load_db_name(env=None, secret_file=None):
    """数据库名：MYSQL_DATABASE > db_secret.json 的 database 字段 > student_cms。"""
    env = os.environ if env is None else env
    secret = _read_secret_file(SECRET_FILE if secret_file is None else secret_file)
    name = env.get("MYSQL_DATABASE") or secret.get("database")
    return str(name) if name else DEFAULT_DB_NAME


DB_CONFIG = load_db_config()
DB_NAME = load_db_name()
