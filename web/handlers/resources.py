"""通用资源接口：统计/成绩单/选课设置/模拟数据/选项与业务表 CRUD。"""

from pathlib import Path

from csv_transfer import build_transcript_export
from dao.class_dao import ClassDAO
from dao.course_dao import CourseDAO
from dao.major_dao import MajorDAO
from dao.settings_dao import SettingsDAO
from dao.stats_dao import StatsDAO
from dao.student_dao import StudentDAO
from dao.teacher_dao import TeacherDAO
from dao.transcript_dao import TranscriptDAO
from models.enrollment_window import evaluate_window
from seed_mock_data import cleanup_mock_data, seed_mock_data
from web.constants import RESOURCE_DAO, RESOURCE_LABELS, TEACHER_WRITABLE_RESOURCES
from web.permissions import teacher_teaches_course
from web.validators import (
    validate_course_capacity,
    validate_enrollment_course,
    validate_major_reference,
)
from web.web_helpers import (
    build_in_condition,
    build_model,
    clean_text,
    describe_model,
    extract_filters,
    get_model_id,
    parse_int,
    parse_optional_id,
    serialize,
)


class ResourcesMixin:
    """管理员/教师通用接口：看板、成绩单、选课设置、模拟数据与业务表 CRUD。"""

    def api_mock_seed(self, ctx):
        """生成 100 名模拟学生及对应选课成绩；访问角色由路由表限制为管理员。"""
        db = ctx.db
        result = seed_mock_data(db, count=100)
        self.audit(
            db,
            ctx.user,
            "seed",
            "students",
            None,
            "生成模拟数据：新增学生 "
            f"{result.get('students_created', 0)} 名、"
            f"选课 {result.get('enrollments_created', 0)} 条",
        )
        self.send_json(200, result)

    def api_mock_clean(self, ctx):
        """清除模拟学生、其选课记录与种子创建的空模拟班级；访问角色由路由表限制为管理员。"""
        db = ctx.db
        backup_dir = Path(__file__).resolve().parents[2] / "backups"
        result = cleanup_mock_data(db, backup_dir=str(backup_dir))
        self.audit(
            db,
            ctx.user,
            "clean",
            "students",
            None,
            "清除模拟数据：删除学生 "
            f"{result.get('students_deleted', 0)} 名、"
            f"选课 {result.get('enrollments_deleted', 0)} 条、"
            f"班级 {result.get('classes_deleted', 0)} 个",
        )
        self.send_json(200, result)

    def api_enrollment_settings(self, ctx):
        """选课时间窗设置读写；访问角色由路由表限制为管理员。"""
        db = ctx.db
        if ctx.method == "GET":
            settings = SettingsDAO(db).get_window_settings()
            self.send_json(
                200,
                {
                    "settings": settings,
                    "window": evaluate_window(settings),
                },
            )
            return
        if ctx.method == "PUT":
            data = self.read_json()
            settings = SettingsDAO(db).set_window_settings(data)
            self.audit(
                db,
                ctx.user,
                "update",
                "settings",
                None,
                "更新选课时间窗："
                f"{'开放' if settings['enrollment_open'] == '1' else '关闭'}，"
                f"学期 {settings['enrollment_semester'] or '默认'}",
            )
            self.send_json(
                200,
                {
                    "success": True,
                    "settings": settings,
                    "window": evaluate_window(settings),
                },
            )
            return
        self.send_json(405, {"error": "不支持的请求方法。"})

    def api_stats(self, ctx):
        """数据看板汇总指标；访问角色由路由表限制为管理员。"""
        self.send_json(200, StatsDAO(ctx.db).get_summary())

    def _load_transcript(self, ctx, denied_message):
        """按查询参数加载成绩单，并处理教师只能查看授权班级的限制。

        返回 (student_id, transcript)；失败时已输出错误响应并返回 None。
        """
        db = ctx.db
        student_id_text = ctx.query.get("student_id", [""])[0].strip()
        if not student_id_text:
            raise ValueError("请选择学生。")
        student_id = parse_int(student_id_text, "学生")
        if ctx.role == "teacher":
            student = StudentDAO(db).get_by_id(student_id)
            if student is None:
                self.send_json(404, {"error": "学生不存在。"})
                return None
            if student.class_id not in ctx.teacher_class_ids:
                self.send_json(403, {"error": denied_message})
                return None
        transcript = TranscriptDAO(db).get_transcript(student_id)
        if transcript is None:
            self.send_json(404, {"error": "学生不存在。"})
            return None
        return student_id, transcript

    def api_transcript(self, ctx):
        """查看学生成绩单。"""
        loaded = self._load_transcript(ctx, "不能查看未授权班级的成绩单。")
        if loaded is None:
            return
        _, transcript = loaded
        self.send_json(200, transcript)

    def api_transcript_export(self, ctx):
        """导出学生成绩单 CSV。"""
        loaded = self._load_transcript(ctx, "不能导出未授权班级的成绩单。")
        if loaded is None:
            return
        student_id, transcript = loaded
        headers, rows = build_transcript_export(transcript)
        self.audit(
            ctx.db,
            ctx.user,
            "export",
            "transcripts",
            student_id,
            f"导出成绩单：{transcript['student']['name']}",
        )
        self.send_csv("transcript.csv", headers, rows)

    def _send_options(self, ctx):
        """返回筛选下拉框所需的选项数据；教师仅能看到授权班级相关选项。"""
        db = ctx.db
        role = ctx.role
        teacher_class_ids = ctx.teacher_class_ids
        class_dao = ClassDAO(db)
        student_dao = StudentDAO(db)
        class_items = class_dao.get_all()
        student_items = student_dao.get_all()
        if role == "teacher":
            allowed_ids = set(teacher_class_ids or [])
            class_items = [item for item in class_items if item.cid in allowed_ids]
            student_items = [item for item in student_items if item.class_id in allowed_ids]
        self.send_json(
            200,
            {
                "classes": [serialize(item) for item in class_items],
                "students": [serialize(item) for item in student_items],
                "courses": [serialize(item) for item in CourseDAO(db).get_all()],
                "majors": [serialize(item) for item in MajorDAO(db).get_all()],
                "teachers": ([serialize(item) for item in TeacherDAO(db).get_all()] if role == "admin" else []),
            },
        )

    def api_resource_crud(self, ctx):
        """通用业务表接口：/api/<resource>[/<id>] 的查询、新增、修改与删除。"""
        db = ctx.db
        method = ctx.method
        query = ctx.query
        parts = ctx.parts
        current_user = ctx.user
        role = ctx.role

        # 写入限制：只读角色一律拒绝；教师只能维护授权班级的学生与选课成绩
        if method != "GET":
            if role not in ("admin", "teacher"):
                self.send_json(
                    403,
                    {
                        "error": "当前账号为只读角色，不能执行新增、修改或删除操作。",
                    },
                )
                return
            write_resource = parts[1] if len(parts) >= 2 else ""
            if role == "teacher" and write_resource not in TEACHER_WRITABLE_RESOURCES:
                self.send_json(
                    403,
                    {
                        "error": "教师只能维护授权班级的学生与选课成绩。",
                    },
                )
                return

        if len(parts) < 2:
            self.send_json(404, {"error": "接口路径不正确。"})
            return

        resource = parts[1]
        allowed_resources = set(RESOURCE_DAO) | {"options"}
        if resource not in allowed_resources:
            self.send_json(404, {"error": "不支持的数据模块。"})
            return

        if resource == "options" and method == "GET":
            self._send_options(ctx)
            return

        if resource not in RESOURCE_DAO:
            self.send_json(405, {"error": "不支持的请求方法。"})
            return

        if role == "teacher" and resource == "teachers":
            self.send_json(403, {"error": "只有管理员可以管理教师档案。"})
            return

        teacher_class_ids = ctx.teacher_class_ids
        teacher_scope_conditions = None
        if role == "teacher":
            if teacher_class_ids:
                student_condition, student_params = build_in_condition("s.class_id", teacher_class_ids)
                teacher_scope_conditions = [(student_condition, student_params)]
            else:
                teacher_scope_conditions = []

        dao_class = RESOURCE_DAO[resource]
        dao = dao_class(db)
        resource_id = None
        if len(parts) >= 3:
            try:
                resource_id = int(parts[2])
            except ValueError:
                self.send_json(400, {"error": "记录编号必须是整数。"})
                return

        if method == "GET":
            keyword = query.get("keyword", [""])[0].strip()
            student_id_text = query.get("student_id", [""])[0].strip()

            if resource == "courses" and student_id_text:
                student_id = parse_int(student_id_text, "学生")
                student = StudentDAO(db).get_by_id(student_id)
                if student is None:
                    raise ValueError("学生不存在。")
                if role == "teacher" and student.class_id not in (teacher_class_ids or []):
                    self.send_json(403, {"error": "不能操作未授权班级学生的选课。"})
                    return
                items = CourseDAO(db).list_available_for_student(student_id)
                self.send_json(
                    200,
                    {
                        "items": [serialize(item) for item in items],
                        "total": len(items),
                        "page": 1,
                        "page_size": 0,
                    },
                )
                return

            list_conditions = None
            teacher_scoped_resources = TEACHER_WRITABLE_RESOURCES | {"classes"}
            if role == "teacher" and resource in teacher_scoped_resources:
                if not teacher_class_ids:
                    self.send_json(
                        200,
                        {
                            "items": [],
                            "total": 0,
                            "page": 1,
                            "page_size": 0,
                        },
                    )
                    return
                if resource == "classes":
                    condition, params = build_in_condition("c.id", teacher_class_ids)
                    list_conditions = [(condition, params)]
                else:
                    list_conditions = teacher_scope_conditions

            result = dao.query(
                keyword=keyword,
                filters=extract_filters(resource, query),
                sort=query.get("sort", [""])[0].strip() or None,
                order=query.get("order", [""])[0].strip() or None,
                page=query.get("page", ["1"])[0],
                page_size=query.get("page_size", ["10"])[0],
                extra_conditions=list_conditions,
            )
            self.send_json(
                200,
                {
                    "items": [serialize(item) for item in result["items"]],
                    "total": result["total"],
                    "page": result["page"],
                    "page_size": result["page_size"],
                },
            )
            return

        if method == "POST" and resource_id is None:
            data = self.read_json()
            if role == "teacher":
                allowed_ids = set(teacher_class_ids or [])
                if resource == "students":
                    target_class_id = parse_optional_id(data.get("class_id"))
                    if target_class_id not in allowed_ids:
                        self.send_json(
                            403,
                            {
                                "error": "只能在已授权班级中新增学生。",
                            },
                        )
                        return
                elif resource == "enrollments":
                    target_student_id = parse_int(data.get("student_id"), "学生")
                    target_student = StudentDAO(db).get_by_id(target_student_id)
                    if target_student is None:
                        self.send_json(404, {"error": "学生不存在。"})
                        return
                    if target_student.class_id not in allowed_ids:
                        self.send_json(
                            403,
                            {
                                "error": "只能为授权班级的学生安排选课和成绩。",
                            },
                        )
                        return

            validate_major_reference(db, resource, data)
            model = build_model(resource, data)

            if resource == "enrollments":
                if role == "teacher" and not teacher_teaches_course(
                    db,
                    (current_user or {}).get("teacher_id"),
                    model.course_id,
                    model.semester,
                ):
                    self.send_json(403, {"error": "只能维护本人任教课程和授权班级学生的成绩。"})
                    return
                validate_enrollment_course(db, model.student_id, model.course_id)
                if model.status != "已退课":
                    validate_course_capacity(db, model.course_id, model.semester)

            dao.add(model)
            model_id = get_model_id(model)
            self.audit(
                db,
                current_user,
                "create",
                resource,
                model_id,
                f"新增{RESOURCE_LABELS.get(resource, resource)}：{describe_model(model)}",
            )
            self.send_json(
                201,
                {
                    "success": True,
                    "id": model_id,
                },
            )
            return

        if method == "PUT" and resource_id is not None:
            data = self.read_json()
            existing = None
            if resource == "enrollments":
                existing = dao.get_by_id(resource_id)
                if existing is None:
                    self.send_json(404, {"error": "记录不存在或已被删除。"})
                    return
                if clean_text(data.get("student_id")) is None:
                    data["student_id"] = existing.student_id
                if clean_text(data.get("course_id")) is None:
                    data["course_id"] = existing.course_id

            if role == "teacher":
                allowed_ids = set(teacher_class_ids or [])
                if resource == "students":
                    existing_student = StudentDAO(db).get_by_id(resource_id)
                    if existing_student is None:
                        self.send_json(404, {"error": "学生不存在或已被删除。"})
                        return
                    new_class_id = parse_optional_id(data.get("class_id"))
                    if existing_student.class_id not in allowed_ids or new_class_id not in allowed_ids:
                        self.send_json(
                            403,
                            {
                                "error": "只能在已授权班级范围内调整学生信息。",
                            },
                        )
                        return
                elif resource == "enrollments":
                    if existing is None:
                        self.send_json(404, {"error": "选课记录不存在或已被删除。"})
                        return
                    target_student = StudentDAO(db).get_by_id(existing.student_id)
                    if target_student is None or target_student.class_id not in allowed_ids:
                        self.send_json(
                            403,
                            {
                                "error": "只能维护授权班级学生的选课和成绩。",
                            },
                        )
                        return

            validate_major_reference(db, resource, data)
            model = build_model(resource, data, resource_id)
            if resource == "enrollments":
                if role == "teacher":
                    teacher_id = (current_user or {}).get("teacher_id")
                    if not (
                        teacher_teaches_course(db, teacher_id, existing.course_id, existing.semester)
                        and teacher_teaches_course(db, teacher_id, model.course_id, model.semester)
                    ):
                        self.send_json(403, {"error": "只能维护本人任教课程和授权班级学生的成绩。"})
                        return
                if existing is not None and existing.score_locked:
                    raise ValueError("该成绩已锁定，请先解锁后再修改。")
            if resource == "enrollments" and model.status != "已退课":
                changed = (
                    existing is None
                    or existing.status == "已退课"
                    or existing.course_id != model.course_id
                    or existing.semester != model.semester
                )
                if changed:
                    validate_course_capacity(db, model.course_id, model.semester, exclude_id=resource_id)
            row_count = dao.update(model)
            if row_count == 0:
                self.send_json(404, {"error": "记录不存在或已被删除。"})
                return
            self.audit(
                db,
                current_user,
                "update",
                resource,
                resource_id,
                f"修改{RESOURCE_LABELS.get(resource, resource)}：{describe_model(model)}",
            )
            self.send_json(200, {"success": True, "rows": row_count})
            return

        if method == "DELETE" and resource_id is not None:
            existing_enrollment = None
            if resource == "enrollments":
                existing_enrollment = dao.get_by_id(resource_id)
                if existing_enrollment is None:
                    self.send_json(404, {"error": "选课记录不存在或已被删除。"})
                    return
            if role == "teacher":
                allowed_ids = set(teacher_class_ids or [])
                if resource == "students":
                    existing_student = dao.get_by_id(resource_id)
                    if existing_student is None:
                        self.send_json(404, {"error": "学生不存在或已被删除。"})
                        return
                    if existing_student.class_id not in allowed_ids:
                        self.send_json(403, {"error": "不能删除未授权班级的学生。"})
                        return
                elif resource == "enrollments":
                    target_student = StudentDAO(db).get_by_id(existing_enrollment.student_id)
                    if target_student is None or target_student.class_id not in allowed_ids:
                        self.send_json(
                            403,
                            {
                                "error": "不能删除未授权班级学生的选课记录。",
                            },
                        )
                        return
                    teacher_id = (current_user or {}).get("teacher_id")
                    if not teacher_teaches_course(
                        db,
                        teacher_id,
                        existing_enrollment.course_id,
                        existing_enrollment.semester,
                    ):
                        self.send_json(403, {"error": "只能维护本人任教课程和授权班级学生的成绩。"})
                        return
            if existing_enrollment is not None and existing_enrollment.score_locked:
                raise ValueError("该成绩已锁定，请先解锁后再删除。")

            row_count = dao.delete_by_id(resource_id)
            if row_count == 0:
                self.send_json(404, {"error": "记录不存在或已被删除。"})
                return
            self.audit(
                db,
                current_user,
                "delete",
                resource,
                resource_id,
                f"删除{RESOURCE_LABELS.get(resource, resource)}（编号 {resource_id}）",
            )
            self.send_json(200, {"success": True, "rows": row_count})
            return

        self.send_json(405, {"error": "不支持的请求方法。"})
