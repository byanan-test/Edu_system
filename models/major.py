"""专业实体类模块。"""


class Major:
    """专业信息实体，对应 majors 表。"""

    def __init__(
        self,
        major_code,
        major_name,
        department=None,
        description=None,
        mid=None,
    ):
        self.mid = mid
        self.major_code = major_code
        self.major_name = major_name
        self.department = department
        self.description = description
