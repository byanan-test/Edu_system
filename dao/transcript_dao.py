"""学生成绩单数据访问对象。"""


class TranscriptDAO:
    """按学生聚合选课、成绩、学分与绩点。"""

    GPA_RULES = (
        (90, 4.0),
        (85, 3.7),
        (82, 3.3),
        (78, 3.0),
        (75, 2.7),
        (72, 2.3),
        (68, 2.0),
        (64, 1.5),
        (60, 1.0),
    )

    def __init__(self, database_manager):
        self.db = database_manager

    @classmethod
    def score_to_gpa(cls, score):
        """按常见 4.0 制把百分制总评换算为绩点。"""
        if score is None:
            return None
        for minimum, point in cls.GPA_RULES:
            if score >= minimum:
                return point
        return 0.0

    def get_transcript(self, student_id):
        """返回学生基本信息、选课成绩明细和汇总指标；学生不存在返回 None。"""
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT s.id, s.student_no, s.name, s.gender, s.age,
                           s.phone, s.status, s.description,
                           c.class_name, c.class_no,
                           m.major_name, m.major_code
                    FROM students s
                    LEFT JOIN classes c ON s.class_id = c.id
                    LEFT JOIN majors m ON s.major_id = m.id
                    WHERE s.id = %s
                    """,
                    (student_id,),
                )
                student_row = cursor.fetchone()
                if student_row is None:
                    return None

                cursor.execute(
                    """
                    SELECT e.id, e.semester, e.usual_score, e.exam_score,
                           e.final_score, e.status,
                           c.course_no, c.course_name, c.credit, c.course_type
                    FROM enrollments e
                    INNER JOIN courses c ON e.course_id = c.id
                    WHERE e.student_id = %s
                    ORDER BY e.semester DESC, e.id DESC
                    """,
                    (student_id,),
                )
                rows = cursor.fetchall()
        finally:
            connection.close()

        records = []
        passed_courses = 0
        earned_credits = 0.0
        attempted_credits = 0.0
        scored_list = []
        gpa_points = 0.0
        gpa_credits = 0.0

        for row in rows:
            credit = float(row["credit"] or 0)
            final_score = (
                float(row["final_score"])
                if row["final_score"] is not None
                else None
            )
            status = row["status"]
            gpa = self.score_to_gpa(final_score)

            if status != "已退课":
                attempted_credits += credit
                if final_score is not None:
                    scored_list.append(final_score)
                    gpa_points += gpa * credit
                    gpa_credits += credit
                    if final_score >= 60:
                        passed_courses += 1
                        earned_credits += credit

            records.append({
                "id": row["id"],
                "semester": row["semester"],
                "course_no": row["course_no"],
                "course_name": row["course_name"],
                "credit": credit,
                "course_type": row["course_type"],
                "usual_score": (
                    float(row["usual_score"])
                    if row["usual_score"] is not None
                    else None
                ),
                "exam_score": (
                    float(row["exam_score"])
                    if row["exam_score"] is not None
                    else None
                ),
                "final_score": final_score,
                "gpa": gpa,
                "status": status,
            })

        average_score = (
            round(sum(scored_list) / len(scored_list), 2)
            if scored_list
            else None
        )
        average_gpa = (
            round(gpa_points / gpa_credits, 2) if gpa_credits else None
        )

        return {
            "student": {
                "id": student_row["id"],
                "student_no": student_row["student_no"],
                "name": student_row["name"],
                "gender": student_row["gender"],
                "age": student_row["age"],
                "phone": student_row["phone"],
                "status": student_row["status"],
                "description": student_row["description"],
                "class_name": student_row["class_name"],
                "class_no": student_row["class_no"],
                "major_name": student_row["major_name"],
                "major_code": student_row["major_code"],
            },
            "records": records,
            "summary": {
                "total_courses": len(records),
                "passed_courses": passed_courses,
                "earned_credits": round(earned_credits, 1),
                "attempted_credits": round(attempted_credits, 1),
                "average_score": average_score,
                "gpa": average_gpa,
            },
        }
