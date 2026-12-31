"""教学公告与教师班级授权接口。"""

from dao.announcement_dao import AnnouncementDAO
from dao.class_dao import ClassDAO
from dao.teacher_dao import TeacherDAO
from web.web_helpers import announcement_to_dict, build_announcement, parse_int


class AnnouncementsMixin:
    """公告读写给所有登录用户，写操作仅管理员；教师班级授权仅管理员。"""

    def handle_teacher_classes(self, db, method, teacher_id, data=None, current_user=None):
        """查询或全量覆盖教师授权班级。"""
        dao = TeacherDAO(db)
        if dao.get_by_id(teacher_id) is None:
            self.send_json(404, {"error": "教师不存在或已被删除。"})
            return

        if method == "GET":
            class_ids = dao.get_class_ids(teacher_id)
            self.send_json(200, {"class_ids": class_ids})
            return

        if method == "PUT":
            payload = data if data is not None else self.read_json()
            raw_ids = payload.get("class_ids", [])
            if not isinstance(raw_ids, list):
                raise ValueError("class_ids 必须是班级 ID 数组。")
            class_ids = []
            for value in raw_ids:
                class_id = parse_int(value, "班级编号")
                if ClassDAO(db).get_by_id(class_id) is None:
                    raise ValueError(f"班级不存在：{class_id}")
                class_ids.append(class_id)
            saved = dao.set_class_ids(teacher_id, class_ids)
            self.audit(
                db,
                current_user,
                "assign_classes",
                "teachers",
                teacher_id,
                f"更新教师班级授权：{len(saved)} 个班级",
            )
            self.send_json(200, {"success": True, "class_ids": saved})
            return

        self.send_json(405, {"error": "不支持的请求方法。"})

    def handle_announcements(self, db, method, parts, query, current_user):
        """教学公告：所有登录用户可读，管理员可发布、修改和删除。"""
        dao = AnnouncementDAO(db)
        role = current_user.get("role")
        resource_id = parse_int(parts[2], "公告编号") if len(parts) >= 3 else None

        if method == "GET":
            filters = {}
            for key in ("target_role", "pinned"):
                value = query.get(key, [""])[0].strip()
                if value:
                    filters[key] = value

            extra_conditions = None
            if role != "admin":
                visible = ("all", "student") if role == "student" else ("all", "teacher")
                placeholders = ", ".join(["%s"] * len(visible))
                extra_conditions = [(f"a.target_role IN ({placeholders})", list(visible))]

            result = dao.query(
                keyword=query.get("keyword", [""])[0].strip(),
                filters=filters,
                sort=query.get("sort", [""])[0].strip() or None,
                order=query.get("order", [""])[0].strip() or None,
                page=query.get("page", ["1"])[0],
                page_size=query.get("page_size", ["10"])[0],
                extra_conditions=extra_conditions,
            )
            self.send_json(
                200,
                {
                    "items": [announcement_to_dict(item) for item in result["items"]],
                    "total": result["total"],
                    "page": result["page"],
                    "page_size": result["page_size"],
                },
            )
            return

        if role != "admin":
            self.send_json(403, {"error": "只有管理员可以发布或管理教学公告。"})
            return

        if method == "POST" and resource_id is None:
            data = self.read_json()
            announcement = build_announcement(data, current_user)
            dao.add(announcement)
            self.audit(
                db,
                current_user,
                "create",
                "announcements",
                announcement.id,
                f"发布公告：{announcement.title}",
            )
            self.send_json(
                201,
                {
                    "success": True,
                    "id": announcement.id,
                    "announcement": announcement_to_dict(announcement),
                },
            )
            return

        if method == "PUT" and resource_id is not None:
            existing = dao.get_by_id(resource_id)
            if existing is None:
                self.send_json(404, {"error": "公告不存在或已被删除。"})
                return
            data = self.read_json()
            announcement = build_announcement(data, current_user, existing=existing)
            row_count = dao.update(announcement)
            if row_count == 0:
                self.send_json(404, {"error": "公告不存在或已被删除。"})
                return
            self.audit(
                db,
                current_user,
                "update",
                "announcements",
                resource_id,
                f"修改公告：{announcement.title}",
            )
            self.send_json(200, {"success": True, "rows": row_count})
            return

        if method == "DELETE" and resource_id is not None:
            existing = dao.get_by_id(resource_id)
            if existing is None:
                self.send_json(404, {"error": "公告不存在或已被删除。"})
                return
            dao.delete_by_id(resource_id)
            self.audit(
                db,
                current_user,
                "delete",
                "announcements",
                resource_id,
                f"删除公告：{existing.title}",
            )
            self.send_json(200, {"success": True, "rows": 1})
            return

        self.send_json(405, {"error": "不支持的请求方法。"})
