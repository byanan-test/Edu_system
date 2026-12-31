"""统计数据访问对象：为数据看板提供只读汇总指标。"""


class StatsDAO:
    """统计查询类，不修改任何业务数据。"""

    def __init__(self, database_manager):
        self.db = database_manager

    def get_summary(self):
        """返回概览数量、成绩指标和各类分布数据。"""
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                counts = self._counts(cursor)
                scores = self._scores(cursor)
                score_distribution = self._score_distribution(cursor)
                semester_trend = self._semester_trend(cursor)
                students_by_status = self._group(
                    cursor,
                    """
                    SELECT status AS label, COUNT(*) AS total
                    FROM students
                    GROUP BY status
                    ORDER BY total DESC, status ASC
                    """,
                    "status",
                )
                enrollments_by_status = self._group(
                    cursor,
                    """
                    SELECT status AS label, COUNT(*) AS total
                    FROM enrollments
                    GROUP BY status
                    ORDER BY total DESC, status ASC
                    """,
                    "status",
                )
                students_by_major = self._group(
                    cursor,
                    """
                    SELECT COALESCE(m.major_name, '未设置专业') AS label,
                           COUNT(*) AS total
                    FROM students s
                    LEFT JOIN majors m ON s.major_id = m.id
                    GROUP BY COALESCE(m.major_name, '未设置专业')
                    ORDER BY total DESC, label ASC
                    """,
                    "major_name",
                )
                courses_by_type = self._group(
                    cursor,
                    """
                    SELECT course_type AS label, COUNT(*) AS total
                    FROM courses
                    GROUP BY course_type
                    ORDER BY total DESC, course_type ASC
                    """,
                    "course_type",
                )
                top_courses = self._group(
                    cursor,
                    """
                    SELECT c.course_name AS label, COUNT(*) AS total
                    FROM enrollments e
                    INNER JOIN courses c ON e.course_id = c.id
                    WHERE e.status <> '已退课'
                    GROUP BY c.id, c.course_name
                    ORDER BY total DESC, c.id ASC
                    LIMIT 5
                    """,
                    "course_name",
                )
        finally:
            connection.close()

        return {
            "counts": counts,
            "scores": scores,
            "score_distribution": score_distribution,
            "semester_trend": semester_trend,
            "students_by_status": students_by_status,
            "enrollments_by_status": enrollments_by_status,
            "students_by_major": students_by_major,
            "courses_by_type": courses_by_type,
            "top_courses": top_courses,
        }

    @staticmethod
    def _counts(cursor):
        """统计各业务表的数据量。"""
        cursor.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM majors) AS major_count,
                (SELECT COUNT(*) FROM classes) AS class_count,
                (SELECT COUNT(*) FROM students) AS student_count,
                (SELECT COUNT(*) FROM courses) AS course_count,
                (SELECT COUNT(*) FROM enrollments) AS enrollment_count
            """
        )
        row = cursor.fetchone()
        return {
            "majors": int(row["major_count"]),
            "classes": int(row["class_count"]),
            "students": int(row["student_count"]),
            "courses": int(row["course_count"]),
            "enrollments": int(row["enrollment_count"]),
        }

    @staticmethod
    def _scores(cursor):
        """统计已录入总评成绩的均值、极值和及格率。"""
        cursor.execute(
            """
            SELECT
                COUNT(final_score) AS scored_count,
                AVG(final_score) AS avg_final,
                MAX(final_score) AS max_final,
                MIN(final_score) AS min_final,
                SUM(CASE WHEN final_score >= 60 THEN 1 ELSE 0 END) AS pass_count
            FROM enrollments
            WHERE status <> '已退课'
            """
        )
        row = cursor.fetchone()
        scored_count = int(row["scored_count"] or 0)
        pass_count = int(row["pass_count"] or 0)
        return {
            "scored_count": scored_count,
            "avg_final": (
                round(float(row["avg_final"]), 2)
                if row["avg_final"] is not None
                else None
            ),
            "max_final": (
                float(row["max_final"]) if row["max_final"] is not None else None
            ),
            "min_final": (
                float(row["min_final"]) if row["min_final"] is not None else None
            ),
            "pass_rate": (
                round(pass_count / scored_count * 100, 1) if scored_count else 0.0
            ),
        }

    @staticmethod
    def _score_distribution(cursor):
        """统计非退课记录的总评分数段分布。"""
        cursor.execute(
            """
            SELECT
                SUM(CASE WHEN final_score >= 90 THEN 1 ELSE 0 END) AS seg_90,
                SUM(CASE WHEN final_score >= 80 AND final_score < 90 THEN 1 ELSE 0 END) AS seg_80,
                SUM(CASE WHEN final_score >= 70 AND final_score < 80 THEN 1 ELSE 0 END) AS seg_70,
                SUM(CASE WHEN final_score >= 60 AND final_score < 70 THEN 1 ELSE 0 END) AS seg_60,
                SUM(CASE WHEN final_score < 60 THEN 1 ELSE 0 END) AS seg_fail
            FROM enrollments
            WHERE status <> '已退课' AND final_score IS NOT NULL
            """
        )
        row = cursor.fetchone()
        return [
            {"segment": "90-100", "count": int(row["seg_90"] or 0)},
            {"segment": "80-89", "count": int(row["seg_80"] or 0)},
            {"segment": "70-79", "count": int(row["seg_70"] or 0)},
            {"segment": "60-69", "count": int(row["seg_60"] or 0)},
            {"segment": "60 以下", "count": int(row["seg_fail"] or 0)},
        ]

    @staticmethod
    def _semester_trend(cursor):
        """按学期统计选课数、平均总评与及格率。"""
        cursor.execute(
            """
            SELECT semester,
                   COUNT(*) AS total,
                   AVG(final_score) AS avg_final,
                   COUNT(final_score) AS scored_count,
                   SUM(CASE WHEN final_score >= 60 THEN 1 ELSE 0 END) AS pass_count
            FROM enrollments
            WHERE status <> '已退课'
            GROUP BY semester
            ORDER BY semester ASC
            """
        )
        rows = cursor.fetchall()
        trend = []
        for row in rows:
            scored_count = int(row["scored_count"] or 0)
            pass_count = int(row["pass_count"] or 0)
            trend.append({
                "semester": row["semester"],
                "count": int(row["total"]),
                "avg_final": (
                    round(float(row["avg_final"]), 2)
                    if row["avg_final"] is not None
                    else None
                ),
                "pass_rate": (
                    round(pass_count / scored_count * 100, 1)
                    if scored_count
                    else 0.0
                ),
            })
        return trend

    @staticmethod
    def _group(cursor, sql, key_name):
        """执行分组统计并把结果转换为前端易用的字典列表。"""
        cursor.execute(sql)
        rows = cursor.fetchall()
        return [
            {key_name: row["label"], "count": int(row["total"])}
            for row in rows
        ]
