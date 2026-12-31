"""数据库初始化入口。

运行方式：
    .venv\\Scripts\\python.exe init_db.py

图形窗口会要求输入 MySQL 密码；密码只用于本次连接，不会写入项目文件。
如果当前 Python 缺少 Tkinter，会自动改用终端安全输入。
"""

import getpass
import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

from database import DatabaseManager
from db_config import DB_CONFIG, DB_NAME


def result_file_path():
    """返回初始化结果文件路径；该文件只记录成功状态和表名，不记录密码。"""
    custom_path = os.getenv("STUDENT_CMS_INIT_RESULT")
    if custom_path:
        return Path(custom_path)
    return Path(tempfile.gettempdir()) / "student_cms_init_result.json"


def write_result(success, tables=None, error=None):
    """把初始化结果写给外部启动脚本，方便自动验证。"""
    payload = {
        "success": success,
        "database": DB_NAME,
        "tables": tables or [],
        "error": error,
    }
    try:
        result_file_path().write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        # 结果文件只是辅助验证，不能影响数据库初始化本身。
        pass


def initialize_database(password):
    """使用本次输入的密码连接 MySQL 并执行建库脚本。"""
    config = dict(DB_CONFIG)
    config["password"] = password

    db_manager = DatabaseManager(config, DB_NAME)
    db_manager.init_database()
    return db_manager.list_tables()


def run_console():
    """终端模式：输入密码时不显示明文。"""
    print(f"即将初始化数据库：{DB_NAME}")
    password = DB_CONFIG.get("password") or getpass.getpass(
        f"请输入 MySQL 用户 {DB_CONFIG['user']} 的密码："
    )

    try:
        tables = initialize_database(password)
    except Exception as exc:
        write_result(False, error=str(exc))
        print(f"数据库初始化失败：{exc}")
        traceback.print_exc()
        return 1

    write_result(True, tables=tables)
    print("数据库初始化成功，当前数据表：")
    for table_name in tables:
        print(f"  - {table_name}")
    return 0


def run_gui():
    """图形窗口模式：密码输入框使用掩码显示。"""
    import tkinter as tk
    from tkinter import messagebox, ttk

    result = {"code": 1}

    root = tk.Tk()
    root.title("教务管理系统 - 数据库初始化")
    root.geometry("430x250")
    root.resizable(False, False)

    frame = ttk.Frame(root, padding=20)
    frame.pack(fill="both", expand=True)

    ttk.Label(
        frame,
        text="将创建数据库和班级、学生、课程、选课成绩表",
        wraplength=380,
    ).pack(anchor="w", pady=(0, 12))

    info_text = (
        f"主机：{DB_CONFIG['host']}:{DB_CONFIG['port']}\n"
        f"用户：{DB_CONFIG['user']}\n"
        f"数据库：{DB_NAME}"
    )
    ttk.Label(frame, text=info_text, justify="left").pack(anchor="w")

    ttk.Label(frame, text="MySQL 密码：").pack(anchor="w", pady=(14, 4))
    password_var = tk.StringVar()
    password_entry = ttk.Entry(frame, textvariable=password_var, show="*", width=38)
    password_entry.pack(anchor="w")
    password_entry.focus_set()

    status_var = tk.StringVar(value="密码仅用于本次初始化，不会写入代码。")
    status_label = ttk.Label(frame, textvariable=status_var, foreground="#666666")
    status_label.pack(anchor="w", pady=(10, 0))

    def on_submit():
        password = password_var.get() or DB_CONFIG.get("password", "")
        if not password:
            messagebox.showwarning("提示", "请输入 MySQL 密码。")
            password_entry.focus_set()
            return

        submit_button.config(state="disabled")
        status_var.set("正在连接 MySQL 并执行初始化脚本，请稍候……")
        root.update_idletasks()

        try:
            tables = initialize_database(password)
        except Exception as exc:
            write_result(False, error=str(exc))
            status_var.set("初始化失败，请检查密码或 MySQL 服务。")
            messagebox.showerror("数据库初始化失败", str(exc))
            submit_button.config(state="normal")
            password_entry.focus_set()
            return

        write_result(True, tables=tables)
        result["code"] = 0
        messagebox.showinfo(
            "初始化成功",
            "数据库初始化完成。\n\n当前数据表：\n" + "\n".join(
                f"- {table_name}" for table_name in tables
            ),
        )
        root.destroy()

    submit_button = ttk.Button(frame, text="开始初始化", command=on_submit)
    submit_button.pack(anchor="e", pady=(14, 0))

    root.bind("<Return>", lambda _event: on_submit())
    root.mainloop()
    return result["code"]


def main():
    # 如果已经通过环境变量提供密码，直接执行，不再弹窗。
    if DB_CONFIG.get("password"):
        return run_console()

    try:
        return run_gui()
    except Exception as exc:
        print(f"图形窗口不可用，切换到终端输入：{exc}")
        return run_console()


if __name__ == "__main__":
    sys.exit(main())
