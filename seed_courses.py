"""课程初始数据种子脚本。

可重复执行：按课程编号 course_no 执行 UPSERT，不会产生重复课程。
密码通过环境变量 MYSQL_PASSWORD 或终端掩码输入获取，不写入代码。

用法：
    .\\.venv\\Scripts\\python.exe seed_courses.py
"""

import os
import sys

from database import DatabaseManager
from db_config import DB_CONFIG, DB_NAME


GROUP_LABELS = {
    "public": "公共基础课",
    "core": "专业共享课",
    "hum": "人文科学选修课",
    "soc": "社会科学选修课",
    "CS": "计算机科学与技术专业课",
    "SE": "软件工程专业课",
    "DS": "数据科学与大数据技术专业课",
    "AI": "人工智能专业课",
    "COMM": "通信工程专业课",
    "EE": "电子信息工程专业课",
}

GROUP_SCOPES = {
    "public": "面向全校各专业开设",
    "core": "面向计算机类、电子信息类专业开设",
    "hum": "覆盖文学、历史、哲学、艺术等人文科学方向",
    "soc": "覆盖经济、管理、法学、社会学、心理学、传播学等社会科学方向",
    "CS": "适用于计算机科学与技术专业",
    "SE": "适用于软件工程专业",
    "DS": "适用于数据科学与大数据技术专业",
    "AI": "适用于人工智能专业",
    "COMM": "适用于通信工程专业",
    "EE": "适用于电子信息工程专业",
}

# 字段顺序：课程编号、课程名称、学分、学时、课程组、可选课程类型。
COURSE_ROWS = [
    ("PUB-001", "思想道德与法治", 3, 48, "public"),
    ("PUB-002", "马克思主义基本原理", 3, 48, "public"),
    ("PUB-003", "毛泽东思想和中国特色社会主义理论体系概论", 4, 64, "public"),
    ("PUB-004", "中国近现代史纲要", 3, 48, "public"),
    ("PUB-005", "形势与政策", 2, 32, "public"),
    ("PUB-006", "大学英语（一）", 4, 64, "public"),
    ("PUB-007", "大学英语（二）", 4, 64, "public"),
    ("PUB-008", "大学英语（三）", 4, 64, "public"),
    ("PUB-009", "大学英语（四）", 4, 64, "public"),
    ("PUB-010", "体育（一）", 1, 32, "public"),
    ("PUB-011", "体育（二）", 1, 32, "public"),
    ("PUB-012", "体育（三）", 1, 32, "public"),
    ("PUB-013", "体育（四）", 1, 32, "public"),
    ("PUB-014", "军事理论", 2, 36, "public"),
    ("PUB-015", "大学生心理健康教育", 2, 32, "public"),
    ("PUB-016", "大学生职业发展与就业指导", 2, 32, "public"),
    ("PUB-017", "大学语文", 2, 32, "public"),
    ("PUB-018", "高等数学（上）", 5, 80, "public"),
    ("PUB-019", "高等数学（下）", 5, 80, "public"),
    ("PUB-020", "线性代数", 3, 48, "public"),
    ("PUB-021", "概率论与数理统计", 3, 48, "public"),
    ("PUB-022", "大学物理（上）", 4, 64, "public"),
    ("PUB-023", "大学物理（下）", 4, 64, "public"),
    ("PUB-024", "大学物理实验", 1.5, 48, "public", "实践课"),
    ("PUB-025", "计算机应用基础", 2, 32, "public"),
    ("PUB-026", "信息检索与文献写作", 1.5, 24, "public"),

    ("CORE-001", "C语言程序设计", 4, 64, "core"),
    ("CORE-002", "Python程序设计", 3, 48, "core"),
    ("CORE-003", "面向对象程序设计（Java）", 3, 48, "core"),
    ("CORE-004", "数据结构", 4, 64, "core"),
    ("CORE-005", "数据库原理与应用", 3, 48, "core"),
    ("CORE-006", "计算机网络", 3, 48, "core"),
    ("CORE-007", "操作系统", 3, 48, "core"),
    ("CORE-008", "Linux系统基础", 2, 32, "core"),
    ("CORE-009", "Web前端开发基础", 3, 48, "core"),
    ("CORE-010", "软件工程导论", 3, 48, "core"),
    ("CORE-011", "离散数学", 3, 48, "core"),
    ("CORE-012", "专业综合实训", 4, 128, "core", "实践课"),
    ("CORE-013", "毕业实习", 6, 192, "core", "实践课"),
    ("CORE-014", "毕业设计（论文）", 8, 128, "core", "实践课"),

    ("CS-001", "计算机组成原理", 4, 64, "CS"),
    ("CS-002", "算法设计与分析", 3, 48, "CS"),
    ("CS-003", "编译原理", 3, 48, "CS"),
    ("CS-004", "计算机体系结构", 3, 48, "CS"),
    ("CS-005", "计算机图形学", 2, 32, "CS", "选修"),
    ("CS-006", "操作系统实验", 1.5, 48, "CS", "实践课"),

    ("SE-001", "软件需求工程", 2, 32, "SE"),
    ("SE-002", "软件架构与设计模式", 3, 48, "SE"),
    ("SE-003", "软件测试技术", 3, 48, "SE"),
    ("SE-004", "自动化测试实践", 2, 48, "SE", "实践课"),
    ("SE-005", "DevOps与持续集成", 2, 32, "SE"),
    ("SE-006", "Web应用开发综合实践", 3, 96, "SE", "实践课"),

    ("DS-001", "数据挖掘导论", 3, 48, "DS"),
    ("DS-002", "大数据技术原理", 3, 48, "DS"),
    ("DS-003", "分布式计算框架Spark", 3, 48, "DS"),
    ("DS-004", "数据可视化技术", 2, 32, "DS"),
    ("DS-005", "Python数据分析实践", 2, 48, "DS", "实践课"),
    ("DS-006", "大数据综合实训", 3, 96, "DS", "实践课"),

    ("AI-001", "人工智能导论", 2, 32, "AI"),
    ("AI-002", "机器学习基础", 3, 48, "AI"),
    ("AI-003", "深度学习入门", 3, 48, "AI"),
    ("AI-004", "自然语言处理基础", 2, 32, "AI"),
    ("AI-005", "计算机视觉基础", 2, 32, "AI"),
    ("AI-006", "AI模型部署实践", 2, 48, "AI", "实践课"),

    ("COMM-001", "电路分析基础", 4, 64, "COMM"),
    ("COMM-002", "模拟电子技术", 3, 48, "COMM"),
    ("COMM-003", "数字电子技术", 3, 48, "COMM"),
    ("COMM-004", "信号与系统", 4, 64, "COMM"),
    ("COMM-005", "通信原理", 4, 64, "COMM"),
    ("COMM-006", "电磁场与电磁波", 3, 48, "COMM"),
    ("COMM-007", "移动通信技术", 3, 48, "COMM"),
    ("COMM-008", "通信网络优化实务", 2, 32, "COMM"),
    ("COMM-009", "通信工程综合实验", 3, 96, "COMM", "实践课"),

    ("EE-001", "单片机与嵌入式系统", 3, 48, "EE"),
    ("EE-002", "传感器与检测技术", 3, 48, "EE"),
    ("EE-003", "EDA技术与应用", 2, 32, "EE"),
    ("EE-004", "数字信号处理基础", 2, 32, "EE"),
    ("EE-005", "电子系统设计实践", 3, 96, "EE", "实践课"),

    ("HUM-001", "中国古典诗词鉴赏", 2, 32, "hum"),
    ("HUM-002", "中国现代文学经典导读", 2, 32, "hum"),
    ("HUM-003", "外国文学名著鉴赏", 2, 32, "hum"),
    ("HUM-004", "应用写作与表达", 2, 32, "hum"),
    ("HUM-005", "演讲与口才", 2, 32, "hum"),
    ("HUM-006", "书法艺术鉴赏", 1.5, 24, "hum"),
    ("HUM-007", "中国历史通览", 2, 32, "hum"),
    ("HUM-008", "世界文明史", 2, 32, "hum"),
    ("HUM-009", "文化遗产与考古入门", 1.5, 24, "hum"),
    ("HUM-010", "哲学与人生", 2, 32, "hum"),
    ("HUM-011", "逻辑与批判性思维", 2, 32, "hum"),
    ("HUM-012", "伦理与职业修养", 1.5, 24, "hum"),
    ("HUM-013", "音乐鉴赏", 1.5, 24, "hum"),
    ("HUM-014", "美术鉴赏", 1.5, 24, "hum"),
    ("HUM-015", "影视艺术鉴赏", 2, 32, "hum"),
    ("HUM-016", "摄影基础与作品赏析", 1.5, 24, "hum"),
    ("HUM-017", "戏剧戏曲鉴赏", 1.5, 24, "hum"),
    ("HUM-018", "中国传统文化概论", 2, 32, "hum"),
    ("HUM-019", "跨文化交际", 2, 32, "hum"),
    ("HUM-020", "经典阅读与人文阐释", 2, 32, "hum"),

    ("SOC-001", "经济学原理", 2, 32, "soc"),
    ("SOC-002", "生活中的金融学", 2, 32, "soc"),
    ("SOC-003", "创新创业基础", 2, 32, "soc"),
    ("SOC-004", "管理学原理", 2, 32, "soc"),
    ("SOC-005", "市场营销基础", 2, 32, "soc"),
    ("SOC-006", "人力资源管理入门", 2, 32, "soc"),
    ("SOC-007", "法学概论", 2, 32, "soc"),
    ("SOC-008", "民法与日常生活", 2, 32, "soc"),
    ("SOC-009", "劳动法与劳动合同实务", 2, 32, "soc"),
    ("SOC-010", "知识产权基础", 1.5, 24, "soc"),
    ("SOC-011", "社会学导论", 2, 32, "soc"),
    ("SOC-012", "社会调查与研究方法", 2, 32, "soc"),
    ("SOC-013", "心理学与生活", 2, 32, "soc"),
    ("SOC-014", "教育心理学", 2, 32, "soc"),
    ("SOC-015", "人际关系与沟通", 1.5, 24, "soc"),
    ("SOC-016", "公共关系学", 2, 32, "soc"),
    ("SOC-017", "传播学概论", 2, 32, "soc"),
    ("SOC-018", "行政管理学", 2, 32, "soc"),
    ("SOC-019", "社会统计与数据分析入门", 2, 32, "soc"),
    ("SOC-020", "社会工作概论", 2, 32, "soc"),
]


def build_seed_params():
    """把紧凑课程配置转换为数据库写入参数。"""
    params = []
    for row in COURSE_ROWS:
        course_no, course_name, credit, class_hours, group = row[:5]
        explicit_type = row[5] if len(row) > 5 else None

        if explicit_type:
            course_type = explicit_type
        elif group == "public":
            course_type = "公共课"
        elif group in ("hum", "soc"):
            course_type = "选修"
        else:
            course_type = "必修"

        description = f"{GROUP_LABELS[group]}；{GROUP_SCOPES[group]}。"
        params.append((
            course_no,
            course_name,
            credit,
            class_hours,
            course_type,
            description,
        ))
    return params


def seed_courses(database_manager):
    """按课程编号幂等写入初始课程，返回处理数量。"""
    sql = """
        INSERT INTO courses
            (course_no, course_name, credit, class_hours,
             course_type, major_id, description)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
            course_name = VALUES(course_name),
            credit = VALUES(credit),
            class_hours = VALUES(class_hours),
            course_type = VALUES(course_type),
            major_id = VALUES(major_id),
            description = VALUES(description)
    """
    params = build_seed_params()
    connection = database_manager.connect_database()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT id, major_code FROM majors")
            major_ids = {
                row["major_code"]: row["id"]
                for row in cursor.fetchall()
            }

            rows_with_major = []
            for row in params:
                course_no = row[0]
                major_code = course_no.split("-", 1)[0]
                major_id = major_ids.get(major_code)
                rows_with_major.append(row[:5] + (major_id, row[5]))

            cursor.executemany(sql, rows_with_major)
            cursor.execute("SELECT COUNT(*) AS total FROM courses")
            total = cursor.fetchone()["total"]
        connection.commit()
        return {"processed": len(params), "total": total}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def main():
    password = os.getenv("MYSQL_PASSWORD")
    if not password:
        import getpass
        password = getpass.getpass("请输入 MySQL 密码：")

    config = dict(DB_CONFIG)
    config["password"] = password

    database_manager = DatabaseManager(config, DB_NAME)
    database_manager.init_database()
    result = seed_courses(database_manager)
    print(
        f"课程种子数据处理完成：本次处理 {result['processed']} 门，"
        f"课程表共 {result['total']} 门。"
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"课程种子数据导入失败：{exc}", file=sys.stderr)
        sys.exit(1)
