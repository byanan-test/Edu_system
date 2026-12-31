"""课程实体类模块。"""


class Course:
    """课程实体类，对应数据库中的 courses 表。"""

    def __init__(
        self,
        course_no,
        course_name,
        credit,
        class_hours,
        capacity=60,
        course_type="必修",
        description="无",
        cid=None,
        major_id=None,
        major_name=None,
        major_code=None,
    ):
        self.cid = cid
        self.course_no = course_no
        self.course_name = course_name
        self.credit = credit
        self.class_hours = class_hours
        self.capacity = 60 if capacity is None else capacity
        self.course_type = course_type
        self.description = description
        self.major_id = major_id
        self.major_name = major_name
        self.major_code = major_code

    def update_info(
        self,
        course_no,
        course_name,
        credit,
        class_hours,
        course_type,
        description,
        capacity=60,
    ):
        """修改课程信息。"""
        self.course_no = course_no
        self.course_name = course_name
        self.credit = credit
        self.class_hours = class_hours
        self.capacity = 60 if capacity is None else capacity
        self.course_type = course_type
        self.description = description
