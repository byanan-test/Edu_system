"""生成或清理模拟学生、班级与选课成绩数据。

可重复执行：以 MOCK2026xxx 作为学号，已存在的学生会复用，
选课记录按 (student_id, course_id, semester) 唯一约束跳过重复项。

用法：
    .\\.venv\\Scripts\\python.exe seed_mock_data.py
    .\\.venv\\Scripts\\python.exe seed_mock_data.py --clean
"""

import argparse
import json
import os
import random
import sys
from datetime import datetime

from database import DatabaseManager
from db_config import DB_CONFIG, DB_NAME
from seed_courses import seed_courses


SURNAMES = list(
    "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜"
    "戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳"
)
GIVEN_NAMES = [
    "子涵",
    "雨轩",
    "浩然",
    "欣怡",
    "梓萱",
    "一鸣",
    "思远",
    "嘉怡",
    "宇航",
    "诗涵",
    "俊杰",
    "梦琪",
    "博文",
    "雅琪",
    "明轩",
    "佳宁",
    "晨曦",
    "可馨",
    "泽宇",
    "语桐",
    "天佑",
    "若曦",
    "致远",
    "清妍",
    "铭泽",
    "书瑶",
    "景行",
    "安然",
    "逸飞",
    "婉清",
    "子墨",
    "慕晴",
]
TEACHER_SURNAMES = list("王李张刘陈杨黄赵吴周徐孙马朱胡郭何高林罗郑梁谢宋唐许韩冯邓曹彭")
PHONE_PREFIXES = [
    "138",
    "139",
    "137",
    "136",
    "150",
    "151",
    "158",
    "159",
    "186",
    "187",
    "188",
    "189",
]
SEMESTERS = ["2025-2026-1", "2025-2026-2", "2026-2027-1"]


def _ensure_courses(database_manager):
    """课程表为空时先写入内置课程种子。"""
    connection = database_manager.connect_database()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS total FROM courses")
            total = int(cursor.fetchone()["total"])
    finally:
        connection.close()
    if total == 0:
        seed_courses(database_manager)


def _ensure_classes(cursor, majors, rng):
    """为没有班级的专业创建两个模拟班级，返回 {major_id: [class_id]} 和新增数。"""
    cursor.execute("SELECT id, major_id FROM classes WHERE major_id IS NOT NULL")
    classes_by_major = {}
    for row in cursor.fetchall():
        classes_by_major.setdefault(row["major_id"], []).append(row["id"])

    created = 0
    for major in majors:
        major_id = major["id"]
        if classes_by_major.get(major_id):
            continue

        class_ids = []
        for sequence in (1, 2):
            class_no = f"{major['major_code']}-2026-{sequence}"
            cursor.execute("SELECT id FROM classes WHERE class_no = %s", (class_no,))
            existing = cursor.fetchone()
            if existing:
                class_ids.append(existing["id"])
                continue

            cursor.execute(
                """
                INSERT INTO classes
                    (class_no, class_name, grade, major, major_id, head_teacher)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    class_no,
                    f"{major['major_name']}2026级{sequence}班",
                    "2026级",
                    major["major_name"],
                    major_id,
                    rng.choice(TEACHER_SURNAMES) + "老师",
                ),
            )
            class_ids.append(cursor.lastrowid)
            created += 1
        classes_by_major[major_id] = class_ids

    return classes_by_major, created


def _random_phone(rng):
    return rng.choice(PHONE_PREFIXES) + "".join(str(rng.randint(0, 9)) for _ in range(8))


def _build_enrollment(course_id, position, rng):
    """按位置分配学期，并生成符合业务规则的成绩与状态。"""
    semester = SEMESTERS[min(position // 2, len(SEMESTERS) - 1)]
    is_current = semester == SEMESTERS[-1]

    if rng.random() < 0.05:
        return course_id, semester, None, None, None, "已退课"
    if is_current:
        return course_id, semester, None, None, None, "已选课"

    usual_score = float(rng.randint(55, 100))
    exam_score = float(rng.randint(45, 100))
    final_score = round(usual_score * 0.3 + exam_score * 0.7, 2)
    status = "已完成" if final_score >= 60 else "不及格"
    return course_id, semester, usual_score, exam_score, final_score, status


def seed_mock_data(database_manager, count=100, seed=20261230):
    """生成模拟班级、学生与选课成绩，返回处理结果汇总。"""
    _ensure_courses(database_manager)
    rng = random.Random(seed)
    connection = database_manager.connect_database()

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT id, major_code, major_name FROM majors ORDER BY id")
            majors = cursor.fetchall()
            if not majors:
                raise RuntimeError("专业表为空，无法生成模拟班级。")

            classes_by_major, classes_created = _ensure_classes(cursor, majors, rng)
            all_classes = [
                (class_id, major_id) for major_id, class_ids in classes_by_major.items() for class_id in class_ids
            ]
            if not all_classes:
                raise RuntimeError("没有可用班级，无法分配学生。")

            students_created = 0
            mock_students = []
            for index in range(1, count + 1):
                student_no = f"MOCK2026{index:03d}"
                cursor.execute(
                    "SELECT id, major_id FROM students WHERE student_no = %s",
                    (student_no,),
                )
                existing = cursor.fetchone()
                if existing:
                    mock_students.append((existing["id"], existing["major_id"]))
                    continue

                class_id, major_id = all_classes[(index - 1) % len(all_classes)]
                cursor.execute(
                    """
                    INSERT INTO students
                        (student_no, name, gender, age, phone, description,
                         class_id, major_id, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        student_no,
                        rng.choice(SURNAMES) + rng.choice(GIVEN_NAMES),
                        rng.choice(["男", "女"]),
                        rng.randint(18, 23),
                        _random_phone(rng),
                        "模拟生成数据",
                        class_id,
                        major_id,
                        "在读",
                    ),
                )
                mock_students.append((cursor.lastrowid, major_id))
                students_created += 1

            cursor.execute("SELECT id, major_id FROM courses")
            courses = cursor.fetchall()
            public_courses = [row["id"] for row in courses if row["major_id"] is None]
            major_courses = {}
            for row in courses:
                if row["major_id"] is not None:
                    major_courses.setdefault(row["major_id"], []).append(row["id"])

            enrollments_created = 0
            enrollments_skipped = 0
            for student_id, major_id in mock_students:
                if major_id is None:
                    continue
                available = list(dict.fromkeys(public_courses + major_courses.get(major_id, [])))
                if not available:
                    continue

                selected = rng.sample(available, min(6, len(available)))
                for position, course_id in enumerate(selected):
                    (
                        course_id,
                        semester,
                        usual_score,
                        exam_score,
                        final_score,
                        status,
                    ) = _build_enrollment(course_id, position, rng)
                    cursor.execute(
                        """
                        INSERT IGNORE INTO enrollments
                            (student_id, course_id, semester, usual_score,
                             exam_score, final_score, status)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            student_id,
                            course_id,
                            semester,
                            usual_score,
                            exam_score,
                            final_score,
                            status,
                        ),
                    )
                    if cursor.rowcount > 0:
                        enrollments_created += 1
                    else:
                        enrollments_skipped += 1

            connection.commit()

            cursor.execute("SELECT COUNT(*) AS total FROM students")
            students_total = int(cursor.fetchone()["total"])
            cursor.execute("SELECT COUNT(*) AS total FROM enrollments")
            enrollments_total = int(cursor.fetchone()["total"])
            cursor.execute("SELECT COUNT(*) AS total FROM classes")
            classes_total = int(cursor.fetchone()["total"])

        return {
            "mock_students": len(mock_students),
            "students_created": students_created,
            "students_total": students_total,
            "classes_created": classes_created,
            "classes_total": classes_total,
            "enrollments_created": enrollments_created,
            "enrollments_skipped": enrollments_skipped,
            "enrollments_total": enrollments_total,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _placeholders(values):
    """生成参数化查询的占位符列表。"""
    return ", ".join(["%s"] * len(values))


def _is_seed_mock_class(row):
    """判断班级是否为种子脚本按固定命名规则创建的模拟班级。"""
    class_no = (row.get("class_no") or "").strip()
    class_name = (row.get("class_name") or "").strip()
    major_code = row.get("major_code") or ""
    major_name = row.get("major_name") or ""
    for sequence in (1, 2):
        if class_no == f"{major_code}-2026-{sequence}" and class_name == f"{major_name}2026级{sequence}班":
            return True
    return False


def _backup_mock_records(backup_dir, students, enrollments, classes):
    """把即将删除的模拟数据写入 JSON 备份，返回备份文件路径。"""
    os.makedirs(backup_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_file = os.path.join(backup_dir, f"mock_cleanup_{timestamp}.json")
    payload = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "students": students,
        "enrollments": enrollments,
        "classes": classes,
    }
    with open(backup_file, "w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2, default=str)
    return backup_file


def cleanup_mock_data(database_manager, backup_dir=None):
    """删除 MOCK2026xxx 模拟学生、其选课记录，以及种子脚本创建的空模拟班级。

    已绑定登录账号的模拟学生会跳过，避免账号悬空；只删除符合种子命名规则且
    清理后已没有学生的班级。传入 backup_dir 时，删除前先把待删除记录写成 JSON 备份。
    """
    connection = database_manager.connect_database()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT s.*, u.username AS account_username
                FROM students s
                LEFT JOIN users u ON u.student_id = s.id
                WHERE s.student_no LIKE %s
                ORDER BY s.id
                """,
                ("MOCK2026%",),
            )
            mock_rows = list(cursor.fetchall())

            deletable = [row for row in mock_rows if not row.get("account_username")]
            skipped_students = [row for row in mock_rows if row.get("account_username")]
            student_ids = [row["id"] for row in deletable]

            enrollments = []
            if student_ids:
                cursor.execute(
                    f"SELECT * FROM enrollments WHERE student_id IN ({_placeholders(student_ids)}) ORDER BY id",
                    student_ids,
                )
                enrollments = list(cursor.fetchall())

            classes = []
            if student_ids:
                # 找出清理模拟学生后不再有学生的种子命名班级（含从未分配过学生的空班级）
                cursor.execute(
                    """
                    SELECT c.id, c.class_no, c.class_name, c.grade, c.major_id,
                           m.major_code, m.major_name
                    FROM classes c
                    JOIN majors m ON m.id = c.major_id
                    WHERE NOT EXISTS (
                        SELECT 1
                        FROM students s
                        WHERE s.class_id = c.id
                          AND s.id NOT IN ({})
                    )
                    ORDER BY c.id
                    """.format(_placeholders(student_ids)),
                    student_ids,
                )
                classes = [row for row in cursor.fetchall() if _is_seed_mock_class(row)]

            backup_file = None
            if backup_dir:
                backup_file = _backup_mock_records(backup_dir, deletable, enrollments, classes)

            enrollments_deleted = 0
            students_deleted = 0
            if student_ids:
                cursor.execute(
                    f"DELETE FROM enrollments WHERE student_id IN ({_placeholders(student_ids)})",
                    student_ids,
                )
                enrollments_deleted = cursor.rowcount
                cursor.execute(
                    f"DELETE FROM students WHERE id IN ({_placeholders(student_ids)})",
                    student_ids,
                )
                students_deleted = cursor.rowcount

            classes_deleted = 0
            for row in classes:
                cursor.execute("SELECT COUNT(*) AS total FROM students WHERE class_id = %s", (row["id"],))
                if int(cursor.fetchone()["total"]) > 0:
                    continue
                cursor.execute("DELETE FROM classes WHERE id = %s", (row["id"],))
                classes_deleted += cursor.rowcount

            connection.commit()

        return {
            "students_deleted": students_deleted,
            "enrollments_deleted": enrollments_deleted,
            "classes_deleted": classes_deleted,
            "students_skipped": len(skipped_students),
            "skipped_student_nos": [row["student_no"] for row in skipped_students],
            "backup_file": backup_file,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成或清理模拟学生数据")
    parser.add_argument("--clean", action="store_true", help="删除模拟学生、其选课记录与种子创建的空模拟班级")
    parser.add_argument(
        "--backup-dir",
        default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "backups"),
        help="清理前把待删除记录备份到该目录（JSON），默认 backups/",
    )
    options = parser.parse_args(argv)

    password = DB_CONFIG.get("password")
    if not password:
        import getpass

        password = getpass.getpass(f"请输入 MySQL 用户 {DB_CONFIG['user']} 的密码：")

    config = dict(DB_CONFIG)
    config["password"] = password

    database_manager = DatabaseManager(config, DB_NAME)
    database_manager.init_database()

    if options.clean:
        result = cleanup_mock_data(database_manager, backup_dir=options.backup_dir or None)
        print(
            "模拟数据清理完成：\n"
            f"  删除模拟学生：{result['students_deleted']} 名\n"
            f"  删除选课记录：{result['enrollments_deleted']} 条\n"
            f"  删除空模拟班级：{result['classes_deleted']} 个\n"
            f"  跳过已绑定账号的学生：{result['students_skipped']} 名"
        )
        if result["skipped_student_nos"]:
            print(f"  跳过的学号：{', '.join(result['skipped_student_nos'])}")
        if result["backup_file"]:
            print(f"  清理前备份：{result['backup_file']}")
        return

    result = seed_mock_data(database_manager)
    print(
        "模拟数据生成完成：\n"
        f"  模拟学生：{result['mock_students']} 名（本次新增 {result['students_created']} 名）\n"
        f"  新增班级：{result['classes_created']} 个\n"
        f"  新增选课：{result['enrollments_created']} 条"
        f"（跳过重复 {result['enrollments_skipped']} 条）\n"
        f"  当前总量：学生 {result['students_total']} 名，"
        f"班级 {result['classes_total']} 个，"
        f"选课 {result['enrollments_total']} 条"
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"操作失败：{exc}", file=sys.stderr)
        sys.exit(1)
