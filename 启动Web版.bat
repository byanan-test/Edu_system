@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动教务管理系统 Web Demo...
echo 浏览器会自动打开，关闭本窗口即可停止服务。
".venv\Scripts\python.exe" web\web_app.py
pause
