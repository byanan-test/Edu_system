"""教学公告实体类。"""


class Announcement:
    """面向不同角色的教学公告，支持置顶展示。"""

    TARGET_ROLES = ("all", "teacher", "student")
    TARGET_LABELS = {
        "all": "全体",
        "teacher": "教师",
        "student": "学生",
    }

    def __init__(
        self,
        aid=None,
        title=None,
        content=None,
        target_role="all",
        pinned=0,
        publisher_id=None,
        publisher_name="系统",
        created_at=None,
        updated_at=None,
        target_class_id=None,
        class_name=None,
    ):
        self.id = aid
        self.title = title
        self.content = content
        self.target_role = target_role or "all"
        self.target_class_id = target_class_id
        self.class_name = class_name
        self.pinned = int(pinned or 0)
        self.publisher_id = publisher_id
        self.publisher_name = publisher_name or "系统"
        self.created_at = created_at
        self.updated_at = updated_at

    @property
    def target_label(self):
        return self.TARGET_LABELS.get(self.target_role, self.target_role)

    @property
    def pinned_label(self):
        return "置顶" if self.pinned else "普通"
