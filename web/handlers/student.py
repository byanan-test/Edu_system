"""学生角色接口：本人档案、成绩单、自助选课与时间窗。"""

from csv_transfer import build_transcript_export
from dao.course_dao import CourseDAO
from dao.enrollment_dao import EnrollmentDAO
from dao.settings_dao import SettingsDAO
from dao.student_dao import StudentDAO
from dao.transcript_dao import TranscriptDAO
from models.enrollment import Enrollment
from models.enrollment_window import evaluate_window
from web.validators import validate_course_capacity, validate_enrollment_course
from web.web_helpers import parse_int, serialize

STUDENT_DENIED_MESSAGE = "学生账号只能访问本人信息、选课和成绩接口。"


class StudentPortalMixin:
    """学生账号专用接口；路由表保证仅 role=student 会进入这些方法。"""

    def _require_student_id(self, ctx):
        """返回当前账号绑定的学生编号；未绑定时输出 403 并返回 None。"""
        student_id = ctx.user.get("student_id")
        if not student_id:
            self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
            return None
        return student_id

    def api_my_profile(self, ctx):
        """查看本人学籍档案。"""
        student_id = self._require_student_id(ctx)
        if student_id is None:
            return
        student = StudentDAO(ctx.db).get_by_id(student_id)
        if student is None:
            self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
            return
        self.send_json(200, {"student": serialize(student)})

    def api_my_enrollments(self, ctx):
        """查看本人全部选课成绩记录。"""
        student_id = self._require_student_id(ctx)
        if student_id is None:
            return
        result = EnrollmentDAO(ctx.db).query(
            filters={"student_id": student_id},
            page="1",
            page_size="0",
        )
        self.send_json(
            200,
            {
                "items": [serialize(item) for item in result["items"]],
                "total": result["total"],
            },
        )

    def api_my_transcript(self, ctx):
        """查看本人成绩单。"""
        student_id = self._require_student_id(ctx)
        if student_id is None:
            return
        transcript = TranscriptDAO(ctx.db).get_transcript(student_id)
        if transcript is None:
            self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
            return
        self.send_json(200, transcript)

    def api_my_transcript_export(self, ctx):
        """导出本人成绩单 CSV。"""
        student_id = self._require_student_id(ctx)
        if student_id is None:
            return
        transcript = TranscriptDAO(ctx.db).get_transcript(student_id)
        if transcript is None:
            self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
            return
        headers, rows = build_transcript_export(transcript)
        self.audit(
            ctx.db,
            ctx.user,
            "export",
            "transcripts",
            student_id,
            f"导出本人成绩单：{transcript['student']['name']}",
        )
        self.send_csv("my_transcript.csv", headers, rows)

    def api_my_enrollment_window(self, ctx):
        """查看当前选课时间窗，未绑定学生档案也可读取。"""
        settings = SettingsDAO(ctx.db).get_window_settings()
        self.send_json(200, evaluate_window(settings))

    def api_my_available_courses(self, ctx):
        """查看本学期可选课程及本人已选状态。"""
        student_id = self._require_student_id(ctx)
        if student_id is None:
            return
        student = StudentDAO(ctx.db).get_by_id(student_id)
        if student is None:
            self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
            return
        window = evaluate_window(SettingsDAO(ctx.db).get_window_settings())
        courses = CourseDAO(ctx.db).list_available_for_student(student_id)
        enrollments = EnrollmentDAO(ctx.db).query(
            filters={
                "student_id": student_id,
                "semester": window["semester"],
            },
            page="1",
            page_size="0",
        )
        enrolled_map = {item.course_id: item for item in enrollments["items"] if item.status != "已退课"}
        count_map = EnrollmentDAO(ctx.db).count_active_by_course_map(window["semester"])
        items = []
        for course in courses:
            data = serialize(course)
            enrollment = enrolled_map.get(course.cid)
            enrolled_count = count_map.get(course.cid, 0)
            capacity = course.capacity or 60
            data["enrolled"] = enrollment is not None
            data["enrollment_id"] = enrollment.eid if enrollment else None
            data["enrollment_status"] = enrollment.status if enrollment else None
            data["capacity"] = capacity
            data["enrolled_count"] = enrolled_count
            data["remaining"] = max(0, capacity - enrolled_count)
            items.append(data)
        self.send_json(
            200,
            {
                "items": items,
                "total": len(items),
                "window": window,
                "student_status": student.status,
            },
        )

    def api_my_enrollment_create(self, ctx):
        """学生自助选课；已退课的记录会恢复为已选课。"""
        student_id = self._require_student_id(ctx)
        if student_id is None:
            return
        data = self.read_json()
        window = evaluate_window(SettingsDAO(ctx.db).get_window_settings())
        if not window["open"]:
            raise ValueError(window["message"])
        course_id = parse_int(data.get("course_id"), "课程")
        student = StudentDAO(ctx.db).get_by_id(student_id)
        if student is None:
            self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
            return
        course = CourseDAO(ctx.db).get_by_id(course_id)
        if course is None:
            raise ValueError("课程不存在，请刷新后重试。")
        validate_enrollment_course(ctx.db, student_id, course_id)

        dao = EnrollmentDAO(ctx.db)
        existing = dao.get_by_student_course_semester(student_id, course_id, window["semester"])
        if existing is not None and existing.status != "已退课":
            raise ValueError("本学期已经选过该课程，不能重复选课。")
        validate_course_capacity(
            ctx.db,
            course_id,
            window["semester"],
            exclude_id=existing.eid if existing else None,
        )
        if existing is not None:
            existing.status = "已选课"
            existing.usual_score = None
            existing.exam_score = None
            existing.final_score = None
            dao.update(existing)
            enrollment_id = existing.eid
        else:
            enrollment = Enrollment(
                student_id=student_id,
                course_id=course_id,
                semester=window["semester"],
                status="已选课",
            )
            dao.add(enrollment)
            enrollment_id = enrollment.eid

        self.audit(
            ctx.db,
            ctx.user,
            "create",
            "enrollments",
            enrollment_id,
            f"学生自助选课：{course.course_name}（{window['semester']}）",
        )
        self.send_json(
            201,
            {
                "success": True,
                "id": enrollment_id,
                "semester": window["semester"],
            },
        )

    def api_my_enrollment_drop(self, ctx, enrollment_id):
        """学生自助退课：仅本人、已选课且未录入成绩的记录可退。

        退课不删除记录，而是把状态标记为“已退课”以保留选课历史；
        之后在选课时间窗内重新选同一门课时会恢复原记录并清空旧成绩。
        """
        student_id = self._require_student_id(ctx)
        if student_id is None:
            return
        enrollment_id = parse_int(enrollment_id, "选课记录编号")
        window = evaluate_window(SettingsDAO(ctx.db).get_window_settings())
        if not window["open"]:
            raise ValueError(window["message"])
        dao = EnrollmentDAO(ctx.db)
        existing = dao.get_by_id(enrollment_id)
        if existing is None or existing.student_id != student_id:
            self.send_json(404, {"error": "选课记录不存在。"})
            return
        if existing.status != "已选课":
            raise ValueError("只有“已选课”状态的记录可以退课。")
        if existing.score_locked:
            raise ValueError("该课程成绩已锁定，不能退课，请联系任课教师或管理员。")
        if existing.usual_score is not None or existing.exam_score is not None or existing.final_score is not None:
            raise ValueError("已录入成绩的课程不能退课，请联系任课教师或管理员。")
        existing.status = "已退课"
        row_count = dao.update(existing)
        course_label = existing.course_name or f"编号 {existing.course_id}"
        self.audit(
            ctx.db,
            ctx.user,
            "update",
            "enrollments",
            enrollment_id,
            f"学生自助退课：{course_label}（{existing.semester}）",
        )
        self.send_json(200, {"success": True, "rows": row_count})

    def api_student_denied(self, ctx):
        """学生访问未列出的接口时的统一 403。"""
        self.send_json(403, {"error": STUDENT_DENIED_MESSAGE})
