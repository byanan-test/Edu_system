@echo off
chcp 65001 >nul
setlocal

set "MYSQL_BIN=C:\Program Files\MySQL\MySQL Server 8.4\bin"
set "BACKUP_DIR=%~dp0backups"

if not exist "%BACKUP_DIR%" mkdir "%BACKUP_DIR%"

for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "TS=%%i"
set "BACKUP_FILE=%BACKUP_DIR%\student_cms_%TS%.sql"

echo 正在备份 student_cms 数据库...
echo 备份文件：%BACKUP_FILE%
echo.

"%MYSQL_BIN%\mysqldump.exe" -u root -p ^
  --single-transaction ^
  --routines ^
  --triggers ^
  --result-file="%BACKUP_FILE%" ^
  student_cms

if %errorlevel%==0 (
  echo.
  echo 备份完成。
) else (
  echo.
  echo 备份失败，请检查 MySQL 路径、root 密码和 MySQL 服务状态。
)

pause
