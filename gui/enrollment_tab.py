"""选课与成绩管理选项卡。"""

import tkinter as tk
from tkinter import ttk

from models.enrollment import Enrollment
from gui.gui_support import (
    BaseTab,
    COLOR_CARD,
    COLOR_MUTED,
    create_card,
    create_table,
    current_semester,
    database_error_message,
    display_text,
    fill_tree,
    parse_optional_score,
)


class EnrollmentTab(BaseTab):
    """选课、成绩录入和查询界面。"""

    def __init__(self, parent, enrollment_dao, student_dao, course_dao,
                 set_status, on_data_changed=None):
        super().__init__(parent, set_status, on_data_changed)
        self.dao = enrollment_dao
        self.student_dao = student_dao
        self.course_dao = course_dao

        self.selected_id = None
        self.items_by_id = {}
        self.students = []
        self.courses = []
        self.student_label_to_id = {}
        self.course_label_to_id = {}

        self.student_var = tk.StringVar()
        self.course_var = tk.StringVar()
        self.semester_var = tk.StringVar(value=current_semester())
        self.usual_var = tk.StringVar()
        self.exam_var = tk.StringVar()
        self.final_var = tk.StringVar()
        self.status_var = tk.StringVar(value="已选课")
        self.keyword_var = tk.StringVar()

        self.student_combo = None
        self.course_combo = None
        self.tree = None

        self.create_widgets()
        self.refresh_options()
        self.refresh_table()

        self.usual_var.trace_add("write", lambda *_: self.recalculate_final())
        self.exam_var.trace_add("write", lambda *_: self.recalculate_final())

    def create_widgets(self):
        form_card = create_card(self, "选课与成绩")
        form_card.pack(fill="x", pady=(0, 14))

        form = ttk.Frame(form_card, style="Card.TFrame", padding=(18, 2, 18, 14))
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)

        ttk.Label(form, text="学生", style="Field.TLabel").grid(
            row=0, column=0, padx=(0, 10), pady=9, sticky="e")
        self.student_combo = ttk.Combobox(
            form, textvariable=self.student_var, state="readonly")
        self.student_combo.grid(
            row=0, column=1, padx=(0, 22), pady=9, sticky="ew")
        self.student_combo.bind("<<ComboboxSelected>>", self.on_student_changed)

        ttk.Label(form, text="课程", style="Field.TLabel").grid(
            row=0, column=2, padx=(0, 10), pady=9, sticky="e")
        self.course_combo = ttk.Combobox(
            form, textvariable=self.course_var, state="readonly")
        self.course_combo.grid(row=0, column=3, pady=9, sticky="ew")

        ttk.Label(form, text="学期", style="Field.TLabel").grid(
            row=1, column=0, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.semester_var).grid(
            row=1, column=1, padx=(0, 22), pady=9, sticky="ew")

        ttk.Label(form, text="状态", style="Field.TLabel").grid(
            row=1, column=2, padx=(0, 10), pady=9, sticky="e")
        ttk.Combobox(
            form, textvariable=self.status_var,
            values=["已选课", "已退课", "已完成", "不及格"],
            state="readonly",
        ).grid(row=1, column=3, pady=9, sticky="ew")

        ttk.Label(form, text="平时成绩", style="Field.TLabel").grid(
            row=2, column=0, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.usual_var).grid(
            row=2, column=1, padx=(0, 22), pady=9, sticky="ew")

        ttk.Label(form, text="考试成绩", style="Field.TLabel").grid(
            row=2, column=2, padx=(0, 10), pady=9, sticky="e")
        ttk.Entry(form, textvariable=self.exam_var).grid(
            row=2, column=3, pady=9, sticky="ew")

        ttk.Label(form, text="总评成绩", style="Field.TLabel").grid(
            row=3, column=0, padx=(0, 10), pady=9, sticky="e")
        final_entry = ttk.Entry(
            form, textvariable=self.final_var, state="readonly")
        final_entry.grid(row=3, column=1, padx=(0, 22), pady=9, sticky="ew")

        ttk.Label(
            form,
            text="总评 = 平时 30% + 考试 70%；成绩可先留空。",
            style="Field.TLabel",
            foreground=COLOR_MUTED,
        ).grid(row=3, column=2, columnspan=2, pady=9, sticky="w")

        button_bar = ttk.Frame(form_card, style="Card.TFrame", padding=(18, 0, 18, 16))
        button_bar.pack(fill="x")
        ttk.Button(
            button_bar, text="＋ 添加选课", style="Primary.TButton",
            command=self.add_item,
        ).pack(side="left", padx=(0, 10))
        ttk.Button(
            button_bar, text="保存成绩", style="Success.TButton",
            command=self.update_item,
        ).pack(side="left", padx=(0, 10))
        ttk.Button(
            button_bar, text="删除选中", style="Danger.TButton",
            command=self.delete_item,
        ).pack(side="left", padx=(0, 10))
        ttk.Button(
            button_bar, text="清空表单", style="Neutral.TButton",
            command=self.clear_form,
        ).pack(side="left")

        table_card = create_card(self, "选课成绩列表")
        table_card.pack(fill="both", expand=True)
        self.create_search_bar(table_card)

        columns = (
            "id", "student", "course", "semester",
            "usual_score", "exam_score", "final_score", "status",
        )
        headings = {
            "id": ("编号", 70, "center", False),
            "student": ("学生", 180, "w", True),
            "course": ("课程", 200, "w", True),
            "semester": ("学期", 150, "center", False),
            "usual_score": ("平时", 90, "center", False),
            "exam_score": ("考试", 90, "center", False),
            "final_score": ("总评", 90, "center", False),
            "status": ("状态", 100, "center", False),
        }
        self.tree = create_table(table_card, columns, headings)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

    def create_search_bar(self, card):
        search_bar = tk.Frame(card.title_row, bg=COLOR_CARD)
        search_bar.pack(side="right")
        tk.Label(
            search_bar, text="学生 / 课程 / 学期",
            bg=COLOR_CARD, fg=COLOR_MUTED,
            font=("Microsoft YaHei UI", 9),
        ).pack(side="left", padx=(0, 7))

        entry = ttk.Entry(search_bar, textvariable=self.keyword_var, width=20)
        entry.pack(side="left", padx=(0, 8))
        entry.bind("<Return>", lambda _event: self.search_items())
        ttk.Button(
            search_bar, text="查询", style="Primary.TButton",
            command=self.search_items,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            search_bar, text="全部", style="Neutral.TButton",
            command=self.refresh_table,
        ).pack(side="left")

    def student_label(self, student):
        identity = student.student_no or f"编号{student.sid}"
        return f"{student.name}（{identity}）"

    def course_label(self, course):
        return f"{course.course_name}（{course.course_no}）"

    def refresh_options(self):
        """重新加载学生和课程下拉框。"""
        current_student = self.student_var.get()
        current_course = self.course_var.get()

        try:
            self.students = self.student_dao.get_all()
        except Exception as exc:
            self.show_error("学生数据读取失败", database_error_message(exc))
            self.students = []

        try:
            self.courses = self.course_dao.get_all()
        except Exception as exc:
            self.show_error("课程数据读取失败", database_error_message(exc))
            self.courses = []

        self.student_label_to_id = {
            self.student_label(item): item.sid for item in self.students
        }
        student_labels = list(self.student_label_to_id.keys())
        self.student_combo["values"] = student_labels

        if current_student in student_labels:
            self.student_var.set(current_student)
        elif self.selected_id is None:
            self.student_var.set("")

        self.refresh_course_options(current_course)

    def refresh_course_options(self, preserve_label=None):
        """按当前学生的专业筛选可选课程：本专业课 + 公共课。"""
        current_label = preserve_label if preserve_label is not None else self.course_var.get()
        student_id = self.student_label_to_id.get(self.student_var.get())
        student = next(
            (item for item in self.students if item.sid == student_id), None
        )

        if student is None or student.major_id is None:
            courses = self.courses
        else:
            courses = [
                course for course in self.courses
                if course.major_id is None or course.major_id == student.major_id
            ]

        self.course_label_to_id = {
            self.course_label(item): item.cid for item in courses
        }
        labels = list(self.course_label_to_id.keys())
        self.course_combo["values"] = labels

        if current_label in labels:
            self.course_var.set(current_label)
        elif self.selected_id is None:
            self.course_var.set("")

    def on_student_changed(self, _event=None):
        """切换学生后重置课程选项，避免选到不符合专业规则的课程。"""
        self.course_var.set("")
        self.refresh_course_options()

    def set_student_by_id(self, student_id):
        for item in self.students:
            if item.sid == student_id:
                self.student_var.set(self.student_label(item))
                self.refresh_course_options()
                return
        self.student_var.set("")

    def set_course_by_id(self, course_id):
        for item in self.courses:
            if item.cid == course_id:
                label = self.course_label(item)
                if label not in self.course_label_to_id:
                    self.course_label_to_id[label] = item.cid
                    self.course_combo["values"] = list(self.course_label_to_id.keys())
                self.course_var.set(label)
                return
        self.course_var.set("")

    def recalculate_final(self):
        """输入平时或考试成绩时自动计算总评；成绩齐全时同步选课状态。"""
        try:
            usual = parse_optional_score(self.usual_var.get(), "平时成绩")
            exam = parse_optional_score(self.exam_var.get(), "考试成绩")
            final_score = Enrollment.calculate_final(usual, exam)
        except ValueError:
            self.final_var.set("")
            return

        if final_score is None:
            self.final_var.set("")
        else:
            self.final_var.set(f"{final_score:.2f}")

        if self.status_var.get() != "已退课":
            self.status_var.set(
                Enrollment.resolve_status(self.status_var.get(), final_score)
            )

    def build_object(self):
        student_id = self.student_label_to_id.get(self.student_var.get())
        course_id = self.course_label_to_id.get(self.course_var.get())
        semester = self.semester_var.get().strip()
        status = self.status_var.get().strip() or "已选课"

        if student_id is None:
            raise ValueError("请选择学生。")
        if course_id is None:
            raise ValueError("请选择课程。")
        if not semester:
            raise ValueError("请输入学期。")

        student = next(
            (item for item in self.students if item.sid == student_id), None
        )
        if student is None:
            raise ValueError("所选学生不存在，请刷新后重试。")
        if student.status != "在读":
            raise ValueError(
                f"只有“在读”状态的学生才能选课，该学生当前状态为“{student.status}”。"
            )
        if student.major_id is None:
            raise ValueError("该学生尚未设置专业，请先在学生管理中选择专业。")

        course = next(
            (item for item in self.courses if item.cid == course_id), None
        )
        if course is None:
            raise ValueError("所选课程不存在，请刷新后重试。")
        if course.major_id is not None and course.major_id != student.major_id:
            raise ValueError("只能选择该学生所属专业的课程，或专业为空的公共课程。")

        usual_score = parse_optional_score(self.usual_var.get(), "平时成绩")
        exam_score = parse_optional_score(self.exam_var.get(), "考试成绩")
        final_score = Enrollment.calculate_final(usual_score, exam_score)

        return Enrollment(
            eid=self.selected_id,
            student_id=student_id,
            course_id=course_id,
            semester=semester,
            usual_score=usual_score,
            exam_score=exam_score,
            final_score=final_score,
            status=Enrollment.resolve_status(status, final_score),
        )

    def clear_form(self):
        self.selected_id = None
        self.student_combo.config(state="readonly")
        self.course_combo.config(state="readonly")
        self.student_var.set("")
        self.course_var.set("")
        self.semester_var.set(current_semester())
        self.usual_var.set("")
        self.exam_var.set("")
        self.final_var.set("")
        self.status_var.set("已选课")
        self.keyword_var.set("")
        if self.tree.selection():
            self.tree.selection_remove(self.tree.selection())
        self.refresh_course_options("")
        self.set_status("选课表单已清空")

    def on_select(self, _event=None):
        selected = self.tree.selection()
        if not selected:
            return
        item = self.items_by_id.get(int(selected[0]))
        if item is None:
            return

        self.selected_id = item.eid
        self.set_student_by_id(item.student_id)
        self.set_course_by_id(item.course_id)
        self.semester_var.set(item.semester)
        self.usual_var.set(display_text(item.usual_score))
        self.exam_var.set(display_text(item.exam_score))
        self.final_var.set(display_text(item.final_score))
        self.status_var.set(item.status)
        # 选课记录创建后，学生和课程关联不通过编辑接口变更。
        self.student_combo.config(state="disabled")
        self.course_combo.config(state="disabled")
        self.set_status(f"已选中选课记录编号 {item.eid}")

    def load_rows(self, enrollments):
        self.items_by_id = {item.eid: item for item in enrollments}
        fill_tree(
            self.tree,
            enrollments,
            lambda item: (
                item.eid,
                f"{item.student_name}（{item.student_no or item.student_id}）",
                f"{item.course_name}（{item.course_no}）",
                item.semester,
                display_text(item.usual_score),
                display_text(item.exam_score),
                display_text(item.final_score),
                item.status,
            ),
        )
        self.set_status(f"共显示 {len(enrollments)} 条选课记录")

    def refresh_table(self, enrollments=None):
        if enrollments is None:
            try:
                enrollments = self.dao.get_all()
            except Exception as exc:
                self.show_error("查询失败", database_error_message(exc))
                return
        self.load_rows(enrollments)

    def search_items(self):
        keyword = self.keyword_var.get().strip()
        if not keyword:
            self.refresh_table()
            return
        try:
            enrollments = self.dao.search(keyword)
        except Exception as exc:
            self.show_error("查询失败", database_error_message(exc))
            return
        self.load_rows(enrollments)

    def add_item(self):
        try:
            enrollment = self.build_object()
            self.dao.add(enrollment)
        except ValueError as exc:
            self.show_warning(str(exc))
            return
        except Exception as exc:
            self.show_error("添加失败", database_error_message(exc))
            return

        self.clear_form()
        self.refresh_table()
        self.set_status("选课记录添加成功")

    def update_item(self):
        if self.selected_id is None:
            self.show_warning("请先选择要修改的选课记录。")
            return
        if not self.ask_confirm("确定保存成绩和选课状态吗？"):
            return

        try:
            enrollment = self.build_object()
            row_count = self.dao.update(enrollment)
        except ValueError as exc:
            self.show_warning(str(exc))
            return
        except Exception as exc:
            self.show_error("修改失败", database_error_message(exc))
            return

        if row_count == 0:
            self.show_warning("该记录可能已被删除，列表将刷新。")
        self.clear_form()
        self.refresh_table()
        self.set_status("成绩保存成功")

    def delete_item(self):
        if self.selected_id is None:
            self.show_warning("请先选择要删除的选课记录。")
            return
        if not self.ask_confirm("确定删除选中的选课记录吗？"):
            return

        try:
            self.dao.delete_by_id(self.selected_id)
        except Exception as exc:
            self.show_error("删除失败", database_error_message(exc))
            return

        self.clear_form()
        self.refresh_table()
        self.set_status("选课记录删除成功")
