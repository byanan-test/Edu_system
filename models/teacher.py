"""教师档案实体类。"""


class Teacher:
    """教师档案，可与系统登录账号绑定。"""

    def __init__(
        self,
        tid=None,
        teacher_no=None,
        name=None,
        department=None,
        title=None,
        account_id=None,
        account_username=None,
        account_status=None,
    ):
        self.tid = tid
        self.teacher_no = teacher_no
        self.name = name
        self.department = department
        self.title = title
        self.account_id = account_id
        self.account_username = account_username
        self.account_status = account_status
