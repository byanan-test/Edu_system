"""学生管理选项卡。"""

import tkinter as tk
from tkinter import ttk

from gui.gui_support import (
    BaseTab,
    COLOR_CARD,
    COLOR_MUTED,
    create_card,
    create_table,
    database_error_message,
    display_text,
    fill_tree,
    parse_int,
)
from models.students import Student


class StudentTab(BaseTab):
    """学生信息的增删改查界面。"""

    def __init__(self, parent, student_dao, class_dao, major_dao, set_status, on_data_changed=None):
        super().__init__(parent, set_status, on_data_changed)
        self.dao = student_dao
        self.class_dao = class_dao
        self.major_dao = major_dao
        self.selected_id = None
        self.items_by_id = {}
        self.classes = []
        self.class_label_to_id = {}
        self.majors = []
        self.major_label_to_id = {}

        self.student_no_var = tk.StringVar()
        self.name_var = tk.StringVar()
        self.gender_var = tk.StringVar()
        self.age_var = tk.StringVar()
        self.phone_var = tk.StringVar()
        self.class_var = tk.StringVar()
        self.major_var = tk.StringVar()
        self.status_var = tk.StringVar(value="在读")
        self.description_var = tk.StringVar(value="无")
        self.keyword_var = tk.StringVar()

        self.class_combo = None
        self.major_combo = None
        self.tree = None

        self.create_widgets()
        self.refresh_class_options()
        self.refresh_major_options()
        self.refresh_table()

    def create_widgets(self):
        form_card = create_card(self, "学生信息")
        form_card.pack(fill="x", pady=(0, 14))

        form = ttk.Frame(form_card, style="Card.TFrame", padding=(18, 2, 18, 14))
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)

        ttk.Label(form, text="学号", style="Field.TLabel").grid(row=0, column=0, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.student_no_var).grid(row=0, column=1, padx=(0, 22), pady=9, sticky="ew")

        ttk.Label(form, text="姓名", style="Field.TLabel").grid(row=0, column=2, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.name_var).grid(row=0, column=3, pady=9, sticky="ew")

        ttk.Label(form, text="性别", style="Field.TLabel").grid(row=1, column=0, padx=(0, 10), pady=9, sticky="e")
        ttk.Combobox(
            form,
            textvariable=self.gender_var,
            values=["男", "女", "其他"],
            state="readonly",
        ).grid(row=1, column=1, padx=(0, 22), pady=9, sticky="ew")

        ttk.Label(form, text="年龄", style="Field.TLabel").grid(row=1, column=2, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.age_var).grid(row=1, column=3, pady=9, sticky="ew")

        ttk.Label(form, text="联系方式", style="Field.TLabel").grid(row=2, column=0, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.phone_var).grid(row=2, column=1, padx=(0, 22), pady=9, sticky="ew")

        ttk.Label(form, text="学籍状态", style="Field.TLabel").grid(row=2, column=2, padx=(0, 10), pady=9, sticky="e")
        ttk.Combobox(
            form,
            textvariable=self.status_var,
            values=["在读", "休学", "毕业", "退学"],
            state="readonly",
        ).grid(row=2, column=3, pady=9, sticky="ew")

        ttk.Label(form, text="所属班级", style="Field.TLabel").grid(row=3, column=0, padx=(0, 10), pady=9, sticky="e")
        self.class_combo = ttk.Combobox(form, textvariable=self.class_var, state="readonly")
        self.class_combo.grid(row=3, column=1, padx=(0, 22), pady=9, sticky="ew")
        self.class_combo.bind("<<ComboboxSelected>>", self.on_class_selected)

        ttk.Label(form, text="专业", style="Field.TLabel").grid(row=3, column=2, padx=(0, 10), pady=9, sticky="e")
        self.major_combo = ttk.Combobox(form, textvariable=self.major_var, state="readonly")
        self.major_combo.grid(row=3, column=3, pady=9, sticky="ew")

        ttk.Label(form, text="描述", style="Field.TLabel").grid(row=4, column=0, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.description_var).grid(row=4, column=1, columnspan=3, pady=9, sticky="ew")

        button_bar = ttk.Frame(form_card, style="Card.TFrame", padding=(18, 0, 18, 16))
        button_bar.pack(fill="x")
        ttk.Button(
            button_bar,
            text="＋ 添加学生",
            style="Primary.TButton",
            command=self.add_item,
        ).pack(side="left", padx=(0, 10))
        ttk.Button(
            button_bar,
            text="保存修改",
            style="Success.TButton",
            command=self.update_item,
        ).pack(side="left", padx=(0, 10))
        ttk.Button(
            button_bar,
            text="删除选中",
            style="Danger.TButton",
            command=self.delete_item,
        ).pack(side="left", padx=(0, 10))
        ttk.Button(
            button_bar,
            text="清空表单",
            style="Neutral.TButton",
            command=self.clear_form,
        ).pack(side="left")

        table_card = create_card(self, "学生列表")
        table_card.pack(fill="both", expand=True)
        self.create_search_bar(table_card)

        columns = (
            "id",
            "student_no",
            "name",
            "gender",
            "age",
            "phone",
            "class_name",
            "major_name",
            "status",
            "description",
        )
        headings = {
            "id": ("编号", 70, "center", False),
            "student_no": ("学号", 130, "w", False),
            "name": ("姓名", 110, "w", False),
            "gender": ("性别", 70, "center", False),
            "age": ("年龄", 70, "center", False),
            "phone": ("联系方式", 140, "w", False),
            "class_name": ("班级", 170, "w", True),
            "major_name": ("专业", 150, "w", True),
            "status": ("状态", 90, "center", False),
            "description": ("描述", 200, "w", True),
        }
        self.tree = create_table(table_card, columns, headings)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

    def create_search_bar(self, card):
        search_bar = tk.Frame(card.title_row, bg=COLOR_CARD)
        search_bar.pack(side="right")
        tk.Label(
            search_bar,
            text="学号 / 姓名 / 电话 / 班级",
            bg=COLOR_CARD,
            fg=COLOR_MUTED,
            font=("Microsoft YaHei UI", 9),
        ).pack(side="left", padx=(0, 7))

        entry = ttk.Entry(search_bar, textvariable=self.keyword_var, width=20)
        entry.pack(side="left", padx=(0, 8))
        entry.bind("<Return>", lambda _event: self.search_items())
        ttk.Button(
            search_bar,
            text="查询",
            style="Primary.TButton",
            command=self.search_items,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            search_bar,
            text="全部",
            style="Neutral.TButton",
            command=self.refresh_table,
        ).pack(side="left")

    def class_label(self, school_class):
        return f"{school_class.class_name}（{school_class.class_no}）"

    def refresh_class_options(self):
        """重新读取班级，更新下拉选项并尽量保留当前选择。"""
        current_label = self.class_var.get()
        try:
            self.classes = self.class_dao.get_all()
        except Exception as exc:
            self.show_error("班级读取失败", database_error_message(exc))
            self.classes = []

        self.class_label_to_id = {self.class_label(item): item.cid for item in self.classes}
        labels = list(self.class_label_to_id.keys())
        self.class_combo["values"] = labels

        if current_label in labels:
            self.class_var.set(current_label)
        elif self.selected_id is None:
            self.class_var.set("")

    def selected_class_id(self):
        return self.class_label_to_id.get(self.class_var.get())

    def set_class_by_id(self, class_id):
        for item in self.classes:
            if item.cid == class_id:
                self.class_var.set(self.class_label(item))
                return
        self.class_var.set("")

    def major_label(self, major):
        return f"{major.major_name}（{major.major_code}）"

    def refresh_major_options(self):
        """重新读取专业，更新下拉选项并尽量保留当前选择。"""
        current_label = self.major_var.get()
        try:
            self.majors = self.major_dao.get_all()
        except Exception as exc:
            self.show_error("专业读取失败", database_error_message(exc))
            self.majors = []

        self.major_label_to_id = {self.major_label(item): item.mid for item in self.majors}
        labels = list(self.major_label_to_id.keys())
        self.major_combo["values"] = labels

        if current_label in labels:
            self.major_var.set(current_label)
        elif self.selected_id is None:
            self.major_var.set("")

    def selected_major_id(self):
        return self.major_label_to_id.get(self.major_var.get())

    def set_major_by_id(self, major_id):
        for item in self.majors:
            if item.mid == major_id:
                self.major_var.set(self.major_label(item))
                return
        self.major_var.set("")

    def on_class_selected(self, _event=None):
        """选择班级后自动带出该班级的专业。"""
        class_id = self.selected_class_id()
        for item in self.classes:
            if item.cid == class_id and item.major_id is not None:
                self.set_major_by_id(item.major_id)
                return

    def build_object(self):
        student_no = self.student_no_var.get().strip() or None
        name = self.name_var.get().strip()
        gender = self.gender_var.get().strip()
        age = parse_int(self.age_var.get(), "年龄", 1, 120)
        phone = self.phone_var.get().strip()
        status = self.status_var.get().strip() or "在读"
        description = self.description_var.get().strip() or "无"
        major_id = self.selected_major_id()

        if not name:
            raise ValueError("请输入姓名。")
        if not gender:
            raise ValueError("请选择性别。")
        if not phone:
            raise ValueError("请输入联系方式。")
        if major_id is None:
            raise ValueError("请选择专业。")

        return Student(
            sid=self.selected_id,
            student_no=student_no,
            name=name,
            gender=gender,
            age=age,
            phone=phone,
            description=description,
            class_id=self.selected_class_id(),
            status=status,
            major_id=major_id,
        )

    def clear_form(self):
        self.selected_id = None
        self.student_no_var.set("")
        self.name_var.set("")
        self.gender_var.set("")
        self.age_var.set("")
        self.phone_var.set("")
        self.class_var.set("")
        self.major_var.set("")
        self.status_var.set("在读")
        self.description_var.set("无")
        self.keyword_var.set("")
        if self.tree.selection():
            self.tree.selection_remove(self.tree.selection())
        self.set_status("学生表单已清空")

    def on_select(self, _event=None):
        selected = self.tree.selection()
        if not selected:
            return
        student = self.items_by_id.get(int(selected[0]))
        if student is None:
            return

        self.selected_id = student.sid
        self.student_no_var.set(display_text(student.student_no))
        self.name_var.set(student.name)
        self.gender_var.set(student.gender)
        self.age_var.set(str(student.age))
        self.phone_var.set(student.phone)
        self.status_var.set(student.status)
        self.description_var.set(student.description)
        self.set_class_by_id(student.class_id)
        self.set_major_by_id(student.major_id)
        self.set_status(f"已选中编号 {student.sid} 的学生")

    def load_rows(self, students):
        self.items_by_id = {item.sid: item for item in students}
        fill_tree(
            self.tree,
            students,
            lambda item: (
                item.sid,
                display_text(item.student_no),
                item.name,
                item.gender,
                item.age,
                item.phone,
                display_text(item.class_name),
                display_text(item.major_name),
                item.status,
                item.description,
            ),
        )
        self.set_status(f"共显示 {len(students)} 名学生")

    def refresh_table(self, students=None):
        if students is None:
            try:
                students = self.dao.get_all()
            except Exception as exc:
                self.show_error("查询失败", database_error_message(exc))
                return
        self.load_rows(students)

    def search_items(self):
        keyword = self.keyword_var.get().strip()
        if not keyword:
            self.refresh_table()
            return
        try:
            students = self.dao.search(keyword)
        except Exception as exc:
            self.show_error("查询失败", database_error_message(exc))
            return
        self.load_rows(students)

    def add_item(self):
        try:
            student = self.build_object()
            self.dao.add(student)
        except ValueError as exc:
            self.show_warning(str(exc))
            return
        except Exception as exc:
            self.show_error("添加失败", database_error_message(exc))
            return

        self.clear_form()
        self.refresh_table()
        self.notify_data_changed()
        self.set_status("学生添加成功")

    def update_item(self):
        if self.selected_id is None:
            self.show_warning("请先选择要修改的学生。")
            return
        if not self.ask_confirm("确定保存该学生的修改吗？"):
            return

        try:
            student = self.build_object()
            row_count = self.dao.update(student)
        except ValueError as exc:
            self.show_warning(str(exc))
            return
        except Exception as exc:
            self.show_error("修改失败", database_error_message(exc))
            return

        if row_count == 0:
            self.show_warning("该学生可能已被删除，列表将刷新。")
        self.clear_form()
        self.refresh_table()
        self.notify_data_changed()
        self.set_status("学生修改成功")

    def delete_item(self):
        if self.selected_id is None:
            self.show_warning("请先选择要删除的学生。")
            return
        if not self.ask_confirm("删除学生后，其选课和成绩记录也会一并删除。确定继续吗？"):
            return

        try:
            self.dao.delete_by_id(self.selected_id)
        except Exception as exc:
            self.show_error("删除失败", database_error_message(exc))
            return

        self.clear_form()
        self.refresh_table()
        self.notify_data_changed()
        self.set_status("学生删除成功")
