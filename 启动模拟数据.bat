@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在生成 100 条模拟学生数据及对应班级、选课成绩...
echo 按提示输入本机 MySQL 密码（输入时不会显示）。
".venv\Scripts\python.exe" seed_mock_data.py
pause
