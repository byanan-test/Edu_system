"""教师任课维护、教师任教课程与成绩录入、成绩锁定接口。"""

from dao.course_dao import CourseDAO
from dao.course_teacher_dao import CourseTeacherDAO
from dao.enrollment_dao import EnrollmentDAO
from dao.student_dao import StudentDAO
from dao.teacher_dao import TeacherDAO
from models.course_teacher import CourseTeacher
from web.permissions import teacher_teaches_course
from web.validators import apply_teacher_scores
from web.web_helpers import build_in_condition, parse_int, parse_semester, serialize


class TeachingMixin:
    """管理员维护任课关系；教师查看任教课程、录入成绩；管理员锁定/解锁成绩。"""

    def _require_teacher_id(self, ctx):
        """返回当前教师账号绑定的教师编号；未绑定时输出 403 并返回 None。"""
        teacher_id = (ctx.user or {}).get("teacher_id")
        if not teacher_id:
            self.send_json(403, {"error": "当前教师账号未绑定教师档案，请联系管理员。"})
            return None
        return teacher_id

    def api_course_teachers(self, ctx):
        """管理员维护课程任课教师：查询、新增与删除；访问角色由路由表限制为管理员。"""
        db = ctx.db
        dao = CourseTeacherDAO(db)
        parts = ctx.parts

        if ctx.method == "GET":
            if len(parts) >= 3:
                assignment_id = parse_int(parts[2], "任课关系编号")
                item = dao.get_by_id(assignment_id)
                if item is None:
                    self.send_json(404, {"error": "任课关系不存在或已被删除。"})
                    return
                self.send_json(200, {"item": serialize(item)})
                return

            query = ctx.query
            filters = {}
            for key, label in (("course_id", "课程编号"), ("teacher_id", "教师编号")):
                value = query.get(key, [""])[0].strip()
                if value:
                    filters[key] = parse_int(value, label)
            semester_text = query.get("semester", [""])[0].strip()
            if semester_text:
                filters["semester"] = parse_semester(semester_text)

            result = dao.query(
                keyword=query.get("keyword", [""])[0].strip(),
                filters=filters,
                sort=query.get("sort", [""])[0].strip() or None,
                order=query.get("order", [""])[0].strip() or None,
                page=query.get("page", ["1"])[0],
                page_size=query.get("page_size", ["10"])[0],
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

        if ctx.method == "POST" and len(parts) == 2:
            data = self.read_json()
            course_id = parse_int(data.get("course_id"), "课程")
            teacher_id = parse_int(data.get("teacher_id"), "教师")
            semester = parse_semester(data.get("semester"))
            course = CourseDAO(db).get_by_id(course_id)
            if course is None:
                raise ValueError("课程不存在，请刷新后重试。")
            teacher = TeacherDAO(db).get_by_id(teacher_id)
            if teacher is None:
                raise ValueError("教师不存在，请刷新后重试。")
            if dao.is_teaching(teacher_id, course_id, semester):
                raise ValueError("该教师已担任该课程该学期的任课教师，不能重复添加。")

            assignment = CourseTeacher(course_id=course_id, teacher_id=teacher_id, semester=semester)
            dao.add(assignment)
            self.audit(
                db,
                ctx.user,
                "create",
                "course_teachers",
                assignment.id,
                f"新增任课关系：{teacher.name} - {course.course_name}（{semester}）",
            )
            created = dao.get_by_id(assignment.id) or assignment
            self.send_json(
                201,
                {
                    "success": True,
                    "id": assignment.id,
                    "item": serialize(created),
                },
            )
            return

        if ctx.method == "DELETE" and len(parts) >= 3:
            assignment_id = parse_int(parts[2], "任课关系编号")
            existing = dao.get_by_id(assignment_id)
            if existing is None:
                self.send_json(404, {"error": "任课关系不存在或已被删除。"})
                return
            dao.delete_by_id(assignment_id)
            teacher_label = existing.teacher_name or f"教师编号 {existing.teacher_id}"
            course_label = existing.course_name or f"课程编号 {existing.course_id}"
            self.audit(
                db,
                ctx.user,
                "delete",
                "course_teachers",
                assignment_id,
                f"删除任课关系：{teacher_label} - {course_label}（{existing.semester}）",
            )
            self.send_json(200, {"success": True, "rows": 1})
            return

        self.send_json(405, {"error": "不支持的请求方法。"})

    def api_my_teaching_courses(self, ctx):
        """教师查看本人任教课程，可按学期过滤。"""
        teacher_id = self._require_teacher_id(ctx)
        if teacher_id is None:
            return
        semester_text = ctx.query.get("semester", [""])[0].strip()
        semester = parse_semester(semester_text) if semester_text else None
        items = CourseTeacherDAO(ctx.db).list_by_teacher(teacher_id, semester)
        self.send_json(200, {"items": [serialize(item) for item in items], "total": len(items)})

    def api_my_teaching_enrollments(self, ctx):
        """教师查看任教课程中属于授权班级的学生选课与成绩。

        任课关系决定可教课程，授权班级决定可管学生，两者取交集；已退课记录不展示。
        """
        teacher_id = self._require_teacher_id(ctx)
        if teacher_id is None:
            return
        query = ctx.query
        semester_text = query.get("semester", [""])[0].strip()
        semester = parse_semester(semester_text) if semester_text else None
        course_text = query.get("course_id", [""])[0].strip()
        course_id = parse_int(course_text, "课程") if course_text else None

        class_ids = ctx.teacher_class_ids or []
        if not class_ids:
            self.send_json(200, {"items": [], "total": 0, "page": 1, "page_size": 0})
            return

        class_condition, class_params = build_in_condition("s.class_id", class_ids)
        conditions = [
            (class_condition, class_params),
            (
                "EXISTS (SELECT 1 FROM course_teachers ct "
                "WHERE ct.course_id = e.course_id AND ct.teacher_id = %s AND ct.semester = e.semester)",
                [teacher_id],
            ),
            ("e.status <> %s", ["已退课"]),
        ]
        filters = {}
        if course_id is not None:
            filters["course_id"] = course_id
        if semester:
            filters["semester"] = semester

        result = EnrollmentDAO(ctx.db).query(
            keyword=query.get("keyword", [""])[0].strip(),
            filters=filters,
            sort=query.get("sort", [""])[0].strip() or None,
            order=query.get("order", [""])[0].strip() or None,
            page=query.get("page", ["1"])[0],
            page_size=query.get("page_size", ["10"])[0],
            extra_conditions=conditions,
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

    def api_my_teaching_score_save(self, ctx, enrollment_id):
        """教师保存任教课程学生成绩：校验授权班级与任课关系，锁定后不可修改。"""
        teacher_id = self._require_teacher_id(ctx)
        if teacher_id is None:
            return
        enrollment_id = parse_int(enrollment_id, "选课记录编号")
        data = self.read_json()
        db = ctx.db
        dao = EnrollmentDAO(db)
        existing = dao.get_by_id(enrollment_id)
        if existing is None:
            self.send_json(404, {"error": "选课记录不存在。"})
            return

        student = StudentDAO(db).get_by_id(existing.student_id)
        if student is None:
            self.send_json(404, {"error": "学生不存在。"})
            return
        if student.class_id not in (ctx.teacher_class_ids or []):
            self.send_json(403, {"error": "只能录入已授权班级学生的成绩。"})
            return
        if not teacher_teaches_course(db, teacher_id, existing.course_id, existing.semester):
            self.send_json(403, {"error": "您不是该课程该学期的任课教师，不能录入成绩。"})
            return
        if existing.score_locked:
            raise ValueError("该成绩已锁定，不能修改；如需修改请联系管理员解锁。")

        apply_teacher_scores(existing, data)
        row_count = dao.update(existing)
        student_label = existing.student_name or student.name
        course_label = existing.course_name or f"课程编号 {existing.course_id}"
        self.audit(
            db,
            ctx.user,
            "update",
            "enrollments",
            enrollment_id,
            f"教师录入成绩：{student_label} - {course_label}（{existing.semester}）",
        )
        self.send_json(
            200,
            {
                "success": True,
                "rows": row_count,
                "enrollment": serialize(existing),
            },
        )

    def api_enrollment_lock(self, ctx, enrollment_id):
        """管理员锁定成绩，锁定后教师不能修改。"""
        self._set_enrollment_score_lock(ctx, enrollment_id, True)

    def api_enrollment_unlock(self, ctx, enrollment_id):
        """管理员解锁成绩，解锁后允许教师修改。"""
        self._set_enrollment_score_lock(ctx, enrollment_id, False)

    def _set_enrollment_score_lock(self, ctx, enrollment_id, locked):
        enrollment_id = parse_int(enrollment_id, "选课记录编号")
        db = ctx.db
        dao = EnrollmentDAO(db)
        existing = dao.get_by_id(enrollment_id)
        if existing is None:
            self.send_json(404, {"error": "选课记录不存在。"})
            return
        target = 1 if locked else 0
        if int(existing.score_locked or 0) == target:
            self.send_json(200, {"success": True, "rows": 0, "score_locked": target})
            return
        row_count = dao.set_score_locked(enrollment_id, target)
        action = "lock" if locked else "unlock"
        student_label = existing.student_name or f"学生编号 {existing.student_id}"
        course_label = existing.course_name or f"课程编号 {existing.course_id}"
        self.audit(
            db,
            ctx.user,
            action,
            "enrollments",
            enrollment_id,
            f"{'锁定' if locked else '解锁'}成绩：{student_label} - {course_label}（{existing.semester}）",
        )
        self.send_json(200, {"success": True, "rows": row_count, "score_locked": target})
