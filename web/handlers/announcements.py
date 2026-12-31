"""教学公告与教师班级授权接口。"""

from dao.announcement_dao import AnnouncementDAO
from dao.class_dao import ClassDAO
from dao.student_dao import StudentDAO
from dao.teacher_dao import TeacherDAO
from web.web_helpers import (
    announcement_to_dict,
    build_announcement,
    parse_int,
    parse_optional_id,
)


class AnnouncementsMixin:
    """公告读写：管理员可发布全体/角色/班级公告，教师可向授权班级发布，其他用户按可见范围读取。"""

    def api_teacher_classes(self, ctx, teacher_id):
        """查询或全量覆盖教师授权班级；访问角色由路由表限制为管理员。"""
        teacher_id = parse_int(teacher_id, "教师编号")
        dao = TeacherDAO(ctx.db)
        if dao.get_by_id(teacher_id) is None:
            self.send_json(404, {"error": "教师不存在或已被删除。"})
            return

        if ctx.method == "GET":
            class_ids = dao.get_class_ids(teacher_id)
            self.send_json(200, {"class_ids": class_ids})
            return

        if ctx.method == "PUT":
            payload = self.read_json()
            raw_ids = payload.get("class_ids", [])
            if not isinstance(raw_ids, list):
                raise ValueError("class_ids 必须是班级 ID 数组。")
            class_ids = []
            for value in raw_ids:
                class_id = parse_int(value, "班级编号")
                if ClassDAO(ctx.db).get_by_id(class_id) is None:
                    raise ValueError(f"班级不存在：{class_id}")
                class_ids.append(class_id)
            saved = dao.set_class_ids(teacher_id, class_ids)
            self.audit(
                ctx.db,
                ctx.user,
                "assign_classes",
                "teachers",
                teacher_id,
                f"更新教师班级授权：{len(saved)} 个班级",
            )
            self.send_json(200, {"success": True, "class_ids": saved})
            return

        self.send_json(405, {"error": "不支持的请求方法。"})

    def _announcement_visibility_conditions(self, ctx):
        """按角色返回公告可见范围条件；管理员返回 None 表示不限制。"""
        role = ctx.role
        if role == "admin":
            return None

        if role == "student":
            student_id = (ctx.user or {}).get("student_id")
            student = StudentDAO(ctx.db).get_by_id(student_id) if student_id else None
            class_id = student.class_id if student else None
            if class_id is None:
                return [("a.target_role IN ('all', 'student') AND a.target_class_id IS NULL", [])]
            return [
                (
                    "a.target_role IN ('all', 'student') AND (a.target_class_id IS NULL OR a.target_class_id = %s)",
                    [class_id],
                )
            ]

        teacher_class_ids = ctx.teacher_class_ids or []
        publisher_id = (ctx.user or {}).get("id")
        if publisher_id is None:
            publisher_id = -1
        if teacher_class_ids:
            placeholders = ", ".join(["%s"] * len(teacher_class_ids))
            # 面向全体/教师的公告：不限定班级，或定向到自己已授权的班级；
            # 面向学生的定向班级公告：只定向到已授权班级的也对教师可见；
            # 教师自己发布的公告始终可见（即使班级授权后续被收回）。
            condition = (
                "(a.target_role IN ('all', 'teacher') "
                f"AND (a.target_class_id IS NULL OR a.target_class_id IN ({placeholders}))) "
                f"OR (a.target_role = 'student' AND a.target_class_id IN ({placeholders})) "
                "OR a.publisher_id = %s"
            )
            params = list(teacher_class_ids) + list(teacher_class_ids) + [publisher_id]
        else:
            condition = "(a.target_role IN ('all', 'teacher') AND a.target_class_id IS NULL) OR a.publisher_id = %s"
            params = [publisher_id]
        return [(f"({condition})", params)]

    def _apply_announcement_scope(self, ctx, data, existing=None):
        """校验公告定向班级与发布权限；失败时已输出响应并返回 False。"""
        target_class_id = parse_optional_id(data.get("target_class_id"))
        if ctx.role == "teacher":
            if existing is not None and existing.publisher_id != (ctx.user or {}).get("id"):
                self.send_json(403, {"error": "只能修改自己发布的公告。"})
                return False
            if target_class_id is None:
                raise ValueError("教师发布公告必须选择授权班级。")
            if target_class_id not in (ctx.teacher_class_ids or []):
                self.send_json(403, {"error": "只能向已授权班级发布公告。"})
                return False
            data["target_class_id"] = target_class_id
            data["target_role"] = "student"
            return True

        data["target_class_id"] = target_class_id
        if target_class_id is not None and ClassDAO(ctx.db).get_by_id(target_class_id) is None:
            raise ValueError("所选班级不存在，请重新选择。")
        return True

    def api_announcements(self, ctx):
        """教学公告：所有登录用户按可见范围读取，管理员/教师按权限发布、修改和删除。"""
        dao = AnnouncementDAO(ctx.db)
        role = ctx.role
        query = ctx.query
        resource_id = parse_int(ctx.parts[2], "公告编号") if len(ctx.parts) >= 3 else None

        if ctx.method == "GET":
            filters = {}
            for key in ("target_role", "target_class_id", "pinned"):
                value = query.get(key, [""])[0].strip()
                if value:
                    filters[key] = value

            extra_conditions = self._announcement_visibility_conditions(ctx)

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

        if role not in ("admin", "teacher"):
            self.send_json(403, {"error": "只有管理员或教师可以发布或管理教学公告。"})
            return

        if ctx.method == "POST" and resource_id is None:
            data = self.read_json()
            if not self._apply_announcement_scope(ctx, data):
                return
            announcement = build_announcement(data, ctx.user)
            dao.add(announcement)
            self.audit(
                ctx.db,
                ctx.user,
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

        if ctx.method == "PUT" and resource_id is not None:
            existing = dao.get_by_id(resource_id)
            if existing is None:
                self.send_json(404, {"error": "公告不存在或已被删除。"})
                return
            data = self.read_json()
            if not self._apply_announcement_scope(ctx, data, existing=existing):
                return
            announcement = build_announcement(data, ctx.user, existing=existing)
            row_count = dao.update(announcement)
            if row_count == 0:
                self.send_json(404, {"error": "公告不存在或已被删除。"})
                return
            self.audit(
                ctx.db,
                ctx.user,
                "update",
                "announcements",
                resource_id,
                f"修改公告：{announcement.title}",
            )
            self.send_json(200, {"success": True, "rows": row_count})
            return

        if ctx.method == "DELETE" and resource_id is not None:
            existing = dao.get_by_id(resource_id)
            if existing is None:
                self.send_json(404, {"error": "公告不存在或已被删除。"})
                return
            if ctx.role == "teacher" and existing.publisher_id != (ctx.user or {}).get("id"):
                self.send_json(403, {"error": "只能删除自己发布的公告。"})
                return
            dao.delete_by_id(resource_id)
            self.audit(
                ctx.db,
                ctx.user,
                "delete",
                "announcements",
                resource_id,
                f"删除公告：{existing.title}",
            )
            self.send_json(200, {"success": True, "rows": 1})
            return

        self.send_json(405, {"error": "不支持的请求方法。"})
