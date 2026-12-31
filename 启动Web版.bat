@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动教务管理系统 Web Demo...
echo 如未配置数据库密码（环境变量 MYSQL_PASSWORD 或 db_secret.json），请按提示在窗口中输入 MySQL 密码。
echo 浏览器会自动打开，关闭本窗口即可停止服务。
".venv\Scripts\python.exe" web\web_app.py
pause
