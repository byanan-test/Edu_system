"""学生角色接口：本人档案、成绩单、自助选课与时间窗。"""

from csv_transfer import build_transcript_export
from dao.course_dao import CourseDAO
from dao.enrollment_dao import EnrollmentDAO
from dao.settings_dao import SettingsDAO
from dao.student_dao import StudentDAO
from dao.transcript_dao import TranscriptDAO
from models.enrollment import Enrollment
from models.enrollment_window import evaluate_window
from web.validators import validate_enrollment_course
from web.web_helpers import parse_int, serialize


class StudentPortalMixin:
    """学生账号可访问的接口；其余接口一律返回 403。"""

    def handle_student_api(self, db, method, path, parts, query, current_user):
        student_id = current_user.get("student_id")
        if method == "GET" and path == "/api/my/profile":
            if not student_id:
                self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                return
            student = StudentDAO(db).get_by_id(student_id)
            if student is None:
                self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
                return
            self.send_json(200, {"student": serialize(student)})
            return

        if method == "GET" and path == "/api/my/enrollments":
            if not student_id:
                self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                return
            result = EnrollmentDAO(db).query(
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
            return

        if method == "GET" and path == "/api/my/transcript":
            if not student_id:
                self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                return
            transcript = TranscriptDAO(db).get_transcript(student_id)
            if transcript is None:
                self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
                return
            self.send_json(200, transcript)
            return

        if method == "GET" and path == "/api/my/transcript/export":
            if not student_id:
                self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                return
            transcript = TranscriptDAO(db).get_transcript(student_id)
            if transcript is None:
                self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
                return
            headers, rows = build_transcript_export(transcript)
            self.audit(
                db,
                current_user,
                "export",
                "transcripts",
                student_id,
                f"导出本人成绩单：{transcript['student']['name']}",
            )
            self.send_csv("my_transcript.csv", headers, rows)
            return

        if method == "GET" and path == "/api/my/enrollment-window":
            settings = SettingsDAO(db).get_window_settings()
            self.send_json(200, evaluate_window(settings))
            return

        if method == "GET" and path == "/api/my/available-courses":
            if not student_id:
                self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                return
            student = StudentDAO(db).get_by_id(student_id)
            if student is None:
                self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
                return
            window = evaluate_window(SettingsDAO(db).get_window_settings())
            courses = CourseDAO(db).list_available_for_student(student_id)
            enrollments = EnrollmentDAO(db).query(
                filters={
                    "student_id": student_id,
                    "semester": window["semester"],
                },
                page="1",
                page_size="0",
            )
            enrolled_map = {item.course_id: item for item in enrollments["items"] if item.status != "已退课"}
            items = []
            for course in courses:
                data = serialize(course)
                enrollment = enrolled_map.get(course.cid)
                data["enrolled"] = enrollment is not None
                data["enrollment_id"] = enrollment.eid if enrollment else None
                data["enrollment_status"] = enrollment.status if enrollment else None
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
            return

        if method == "POST" and path == "/api/my/enrollments":
            if not student_id:
                self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                return
            data = self.read_json()
            window = evaluate_window(SettingsDAO(db).get_window_settings())
            if not window["open"]:
                raise ValueError(window["message"])
            course_id = parse_int(data.get("course_id"), "课程")
            student = StudentDAO(db).get_by_id(student_id)
            if student is None:
                self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
                return
            course = CourseDAO(db).get_by_id(course_id)
            if course is None:
                raise ValueError("课程不存在，请刷新后重试。")
            validate_enrollment_course(db, student_id, course_id)

            dao = EnrollmentDAO(db)
            existing = dao.get_by_student_course_semester(student_id, course_id, window["semester"])
            if existing is not None and existing.status != "已退课":
                raise ValueError("本学期已经选过该课程，不能重复选课。")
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
                db,
                current_user,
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
            return

        if method == "DELETE" and len(parts) >= 4 and parts[2] == "enrollments":
            if not student_id:
                self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                return
            enrollment_id = parse_int(parts[3], "选课记录编号")
            window = evaluate_window(SettingsDAO(db).get_window_settings())
            if not window["open"]:
                raise ValueError(window["message"])
            dao = EnrollmentDAO(db)
            existing = dao.get_by_id(enrollment_id)
            if existing is None or existing.student_id != student_id:
                self.send_json(404, {"error": "选课记录不存在。"})
                return
            if existing.status != "已选课":
                raise ValueError("只有“已选课”状态的记录可以退课。")
            if existing.usual_score is not None or existing.exam_score is not None or existing.final_score is not None:
                raise ValueError("已录入成绩的课程不能退课，请联系任课教师或管理员。")
            dao.delete_by_id(enrollment_id)
            course_label = existing.course_name or f"编号 {existing.course_id}"
            self.audit(
                db,
                current_user,
                "delete",
                "enrollments",
                enrollment_id,
                f"学生自助退课：{course_label}（{existing.semester}）",
            )
            self.send_json(200, {"success": True, "rows": 1})
            return

        self.send_json(
            403,
            {
                "error": "学生账号只能访问本人信息、选课和成绩接口。",
            },
        )
