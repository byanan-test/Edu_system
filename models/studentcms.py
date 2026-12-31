"""学生管理类模块：负责学生信息的增删改查、文件加载和保存。"""

import json
import os

from models.students import Student


class StudentCMS:
    """学生信息管理系统的核心控制类。"""

    APP_NAME = "学生信息管理系统"
    VERSION = "1.0.0"

    def __init__(self):
        # 使用列表保存当前系统中的所有学生对象
        self.student_list = []

        # 数据文件仍放在项目根目录（models/ 的上一级），与旧版保持一致
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.data_file = os.path.join(project_root, "students_data.json")

        # 系统启动时自动读取本地文件
        self.load_data()

    def show_version(self):
        """显示系统名称和版本信息。"""
        print("=" * 50)
        print(f"{self.APP_NAME} v{self.VERSION}")
        print("=" * 50)

    def show_menu(self):
        """显示功能菜单。"""
        print()
        print("-" * 50)
        print("1. 添加学生")
        print("2. 修改学生")
        print("3. 删除学生")
        print("4. 查询学生")
        print("5. 显示全部学生")
        print("6. 保存数据")
        print("0. 退出系统")
        print("-" * 50)

    def load_data(self):
        """从 JSON 文件中加载学生数据；第一次运行没有文件时直接跳过。"""
        if not os.path.exists(self.data_file):
            return

        with open(self.data_file, "r", encoding="utf-8") as file:
            data_list = json.load(file)

        for item in data_list:
            student = Student(
                item.get("name", ""),
                item.get("gender", ""),
                item.get("age", 0),
                item.get("phone", ""),
                item.get("description", ""),
            )
            self.student_list.append(student)

        print(f"数据加载完成，当前共有 {len(self.student_list)} 名学生。")

    def save_data(self):
        """把内存中的学生对象列表保存到 JSON 文件。"""
        data_list = []
        for student in self.student_list:
            data_list.append(student.to_dict())

        with open(self.data_file, "w", encoding="utf-8") as file:
            json.dump(data_list, file, ensure_ascii=False, indent=2)

    def input_required(self, prompt):
        """输入不能为空的内容。"""
        while True:
            value = input(prompt).strip()
            if value:
                return value
            print("该项不能为空，请重新输入。")

    def input_age(self, prompt, default_age=None):
        """输入年龄；修改信息时直接回车可以保留原年龄。"""
        while True:
            value = input(prompt).strip()

            if default_age is not None and value == "":
                return default_age

            if value.isdigit() and 1 <= int(value) <= 120:
                return int(value)

            print("年龄必须是 1 到 120 之间的整数，请重新输入。")

    def input_with_default(self, prompt, old_value):
        """修改普通信息时，直接回车表示保留原值。"""
        value = input(f"{prompt}（当前：{old_value}，回车保留）：").strip()
        if value == "":
            return old_value
        return value

    def add_student(self):
        """添加一名学生。"""
        print("\n【添加学生】")

        name = self.input_required("请输入姓名：")
        gender = self.input_required("请输入性别：")
        age = self.input_age("请输入年龄：")
        phone = self.input_required("请输入联系方式：")
        description = input("请输入描述信息（可直接回车）：").strip()

        if description == "":
            description = "无"

        student = Student(name, gender, age, phone, description)
        self.student_list.append(student)
        self.save_data()

        print(f"添加成功，当前共有 {len(self.student_list)} 名学生。")

    def show_all_students(self):
        """显示全部学生。"""
        print("\n【全部学生】")

        if not self.student_list:
            print("当前暂无学生信息。")
            return

        print(f"当前共有 {len(self.student_list)} 名学生：")
        for index, student in enumerate(self.student_list, start=1):
            student.show(index)

    def choose_student_index(self):
        """显示学生列表，并让用户输入要操作的学生序号。"""
        if not self.student_list:
            print("当前暂无学生信息，无法选择。")
            return None

        self.show_all_students()
        value = input("请输入学生序号：").strip()

        if not value.isdigit():
            print("序号必须是数字。")
            return None

        index = int(value) - 1
        if index < 0 or index >= len(self.student_list):
            print("输入的序号超出范围。")
            return None

        return index

    def modify_student(self):
        """根据序号修改学生信息。"""
        print("\n【修改学生】")

        index = self.choose_student_index()
        if index is None:
            return

        student = self.student_list[index]
        print("请输入新的信息，直接按回车表示保留原值。")

        name = self.input_with_default("姓名", student.name)
        gender = self.input_with_default("性别", student.gender)
        age = self.input_age(
            f"年龄（当前：{student.age}，回车保留）：",
            default_age=student.age,
        )
        phone = self.input_with_default("联系方式", student.phone)
        description = self.input_with_default("描述信息", student.description)

        student.update_info(name, gender, age, phone, description)
        self.save_data()

        print("修改成功，最新信息如下：")
        student.show(index + 1)

    def delete_student(self):
        """根据序号删除学生，删除前需要确认。"""
        print("\n【删除学生】")

        index = self.choose_student_index()
        if index is None:
            return

        student = self.student_list[index]
        confirm = input(f"确认删除学生「{student.name}」吗？(y/n)：").strip().lower()

        if confirm != "y":
            print("已取消删除。")
            return

        self.student_list.pop(index)
        self.save_data()
        print("删除成功。")

    def query_student(self):
        """按姓名或联系方式查询学生。"""
        print("\n【查询学生】")

        keyword = input("请输入姓名或联系方式关键词：").strip()
        if not keyword:
            print("查询关键词不能为空。")
            return

        result_list = []
        for student in self.student_list:
            if keyword in student.name or keyword in student.phone:
                result_list.append(student)

        if not result_list:
            print("没有找到符合条件的学生。")
            return

        print(f"共找到 {len(result_list)} 名学生：")
        for index, student in enumerate(result_list, start=1):
            student.show(index)

    def save_menu(self):
        """手动保存数据。"""
        self.save_data()
        print("数据保存成功。")

    def run(self):
        """启动系统并循环接收用户操作，直到确认退出。"""
        self.show_version()

        while True:
            self.show_menu()
            choice = input("请输入功能序号：").strip()

            if choice == "1":
                self.add_student()
            elif choice == "2":
                self.modify_student()
            elif choice == "3":
                self.delete_student()
            elif choice == "4":
                self.query_student()
            elif choice == "5":
                self.show_all_students()
            elif choice == "6":
                self.save_menu()
            elif choice == "0":
                confirm = input("确认退出系统吗？(y/n)：").strip().lower()
                if confirm == "y":
                    self.save_data()
                    print("数据已保存，感谢使用，再见！")
                    break
                print("已取消退出。")
            else:
                print("无效的功能序号，请重新输入。")
