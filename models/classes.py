"""班级实体类模块。"""


class SchoolClass:
    """班级实体类，对应数据库中的 classes 表。"""

    def __init__(
        self,
        class_no,
        class_name,
        grade,
        major,
        head_teacher=None,
        cid=None,
        major_id=None,
        major_name=None,
    ):
        self.cid = cid
        self.class_no = class_no
        self.class_name = class_name
        self.grade = grade
        self.major = major
        self.head_teacher = head_teacher
        self.major_id = major_id
        self.major_name = major_name or major

    def update_info(self, class_no, class_name, grade, major, head_teacher):
        """修改班级信息。"""
        self.class_no = class_no
        self.class_name = class_name
        self.grade = grade
        self.major = major
        self.head_teacher = head_teacher
