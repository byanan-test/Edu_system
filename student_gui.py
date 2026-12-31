"""教务管理系统图形界面入口。

运行 gui_main.py 或本文件即可打开 Tkinter 界面。
数据库密码只在登录弹窗中临时输入，不写入项目代码。
"""

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from dao.class_dao import ClassDAO
from gui.class_tab import ClassTab
from dao.course_dao import CourseDAO
from gui.course_tab import CourseTab
from database import DatabaseManager
from db_config import DB_CONFIG, DB_NAME
from dao.enrollment_dao import EnrollmentDAO
from gui.enrollment_tab import EnrollmentTab
from gui.gui_support import (
    COLOR_HEADER,
    COLOR_STATUS_BG,
    FONT_FAMILY,
    apply_style,
)
from dao.major_dao import MajorDAO
from gui.major_tab import MajorTab
from dao.student_dao import StudentDAO
from gui.student_tab import StudentTab


class StudentGUI:
    """教务管理系统主窗口，用选项卡组织四个业务模块。"""

    def __init__(self, root, database_manager):
        self.root = root
        self.db = database_manager

        self.major_dao = MajorDAO(database_manager)
        self.class_dao = ClassDAO(database_manager)
        self.student_dao = StudentDAO(database_manager)
        self.course_dao = CourseDAO(database_manager)
        self.enrollment_dao = EnrollmentDAO(database_manager)

        self.status_var = tk.StringVar(value="正在加载数据……")

        apply_style(root)
        self.create_header()
        self.create_status_bar()
        self.create_notebook()

        # 界面创建完成后统一加载一次数据。
        self.refresh_all()

    def create_header(self):
        header = tk.Frame(self.root, bg=COLOR_HEADER, height=76)
        header.pack(fill="x")
        header.pack_propagate(False)

        tk.Label(
            header,
            text="教务管理系统",
            bg=COLOR_HEADER,
            fg="white",
            font=(FONT_FAMILY, 17, "bold"),
        ).pack(anchor="w", padx=26, pady=(13, 0))

        tk.Label(
            header,
            text="Educational Management System  ·  Tkinter + MySQL",
            bg=COLOR_HEADER,
            fg="#bfdbfe",
            font=(FONT_FAMILY, 9),
        ).pack(anchor="w", padx=26)

    def create_status_bar(self):
        status_bar = tk.Label(
            self.root,
            textvariable=self.status_var,
            bg=COLOR_STATUS_BG,
            fg="#475569",
            anchor="w",
            padx=18,
            pady=8,
            font=(FONT_FAMILY, 9),
        )
        status_bar.pack(fill="x", side="bottom")

    def create_notebook(self):
        content = ttk.Frame(self.root, style="Content.TFrame")
        content.pack(fill="both", expand=True)

        self.notebook = ttk.Notebook(content)
        self.notebook.pack(fill="both", expand=True, padx=(4, 0), pady=(4, 0))

        self.major_tab = MajorTab(
            self.notebook,
            self.major_dao,
            self.set_status,
            self.on_data_changed,
        )
        self.class_tab = ClassTab(
            self.notebook,
            self.class_dao,
            self.major_dao,
            self.set_status,
            self.on_data_changed,
        )
        self.student_tab = StudentTab(
            self.notebook,
            self.student_dao,
            self.class_dao,
            self.major_dao,
            self.set_status,
            self.on_data_changed,
        )
        self.course_tab = CourseTab(
            self.notebook,
            self.course_dao,
            self.major_dao,
            self.set_status,
            self.on_data_changed,
        )
        self.enrollment_tab = EnrollmentTab(
            self.notebook,
            self.enrollment_dao,
            self.student_dao,
            self.course_dao,
            self.set_status,
            self.on_data_changed,
        )

        self.notebook.add(self.major_tab, text="专业管理")
        self.notebook.add(self.class_tab, text="班级管理")
        self.notebook.add(self.student_tab, text="学生管理")
        self.notebook.add(self.course_tab, text="课程管理")
        self.notebook.add(self.enrollment_tab, text="选课成绩")

    def set_status(self, text):
        """更新底部状态栏。"""
        self.status_var.set(text)

    def refresh_all(self):
        """刷新所有表格和下拉框。"""
        self.major_tab.refresh_table()
        self.class_tab.refresh_major_options()
        self.class_tab.refresh_table()
        self.student_tab.refresh_class_options()
        self.student_tab.refresh_major_options()
        self.student_tab.refresh_table()
        self.course_tab.refresh_major_options()
        self.course_tab.refresh_table()
        self.enrollment_tab.refresh_options()
        self.enrollment_tab.refresh_table()
        self.set_status("数据加载完成")

    def on_data_changed(self, source_tab):
        """某个模块数据变化后，同步其他模块的关联数据。"""
        # 下拉框始终同步，保证专业、班级、学生、课程新增后可以立即选择。
        self.class_tab.refresh_major_options()
        self.student_tab.refresh_class_options()
        self.student_tab.refresh_major_options()
        self.course_tab.refresh_major_options()
        self.enrollment_tab.refresh_options()

        # 关联名称或级联数据可能变化，因此同步刷新各列表。
        if source_tab is not self.major_tab:
            self.major_tab.refresh_table()
        if source_tab is not self.class_tab:
            self.class_tab.refresh_table()
        if source_tab is not self.student_tab:
            self.student_tab.refresh_table()
        if source_tab is not self.course_tab:
            self.course_tab.refresh_table()
        if source_tab is not self.enrollment_tab:
            self.enrollment_tab.refresh_table()


def connect_database(root):
    """弹窗输入密码并初始化数据库；取消时返回 None。"""
    while True:
        if not DB_CONFIG.get("password"):
            password = simpledialog.askstring(
                "MySQL 登录",
                f"请输入 MySQL 用户 {DB_CONFIG['user']} 的密码：",
                show="*",
                parent=root,
            )
            if password is None:
                return None
            DB_CONFIG["password"] = password

        try:
            database_manager = DatabaseManager(DB_CONFIG, DB_NAME)
            database_manager.init_database()
            database_manager.list_tables()
            return database_manager
        except Exception as exc:
            DB_CONFIG["password"] = ""
            retry = messagebox.askretrycancel(
                "数据库连接失败",
                "请检查：\n"
                "1. MySQL 服务是否已启动；\n"
                "2. MySQL 用户名和密码是否正确；\n"
                "3. db_config.py 中的主机和端口是否正确。\n\n"
                f"错误信息：{exc}\n\n"
                "点击“重试”重新输入密码，点击“取消”退出程序。",
            )
            if not retry:
                return None


def main():
    """图形界面程序入口。"""
    root = tk.Tk()
    root.title("教务管理系统 - Tkinter + MySQL")
    root.geometry("1200x780")
    root.minsize(1080, 680)
    root.withdraw()

    database_manager = connect_database(root)
    if database_manager is None:
        root.destroy()
        return

    StudentGUI(root, database_manager)
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
