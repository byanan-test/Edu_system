"""MySQL 数据库连接配置。

默认连接本机 MySQL。密码不直接写在代码中：
1. 运行 init_db.py 时在弹窗或终端中临时输入；
2. 也可以先设置环境变量 MYSQL_PASSWORD，再启动程序。
"""

import os


DB_CONFIG = {
    "host": os.getenv("MYSQL_HOST", "localhost"),
    "port": int(os.getenv("MYSQL_PORT", "3306")),
    "user": os.getenv("MYSQL_USER", "root"),
    "password": os.getenv("MYSQL_PASSWORD", ""),
    "charset": "utf8mb4",
}

DB_NAME = "student_cms"
