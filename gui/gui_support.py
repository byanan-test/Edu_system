"""Tkinter 界面公共样式和小工具。"""

import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

from pymysql.err import DataError, IntegrityError, OperationalError


FONT_FAMILY = "Microsoft YaHei UI"

COLOR_BG = "#f3f6fb"
COLOR_CARD = "#ffffff"
COLOR_BORDER = "#e2e8f0"
COLOR_TEXT = "#111827"
COLOR_MUTED = "#64748b"
COLOR_PRIMARY = "#2563eb"
COLOR_PRIMARY_ACTIVE = "#1d4ed8"
COLOR_SUCCESS = "#16a34a"
COLOR_SUCCESS_ACTIVE = "#15803d"
COLOR_DANGER = "#dc2626"
COLOR_DANGER_ACTIVE = "#b91c1c"
COLOR_NEUTRAL = "#e5e7eb"
COLOR_NEUTRAL_ACTIVE = "#d1d5db"
COLOR_HEADER = "#1e3a8a"
COLOR_TABLE_HEAD_BG = "#eff6ff"
COLOR_TABLE_HEAD_TEXT = "#1e3a8a"
COLOR_ROW_ALT = "#f8fafc"
COLOR_SELECTED = "#bfdbfe"
COLOR_STATUS_BG = "#eef2ff"


def apply_style(root):
    """统一配置字体、颜色、按钮和表格样式。"""
    root.configure(bg=COLOR_BG)
    root.option_add("*TCombobox*Listbox.font", (FONT_FAMILY, 10))
    root.option_add("*TCombobox*Listbox.background", COLOR_CARD)
    root.option_add("*TCombobox*Listbox.selectBackground", COLOR_SELECTED)
    root.option_add("*TCombobox*Listbox.selectForeground", COLOR_TEXT)

    style = ttk.Style()
    try:
        style.theme_use("clam")
    except Exception:
        pass

    style.configure(
        ".",
        background=COLOR_BG,
        foreground=COLOR_TEXT,
        font=(FONT_FAMILY, 10),
    )
    style.configure("TFrame", background=COLOR_BG)
    style.configure("Card.TFrame", background=COLOR_CARD)
    style.configure("Content.TFrame", background=COLOR_BG)

    style.configure(
        "Field.TLabel",
        background=COLOR_CARD,
        foreground="#374151",
        font=(FONT_FAMILY, 10),
    )
    style.configure(
        "CardTitle.TLabel",
        background=COLOR_CARD,
        foreground="#0f172a",
        font=(FONT_FAMILY, 12, "bold"),
    )

    style.configure(
        "TEntry",
        fieldbackground="white",
        bordercolor=COLOR_BORDER,
        lightcolor=COLOR_BORDER,
        darkcolor=COLOR_BORDER,
        padding=7,
    )
    style.map(
        "TEntry",
        bordercolor=[("focus", COLOR_PRIMARY)],
        lightcolor=[("focus", COLOR_PRIMARY)],
        darkcolor=[("focus", COLOR_PRIMARY)],
    )

    style.configure(
        "TCombobox",
        fieldbackground="white",
        background="white",
        bordercolor=COLOR_BORDER,
        lightcolor=COLOR_BORDER,
        darkcolor=COLOR_BORDER,
        padding=7,
    )
    style.map(
        "TCombobox",
        bordercolor=[("focus", COLOR_PRIMARY)],
        lightcolor=[("focus", COLOR_PRIMARY)],
        darkcolor=[("focus", COLOR_PRIMARY)],
        fieldbackground=[("readonly", "white")],
        foreground=[("readonly", COLOR_TEXT)],
    )

    button_styles = {
        "Primary": (COLOR_PRIMARY, COLOR_PRIMARY_ACTIVE, "white"),
        "Success": (COLOR_SUCCESS, COLOR_SUCCESS_ACTIVE, "white"),
        "Danger": (COLOR_DANGER, COLOR_DANGER_ACTIVE, "white"),
        "Neutral": (COLOR_NEUTRAL, COLOR_NEUTRAL_ACTIVE, COLOR_TEXT),
    }
    for name, (bg, active_bg, fg) in button_styles.items():
        style.configure(
            f"{name}.TButton",
            background=bg,
            foreground=fg,
            bordercolor=bg,
            lightcolor=bg,
            darkcolor=bg,
            focusthickness=0,
            padding=(16, 8),
            font=(FONT_FAMILY, 10, "bold"),
        )
        style.map(
            f"{name}.TButton",
            background=[
                ("active", active_bg),
                ("pressed", active_bg),
                ("disabled", COLOR_BORDER),
            ],
            foreground=[("disabled", COLOR_MUTED)],
            bordercolor=[("active", active_bg), ("pressed", active_bg)],
        )

    style.configure(
        "TNotebook",
        background=COLOR_BG,
        borderwidth=0,
        tabmargins=(8, 8, 8, 0),
    )
    style.configure(
        "TNotebook.Tab",
        padding=(22, 10),
        background="#e0e7ff",
        foreground="#334155",
        font=(FONT_FAMILY, 10, "bold"),
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", COLOR_CARD), ("active", "#dbeafe")],
        foreground=[("selected", COLOR_TABLE_HEAD_TEXT)],
    )

    style.configure(
        "Treeview",
        background="white",
        fieldbackground="white",
        foreground=COLOR_TEXT,
        rowheight=32,
        borderwidth=0,
        font=(FONT_FAMILY, 10),
    )
    style.configure(
        "Treeview.Heading",
        background=COLOR_TABLE_HEAD_BG,
        foreground=COLOR_TABLE_HEAD_TEXT,
        font=(FONT_FAMILY, 10, "bold"),
        relief="flat",
        padding=(8, 9),
    )
    style.map("Treeview.Heading", background=[("active", "#dbeafe")])
    style.map(
        "Treeview",
        background=[("selected", COLOR_SELECTED)],
        foreground=[("selected", COLOR_TABLE_HEAD_TEXT)],
    )

    style.configure(
        "Vertical.TScrollbar",
        background=COLOR_BG,
        troughcolor=COLOR_BG,
        bordercolor=COLOR_BG,
        arrowcolor=COLOR_MUTED,
    )
    style.configure(
        "Horizontal.TScrollbar",
        background=COLOR_BG,
        troughcolor=COLOR_BG,
        bordercolor=COLOR_BG,
        arrowcolor=COLOR_MUTED,
    )


def create_card(parent, title):
    """创建带标题和浅色边框的白色卡片容器。"""
    card = tk.Frame(
        parent,
        bg=COLOR_CARD,
        highlightbackground=COLOR_BORDER,
        highlightthickness=1,
        bd=0,
    )
    title_row = tk.Frame(card, bg=COLOR_CARD)
    title_row.pack(fill="x", padx=18, pady=(15, 8))
    card.title_row = title_row

    accent = tk.Frame(
        title_row, bg=COLOR_PRIMARY, width=4, height=18
    )
    accent.pack(side="left", padx=(0, 9))
    accent.pack_propagate(False)

    tk.Label(
        title_row,
        text=title,
        bg=COLOR_CARD,
        fg="#0f172a",
        font=(FONT_FAMILY, 12, "bold"),
    ).pack(side="left")

    return card


def create_table(parent, columns, headings):
    """创建带横向、纵向滚动条的表格。

    headings 格式：{字段: (标题, 宽度, 对齐方式, 是否拉伸)}
    """
    from tkinter import ttk

    wrap = ttk.Frame(parent, style="Card.TFrame", padding=(14, 2, 14, 14))
    wrap.pack(fill="both", expand=True)

    tree = ttk.Treeview(wrap, columns=columns, show="headings")
    y_scroll = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
    x_scroll = ttk.Scrollbar(wrap, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)

    tree.grid(row=0, column=0, sticky="nsew")
    y_scroll.grid(row=0, column=1, sticky="ns")
    x_scroll.grid(row=1, column=0, sticky="ew")
    wrap.rowconfigure(0, weight=1)
    wrap.columnconfigure(0, weight=1)

    for column, (text, width, anchor, stretch) in headings.items():
        tree.heading(column, text=text)
        tree.column(column, width=width, anchor=anchor, stretch=stretch)

    tree.tag_configure("even", background="#ffffff")
    tree.tag_configure("odd", background=COLOR_ROW_ALT)
    return tree


def fill_tree(tree, rows, value_getter):
    """清空并填充表格；value_getter 返回与 columns 对应的元组。"""
    for item_id in tree.get_children():
        tree.delete(item_id)

    for index, row in enumerate(rows):
        tag = "odd" if index % 2 == 1 else "even"
        tree.insert(
            "",
            "end",
            iid=str(value_getter(row)[0]),
            tags=(tag,),
            values=value_getter(row),
        )


def display_text(value):
    """把数据库中的 None 和 Decimal 等类型转成表格可显示文本。"""
    if value is None:
        return ""
    return str(value)


def parse_int(value, field_name, minimum=None, maximum=None):
    """解析整数，失败时抛出带中文字段名的 ValueError。"""
    text = str(value).strip()
    if not text:
        raise ValueError(f"请输入{field_name}。")
    if not text.isdigit():
        raise ValueError(f"{field_name}必须是整数。")

    number = int(text)
    if minimum is not None and number < minimum:
        raise ValueError(f"{field_name}不能小于 {minimum}。")
    if maximum is not None and number > maximum:
        raise ValueError(f"{field_name}不能大于 {maximum}。")
    return number


def parse_decimal(value, field_name, minimum=None, maximum=None):
    """解析必填小数。"""
    text = str(value).strip()
    if not text:
        raise ValueError(f"请输入{field_name}。")
    try:
        number = float(text)
    except ValueError as exc:
        raise ValueError(f"{field_name}必须是数字。") from exc
    if minimum is not None and number < minimum:
        raise ValueError(f"{field_name}不能小于 {minimum}。")
    if maximum is not None and number > maximum:
        raise ValueError(f"{field_name}不能大于 {maximum}。")
    return number


def parse_optional_score(value, field_name):
    """解析可空成绩；空值返回 None。"""
    text = str(value).strip()
    if not text:
        return None
    try:
        score = float(text)
    except ValueError as exc:
        raise ValueError(f"{field_name}必须是数字。") from exc
    if not 0 <= score <= 100:
        raise ValueError(f"{field_name}必须在 0 到 100 之间。")
    return score


def current_semester():
    """根据当前月份生成常见的学年学期文本。"""
    today = datetime.now()
    year = today.year
    month = today.month

    if month >= 9:
        return f"{year}-{year + 1}-1"
    if month <= 1:
        return f"{year - 1}-{year}-1"
    return f"{year - 1}-{year}-2"


def database_error_message(exc):
    """把常见数据库异常转换成适合界面提示的中文。"""
    if isinstance(exc, IntegrityError):
        code = exc.args[0] if exc.args else None
        if code == 1062:
            return "数据重复：业务编号、学号或同一学期的选课记录不能重复。"
        if code == 1452:
            return "关联数据不存在：请检查所选班级、学生或课程是否有效。"
        if code == 1451:
            return "该数据仍被其他记录引用，不能直接删除；请先处理关联数据。"
        if code == 1048:
            return "必填字段不能为空。"
    if isinstance(exc, DataError):
        code = exc.args[0] if exc.args else None
        if code == 1406:
            return "输入内容过长，请缩短后重试。"
        if code == 1366:
            return "数据格式不正确，请检查输入内容。"
        if code == 1264:
            return "数值超出允许范围，请检查后重试。"
    if isinstance(exc, OperationalError):
        code = exc.args[0] if exc.args else None
        if code == 1644 and len(exc.args) > 1:
            return str(exc.args[1])
        if code in (3819, 4025):
            return "数据不符合字段约束（如年龄、学分、成绩范围或状态取值），请检查后重试。"
    return str(exc)


class BaseTab(ttk.Frame):
    """所有选项卡的公共基类。"""

    def __init__(self, parent, set_status, on_data_changed=None):
        super().__init__(parent, style="Content.TFrame", padding=(18, 16, 18, 12))
        self.set_status = set_status
        self.on_data_changed = on_data_changed

    def notify_data_changed(self):
        """数据变化后通知主窗口刷新其他选项卡的下拉框和表格。"""
        if self.on_data_changed:
            self.on_data_changed(self)

    @staticmethod
    def show_warning(message):
        messagebox.showwarning("提示", message)

    @staticmethod
    def show_error(title, message):
        messagebox.showerror(title, message)

    @staticmethod
    def ask_confirm(message):
        return messagebox.askyesno("确认操作", message)
