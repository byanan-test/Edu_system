"""选课与成绩实体类模块。"""


class Enrollment:
    """选课记录实体类，对应数据库中的 enrollments 表。"""

    def __init__(
        self,
        student_id,
        course_id,
        semester,
        usual_score=None,
        exam_score=None,
        final_score=None,
        status="已选课",
        eid=None,
        student_name=None,
        student_no=None,
        course_name=None,
        course_no=None,
        score_locked=0,
    ):
        self.eid = eid
        self.student_id = student_id
        self.course_id = course_id
        self.semester = semester
        self.usual_score = usual_score
        self.exam_score = exam_score
        self.final_score = final_score
        self.status = status
        self.score_locked = 1 if score_locked else 0

        # 以下字段来自多表关联查询，只用于界面展示
        self.student_name = student_name
        self.student_no = student_no
        self.course_name = course_name
        self.course_no = course_no

    @staticmethod
    def calculate_final(usual_score, exam_score):
        """按平时成绩 30%、考试成绩 70% 计算总评；成绩不完整时返回 None。"""
        if usual_score is None or exam_score is None:
            return None
        return round(usual_score * 0.3 + exam_score * 0.7, 2)

    @staticmethod
    def resolve_status(status, final_score):
        """根据成绩自动判定选课状态；已退课状态保持不变。"""
        status = status or "已选课"
        if status == "已退课":
            return status
        if final_score is None:
            return "已选课" if status in ("已完成", "不及格") else status
        return "不及格" if final_score < 60 else "已完成"
