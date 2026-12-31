"""课程管理选项卡。"""

import tkinter as tk
from tkinter import ttk

from models.course import Course
from gui.gui_support import (
    BaseTab,
    COLOR_CARD,
    COLOR_MUTED,
    create_card,
    create_table,
    database_error_message,
    display_text,
    fill_tree,
    parse_decimal,
    parse_int,
)


PUBLIC_MAJOR_LABEL = "公共课 / 不限专业"


class CourseTab(BaseTab):
    """课程信息的增删改查界面。"""

    def __init__(self, parent, course_dao, major_dao, set_status, on_data_changed=None):
        super().__init__(parent, set_status, on_data_changed)
        self.dao = course_dao
        self.major_dao = major_dao
        self.selected_id = None
        self.items_by_id = {}
        self.majors = []
        self.major_label_to_id = {}

        self.course_no_var = tk.StringVar()
        self.course_name_var = tk.StringVar()
        self.credit_var = tk.StringVar(value="2.0")
        self.hours_var = tk.StringVar(value="32")
        self.course_type_var = tk.StringVar(value="必修")
        self.major_var = tk.StringVar(value=PUBLIC_MAJOR_LABEL)
        self.description_var = tk.StringVar(value="无")
        self.keyword_var = tk.StringVar()

        self.major_combo = None
        self.tree = None
        self.create_widgets()
        self.refresh_major_options()
        self.refresh_table()

    def create_widgets(self):
        form_card = create_card(self, "课程信息")
        form_card.pack(fill="x", pady=(0, 14))

        form = ttk.Frame(form_card, style="Card.TFrame", padding=(18, 2, 18, 14))
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)

        ttk.Label(form, text="课程编号", style="Field.TLabel").grid(row=0, column=0, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.course_no_var).grid(row=0, column=1, padx=(0, 22), pady=9, sticky="ew")

        ttk.Label(form, text="课程名称", style="Field.TLabel").grid(row=0, column=2, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.course_name_var).grid(row=0, column=3, pady=9, sticky="ew")

        ttk.Label(form, text="学分", style="Field.TLabel").grid(row=1, column=0, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.credit_var).grid(row=1, column=1, padx=(0, 22), pady=9, sticky="ew")

        ttk.Label(form, text="学时", style="Field.TLabel").grid(row=1, column=2, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.hours_var).grid(row=1, column=3, pady=9, sticky="ew")

        ttk.Label(form, text="课程类型", style="Field.TLabel").grid(row=2, column=0, padx=(0, 10), pady=9, sticky="e")
        ttk.Combobox(
            form,
            textvariable=self.course_type_var,
            values=["必修", "选修", "公共课", "实践课"],
            state="readonly",
        ).grid(row=2, column=1, padx=(0, 22), pady=9, sticky="ew")

        ttk.Label(form, text="描述", style="Field.TLabel").grid(row=2, column=2, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.description_var).grid(row=2, column=3, pady=9, sticky="ew")

        ttk.Label(form, text="开课专业", style="Field.TLabel").grid(row=3, column=0, padx=(0, 10), pady=9, sticky="e")
        self.major_combo = ttk.Combobox(form, textvariable=self.major_var, state="readonly")
        self.major_combo.grid(row=3, column=1, columnspan=3, pady=9, sticky="ew")

        button_bar = ttk.Frame(form_card, style="Card.TFrame", padding=(18, 0, 18, 16))
        button_bar.pack(fill="x")
        ttk.Button(
            button_bar,
            text="＋ 添加课程",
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

        table_card = create_card(self, "课程列表")
        table_card.pack(fill="both", expand=True)
        self.create_search_bar(table_card)

        columns = (
            "id",
            "course_no",
            "course_name",
            "credit",
            "class_hours",
            "course_type",
            "major_name",
            "description",
        )
        headings = {
            "id": ("编号", 70, "center", False),
            "course_no": ("课程编号", 140, "w", False),
            "course_name": ("课程名称", 200, "w", True),
            "credit": ("学分", 80, "center", False),
            "class_hours": ("学时", 80, "center", False),
            "course_type": ("类型", 90, "center", False),
            "major_name": ("开课专业", 150, "w", True),
            "description": ("描述", 240, "w", True),
        }
        self.tree = create_table(table_card, columns, headings)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

    def create_search_bar(self, card):
        search_bar = tk.Frame(card.title_row, bg=COLOR_CARD)
        search_bar.pack(side="right")
        tk.Label(
            search_bar,
            text="编号 / 名称 / 类型",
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

    def major_label(self, major):
        return f"{major.major_name}（{major.major_code}）"

    def refresh_major_options(self):
        """重新读取专业，更新开课专业下拉选项。"""
        current_label = self.major_var.get()
        try:
            self.majors = self.major_dao.get_all()
        except Exception as exc:
            self.show_error("专业读取失败", database_error_message(exc))
            self.majors = []

        self.major_label_to_id = {PUBLIC_MAJOR_LABEL: None}
        for item in self.majors:
            self.major_label_to_id[self.major_label(item)] = item.mid
        labels = list(self.major_label_to_id.keys())
        self.major_combo["values"] = labels

        if current_label in labels:
            self.major_var.set(current_label)
        elif self.selected_id is None:
            self.major_var.set(PUBLIC_MAJOR_LABEL)

    def set_major_by_id(self, major_id):
        if major_id is None:
            self.major_var.set(PUBLIC_MAJOR_LABEL)
            return
        for item in self.majors:
            if item.mid == major_id:
                self.major_var.set(self.major_label(item))
                return
        self.major_var.set(PUBLIC_MAJOR_LABEL)

    def build_object(self):
        course_no = self.course_no_var.get().strip()
        course_name = self.course_name_var.get().strip()
        credit = parse_decimal(self.credit_var.get(), "学分", 0, 10)
        class_hours = parse_int(self.hours_var.get(), "学时", 0, 1000)
        course_type = self.course_type_var.get().strip() or "必修"
        description = self.description_var.get().strip() or "无"
        major_id = self.major_label_to_id.get(self.major_var.get())

        if not course_no:
            raise ValueError("请输入课程编号。")
        if not course_name:
            raise ValueError("请输入课程名称。")

        return Course(
            cid=self.selected_id,
            course_no=course_no,
            course_name=course_name,
            credit=credit,
            class_hours=class_hours,
            course_type=course_type,
            description=description,
            major_id=major_id,
        )

    def clear_form(self):
        self.selected_id = None
        self.course_no_var.set("")
        self.course_name_var.set("")
        self.credit_var.set("2.0")
        self.hours_var.set("32")
        self.course_type_var.set("必修")
        self.major_var.set(PUBLIC_MAJOR_LABEL)
        self.description_var.set("无")
        self.keyword_var.set("")
        if self.tree.selection():
            self.tree.selection_remove(self.tree.selection())
        self.set_status("课程表单已清空")

    def on_select(self, _event=None):
        selected = self.tree.selection()
        if not selected:
            return
        item = self.items_by_id.get(int(selected[0]))
        if item is None:
            return

        self.selected_id = item.cid
        self.course_no_var.set(item.course_no)
        self.course_name_var.set(item.course_name)
        self.credit_var.set(display_text(item.credit))
        self.hours_var.set(str(item.class_hours))
        self.course_type_var.set(item.course_type)
        self.description_var.set(item.description)
        self.set_major_by_id(item.major_id)
        self.set_status(f"已选中课程编号 {self.selected_id}")

    def refresh_table(self, courses=None):
        if courses is None:
            try:
                courses = self.dao.get_all()
            except Exception as exc:
                self.show_error("查询失败", database_error_message(exc))
                return

        self.items_by_id = {item.cid: item for item in courses}
        fill_tree(
            self.tree,
            courses,
            lambda item: (
                item.cid,
                item.course_no,
                item.course_name,
                display_text(item.credit),
                item.class_hours,
                item.course_type,
                item.major_name or "公共课",
                item.description,
            ),
        )
        self.set_status(f"共显示 {len(courses)} 门课程")

    def search_items(self):
        keyword = self.keyword_var.get().strip()
        if not keyword:
            self.refresh_table()
            return
        try:
            courses = self.dao.search(keyword)
        except Exception as exc:
            self.show_error("查询失败", database_error_message(exc))
            return
        self.refresh_table(courses)

    def add_item(self):
        try:
            course = self.build_object()
            self.dao.add(course)
        except ValueError as exc:
            self.show_warning(str(exc))
            return
        except Exception as exc:
            self.show_error("添加失败", database_error_message(exc))
            return

        self.clear_form()
        self.refresh_table()
        self.notify_data_changed()
        self.set_status("课程添加成功")

    def update_item(self):
        if self.selected_id is None:
            self.show_warning("请先选择要修改的课程。")
            return
        if not self.ask_confirm("确定保存该课程的修改吗？"):
            return

        try:
            course = self.build_object()
            row_count = self.dao.update(course)
        except ValueError as exc:
            self.show_warning(str(exc))
            return
        except Exception as exc:
            self.show_error("修改失败", database_error_message(exc))
            return

        if row_count == 0:
            self.show_warning("该课程可能已被删除，列表将刷新。")
        self.clear_form()
        self.refresh_table()
        self.notify_data_changed()
        self.set_status("课程修改成功")

    def delete_item(self):
        if self.selected_id is None:
            self.show_warning("请先选择要删除的课程。")
            return
        if not self.ask_confirm("删除课程后，相关选课和成绩记录也会一并删除。确定继续吗？"):
            return

        try:
            self.dao.delete_by_id(self.selected_id)
        except Exception as exc:
            self.show_error("删除失败", database_error_message(exc))
            return

        self.clear_form()
        self.refresh_table()
        self.notify_data_changed()
        self.set_status("课程删除成功")
