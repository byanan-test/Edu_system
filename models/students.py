"""学生类模块：负责封装一名学生的基本信息。"""


class Student:
    """学生实体类，保存学籍、联系方式和所属班级等信息。"""

    def __init__(
        self,
        name,
        gender,
        age,
        phone,
        description,
        sid=None,
        student_no=None,
        class_id=None,
        status="在读",
        class_name=None,
        major_id=None,
        major_name=None,
        class_no=None,
        major_code=None,
        account_id=None,
        account_username=None,
        account_status=None,
    ):
        # sid 是数据库 students 表的主键编号
        self.sid = sid
        self.student_no = student_no
        self.name = name
        self.gender = gender
        self.age = age
        self.phone = phone
        self.description = description
        self.class_id = class_id
        self.status = status
        # class_name、major_name 等来自关联查询，只用于界面显示和导出
        self.class_name = class_name
        self.major_id = major_id
        self.major_name = major_name
        self.class_no = class_no
        self.major_code = major_code
        self.account_id = account_id
        self.account_username = account_username
        self.account_status = account_status

    def update_info(
        self,
        name,
        gender,
        age,
        phone,
        description,
        student_no=None,
        class_id=None,
        status="在读",
    ):
        """修改当前学生对象的全部信息。"""
        self.student_no = student_no
        self.name = name
        self.gender = gender
        self.age = age
        self.phone = phone
        self.description = description
        self.class_id = class_id
        self.status = status

    def to_dict(self):
        """把学生对象转换成字典，方便保存到 JSON 文件。"""
        return {
            "student_no": self.student_no,
            "name": self.name,
            "gender": self.gender,
            "age": self.age,
            "phone": self.phone,
            "description": self.description,
            "class_id": self.class_id,
            "status": self.status,
        }

    def show(self, index=None):
        """在控制台显示一名学生的详细信息。"""
        if index is None:
            print("【学生信息】")
        else:
            print(f"【序号 {index}】")

        print(f"  学号：{self.student_no or '未填写'}")
        print(f"  姓名：{self.name}")
        print(f"  性别：{self.gender}")
        print(f"  年龄：{self.age}")
        print(f"  联系方式：{self.phone}")
        print(f"  班级：{self.class_name or '未分配'}")
        print(f"  状态：{self.status}")
        print(f"  描述：{self.description}")
