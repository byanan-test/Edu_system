"""教师任课关系实体类。"""


class CourseTeacher:
    """教师任课关系实体，对应数据库中的 course_teachers 表。

    除关系字段外，还携带课程与教师的展示字段（来自关联查询），供教师端课程列表使用。
    """

    def __init__(
        self,
        course_id,
        teacher_id,
        semester,
        ctid=None,
        course_no=None,
        course_name=None,
        credit=None,
        class_hours=None,
        capacity=None,
        course_type=None,
        teacher_no=None,
        teacher_name=None,
        department=None,
        title=None,
        enrolled_count=0,
    ):
        self.id = ctid
        self.course_id = course_id
        self.teacher_id = teacher_id
        self.semester = semester

        # 以下字段来自多表关联查询，只用于界面展示
        self.course_no = course_no
        self.course_name = course_name
        self.credit = credit
        self.class_hours = class_hours
        self.capacity = capacity
        self.course_type = course_type
        self.teacher_no = teacher_no
        self.teacher_name = teacher_name
        self.department = department
        self.title = title
        self.enrolled_count = int(enrolled_count or 0)
