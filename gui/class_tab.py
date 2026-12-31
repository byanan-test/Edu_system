"""班级管理选项卡。"""

import tkinter as tk
from tkinter import ttk

from models.classes import SchoolClass
from gui.gui_support import (
    BaseTab,
    COLOR_CARD,
    COLOR_MUTED,
    create_card,
    create_table,
    database_error_message,
    display_text,
    fill_tree,
)


class ClassTab(BaseTab):
    """班级信息的增删改查界面。"""

    def __init__(self, parent, class_dao, major_dao, set_status, on_data_changed=None):
        super().__init__(parent, set_status, on_data_changed)
        self.dao = class_dao
        self.major_dao = major_dao
        self.selected_id = None
        self.items_by_id = {}
        self.majors = []
        self.major_label_to_id = {}

        self.class_no_var = tk.StringVar()
        self.class_name_var = tk.StringVar()
        self.grade_var = tk.StringVar()
        self.major_var = tk.StringVar()
        self.head_teacher_var = tk.StringVar()
        self.keyword_var = tk.StringVar()

        self.major_combo = None
        self.tree = None
        self.create_widgets()
        self.refresh_major_options()
        self.refresh_table()

    def create_widgets(self):
        form_card = create_card(self, "班级信息")
        form_card.pack(fill="x", pady=(0, 14))

        form = ttk.Frame(form_card, style="Card.TFrame", padding=(18, 2, 18, 14))
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)

        fields = [
            ("班级编号", self.class_no_var, 0, 0),
            ("班级名称", self.class_name_var, 0, 2),
            ("年级", self.grade_var, 1, 0),
            ("班主任", self.head_teacher_var, 2, 0),
        ]
        for label, variable, row, column in fields:
            ttk.Label(form, text=label, style="Field.TLabel").grid(
                row=row, column=column, padx=(0, 10), pady=9, sticky="e"
            )
            entry_column = column + 1
            ttk.Entry(form, textvariable=variable).grid(
                row=row,
                column=entry_column,
                padx=(0, 22) if entry_column == 1 else 0,
                pady=9,
                sticky="ew",
            )

        ttk.Label(form, text="专业", style="Field.TLabel").grid(row=1, column=2, padx=(0, 10), pady=9, sticky="e")
        self.major_combo = ttk.Combobox(form, textvariable=self.major_var, state="readonly")
        self.major_combo.grid(row=1, column=3, pady=9, sticky="ew")

        button_bar = ttk.Frame(form_card, style="Card.TFrame", padding=(18, 0, 18, 16))
        button_bar.pack(fill="x")
        ttk.Button(
            button_bar,
            text="＋ 添加班级",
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

        table_card = create_card(self, "班级列表")
        table_card.pack(fill="both", expand=True)
        self.create_search_bar(table_card)

        columns = ("id", "class_no", "class_name", "grade", "major", "head_teacher")
        headings = {
            "id": ("编号", 70, "center", False),
            "class_no": ("班级编号", 140, "w", False),
            "class_name": ("班级名称", 200, "w", True),
            "grade": ("年级", 120, "center", False),
            "major": ("专业", 180, "w", True),
            "head_teacher": ("班主任", 120, "w", False),
        }
        self.tree = create_table(table_card, columns, headings)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

    def create_search_bar(self, card):
        search_bar = tk.Frame(card.title_row, bg=COLOR_CARD)
        search_bar.pack(side="right")

        tk.Label(
            search_bar,
            text="编号 / 名称 / 专业",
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

    def selected_major(self):
        major_id = self.major_label_to_id.get(self.major_var.get())
        for item in self.majors:
            if item.mid == major_id:
                return item
        return None

    def set_major_by_id(self, major_id):
        for item in self.majors:
            if item.mid == major_id:
                self.major_var.set(self.major_label(item))
                return
        self.major_var.set("")

    def build_object(self):
        class_no = self.class_no_var.get().strip()
        class_name = self.class_name_var.get().strip()
        grade = self.grade_var.get().strip()
        head_teacher = self.head_teacher_var.get().strip() or None
        major = self.selected_major()

        if not class_no:
            raise ValueError("请输入班级编号。")
        if not class_name:
            raise ValueError("请输入班级名称。")
        if not grade:
            raise ValueError("请输入年级。")
        if major is None:
            raise ValueError("请选择专业。")

        return SchoolClass(
            class_no=class_no,
            class_name=class_name,
            grade=grade,
            major=major.major_name,
            head_teacher=head_teacher,
            cid=self.selected_id,
            major_id=major.mid,
        )

    def clear_form(self):
        self.selected_id = None
        for variable in (
            self.class_no_var,
            self.class_name_var,
            self.grade_var,
            self.major_var,
            self.head_teacher_var,
        ):
            variable.set("")
        if self.tree.selection():
            self.tree.selection_remove(self.tree.selection())
        self.set_status("班级表单已清空")

    def on_select(self, _event=None):
        selected = self.tree.selection()
        if not selected:
            return
        item = self.items_by_id.get(int(selected[0]))
        if item is None:
            return

        self.selected_id = item.cid
        self.class_no_var.set(item.class_no)
        self.class_name_var.set(item.class_name)
        self.grade_var.set(item.grade)
        self.set_major_by_id(item.major_id)
        self.head_teacher_var.set(display_text(item.head_teacher))
        self.set_status(f"已选中班级编号 {self.selected_id}")

    def refresh_table(self, classes=None):
        if classes is None:
            try:
                classes = self.dao.get_all()
            except Exception as exc:
                self.show_error("查询失败", database_error_message(exc))
                return

        self.items_by_id = {item.cid: item for item in classes}
        fill_tree(
            self.tree,
            classes,
            lambda item: (
                item.cid,
                item.class_no,
                item.class_name,
                item.grade,
                item.major,
                display_text(item.head_teacher),
            ),
        )
        self.set_status(f"共显示 {len(classes)} 个班级")

    def search_items(self):
        keyword = self.keyword_var.get().strip()
        if not keyword:
            self.refresh_table()
            return
        try:
            classes = self.dao.search(keyword)
        except Exception as exc:
            self.show_error("查询失败", database_error_message(exc))
            return
        self.refresh_table(classes)

    def add_item(self):
        try:
            school_class = self.build_object()
            self.dao.add(school_class)
        except ValueError as exc:
            self.show_warning(str(exc))
            return
        except Exception as exc:
            self.show_error("添加失败", database_error_message(exc))
            return

        self.clear_form()
        self.refresh_table()
        self.notify_data_changed()
        self.set_status("班级添加成功")

    def update_item(self):
        if self.selected_id is None:
            self.show_warning("请先选择要修改的班级。")
            return
        if not self.ask_confirm("确定保存该班级的修改吗？"):
            return

        try:
            school_class = self.build_object()
            row_count = self.dao.update(school_class)
        except ValueError as exc:
            self.show_warning(str(exc))
            return
        except Exception as exc:
            self.show_error("修改失败", database_error_message(exc))
            return

        if row_count == 0:
            self.show_warning("该班级可能已被删除，列表将刷新。")
        self.clear_form()
        self.refresh_table()
        self.notify_data_changed()
        self.set_status("班级修改成功")

    def delete_item(self):
        if self.selected_id is None:
            self.show_warning("请先选择要删除的班级。")
            return
        if not self.ask_confirm("删除班级后，班内学生将变为“未分配班级”。确定继续吗？"):
            return

        try:
            self.dao.delete_by_id(self.selected_id)
        except Exception as exc:
            self.show_error("删除失败", database_error_message(exc))
            return

        self.clear_form()
        self.refresh_table()
        self.notify_data_changed()
        self.set_status("班级删除成功")
