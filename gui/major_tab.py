"""专业管理选项卡。"""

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
)
from models.major import Major


class MajorTab(BaseTab):
    """专业信息的增删改查界面。"""

    def __init__(self, parent, major_dao, set_status, on_data_changed=None):
        super().__init__(parent, set_status, on_data_changed)
        self.dao = major_dao
        self.selected_id = None
        self.items_by_id = {}

        self.major_code_var = tk.StringVar()
        self.major_name_var = tk.StringVar()
        self.department_var = tk.StringVar()
        self.description_var = tk.StringVar(value="无")
        self.keyword_var = tk.StringVar()

        self.tree = None
        self.create_widgets()
        self.refresh_table()

    def create_widgets(self):
        form_card = create_card(self, "专业信息")
        form_card.pack(fill="x", pady=(0, 14))

        form = ttk.Frame(form_card, style="Card.TFrame", padding=(18, 2, 18, 14))
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)

        ttk.Label(form, text="专业编码", style="Field.TLabel").grid(row=0, column=0, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.major_code_var).grid(row=0, column=1, padx=(0, 22), pady=9, sticky="ew")

        ttk.Label(form, text="专业名称", style="Field.TLabel").grid(row=0, column=2, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.major_name_var).grid(row=0, column=3, pady=9, sticky="ew")

        ttk.Label(form, text="所属院系", style="Field.TLabel").grid(row=1, column=0, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.department_var).grid(row=1, column=1, padx=(0, 22), pady=9, sticky="ew")

        ttk.Label(form, text="专业说明", style="Field.TLabel").grid(row=1, column=2, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.description_var).grid(row=1, column=3, pady=9, sticky="ew")

        button_bar = ttk.Frame(form_card, style="Card.TFrame", padding=(18, 0, 18, 16))
        button_bar.pack(fill="x")
        ttk.Button(
            button_bar,
            text="＋ 添加专业",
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

        table_card = create_card(self, "专业列表")
        table_card.pack(fill="both", expand=True)
        self.create_search_bar(table_card)

        columns = ("id", "major_code", "major_name", "department", "description")
        headings = {
            "id": ("编号", 70, "center", False),
            "major_code": ("专业编码", 120, "center", False),
            "major_name": ("专业名称", 200, "w", True),
            "department": ("所属院系", 180, "w", True),
            "description": ("专业说明", 300, "w", True),
        }
        self.tree = create_table(table_card, columns, headings)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

    def create_search_bar(self, card):
        search_bar = tk.Frame(card.title_row, bg=COLOR_CARD)
        search_bar.pack(side="right")
        tk.Label(
            search_bar,
            text="编码 / 名称 / 院系",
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

    def build_object(self):
        major_code = self.major_code_var.get().strip()
        major_name = self.major_name_var.get().strip()
        department = self.department_var.get().strip() or None
        description = self.description_var.get().strip() or "无"

        if not major_code:
            raise ValueError("请输入专业编码。")
        if not major_name:
            raise ValueError("请输入专业名称。")

        return Major(
            mid=self.selected_id,
            major_code=major_code,
            major_name=major_name,
            department=department,
            description=description,
        )

    def clear_form(self):
        self.selected_id = None
        self.major_code_var.set("")
        self.major_name_var.set("")
        self.department_var.set("")
        self.description_var.set("无")
        self.keyword_var.set("")
        if self.tree.selection():
            self.tree.selection_remove(self.tree.selection())
        self.set_status("专业表单已清空")

    def on_select(self, _event=None):
        selected = self.tree.selection()
        if not selected:
            return
        item = self.items_by_id.get(int(selected[0]))
        if item is None:
            return

        self.selected_id = item.mid
        self.major_code_var.set(item.major_code)
        self.major_name_var.set(item.major_name)
        self.department_var.set(display_text(item.department))
        self.description_var.set(display_text(item.description))
        self.set_status(f"已选中专业编号 {item.mid}")

    def refresh_table(self, majors=None):
        if majors is None:
            try:
                majors = self.dao.get_all()
            except Exception as exc:
                self.show_error("查询失败", database_error_message(exc))
                return

        self.items_by_id = {item.mid: item for item in majors}
        fill_tree(
            self.tree,
            majors,
            lambda item: (
                item.mid,
                item.major_code,
                item.major_name,
                display_text(item.department),
                display_text(item.description),
            ),
        )
        self.set_status(f"共显示 {len(majors)} 个专业")

    def search_items(self):
        keyword = self.keyword_var.get().strip()
        if not keyword:
            self.refresh_table()
            return
        try:
            majors = self.dao.search(keyword)
        except Exception as exc:
            self.show_error("查询失败", database_error_message(exc))
            return
        self.refresh_table(majors)

    def add_item(self):
        try:
            major = self.build_object()
            self.dao.add(major)
        except ValueError as exc:
            self.show_warning(str(exc))
            return
        except Exception as exc:
            self.show_error("添加失败", database_error_message(exc))
            return

        self.clear_form()
        self.refresh_table()
        self.notify_data_changed()
        self.set_status("专业添加成功")

    def update_item(self):
        if self.selected_id is None:
            self.show_warning("请先选择要修改的专业。")
            return
        if not self.ask_confirm("确定保存该专业的修改吗？"):
            return

        try:
            major = self.build_object()
            row_count = self.dao.update(major)
        except ValueError as exc:
            self.show_warning(str(exc))
            return
        except Exception as exc:
            self.show_error("修改失败", database_error_message(exc))
            return

        if row_count == 0:
            self.show_warning("该专业可能已被删除，列表将刷新。")
        self.clear_form()
        self.refresh_table()
        self.notify_data_changed()
        self.set_status("专业修改成功")

    def delete_item(self):
        if self.selected_id is None:
            self.show_warning("请先选择要删除的专业。")
            return
        if not self.ask_confirm("删除专业前，请确认没有班级或学生仍在使用该专业。确定继续吗？"):
            return

        try:
            self.dao.delete_by_id(self.selected_id)
        except Exception as exc:
            self.show_error("删除失败", database_error_message(exc))
            return

        self.clear_form()
        self.refresh_table()
        self.notify_data_changed()
        self.set_status("专业删除成功")
