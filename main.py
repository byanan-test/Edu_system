"""程序主入口：运行本文件即可启动学生信息管理系统。"""

from models.studentcms import StudentCMS


def main():
    app = StudentCMS()
    app.run()


if __name__ == "__main__":
    main()
