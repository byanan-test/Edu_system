"""用户管理接口：仅管理员可调用的账号增删改查与重置密码。"""

from dao.user_dao import UserDAO
from password_utils import hash_password
from web.sessions import drop_user_sessions, refresh_user_sessions
from web.validators import build_user as build_user_entity
from web.web_helpers import clean_text, parse_int, user_to_dict, validate_password


class UsersMixin:
    """账号管理接口；由 WebRequestHandler 组合使用，访问角色由路由表限制为管理员。"""

    def build_user(self, data, existing=None, db=None):
        """根据请求数据构建用户实体；编辑时密码留空表示不修改。"""
        return build_user_entity(data, existing=existing, db=db)

    def api_users(self, ctx):
        """用户管理接口：列表、新建、修改、删除与重置密码。"""
        db = ctx.db
        current_user = ctx.user
        current_token = ctx.token
        parts = ctx.parts
        query = ctx.query
        method = ctx.method
        dao = UserDAO(db)
        resource_id = parse_int(parts[2], "用户编号") if len(parts) >= 3 else None

        if method == "GET":
            role_filter = query.get("role", [""])[0].strip()
            status_filter = query.get("status", [""])[0].strip()
            filters = {}
            if role_filter:
                filters["role"] = role_filter
            if status_filter:
                filters["status"] = status_filter
            result = dao.query(
                keyword=query.get("keyword", [""])[0].strip(),
                filters=filters or None,
                sort=query.get("sort", [""])[0].strip() or None,
                order=query.get("order", [""])[0].strip() or None,
                page=query.get("page", ["1"])[0],
                page_size=query.get("page_size", ["10"])[0],
            )
            self.send_json(
                200,
                {
                    "items": [user_to_dict(item) for item in result["items"]],
                    "total": result["total"],
                    "page": result["page"],
                    "page_size": result["page_size"],
                },
            )
            return

        if method == "POST" and resource_id is None:
            data = self.read_json()
            user = self.build_user(data, db=db)
            if dao.get_by_username(user.username) is not None:
                raise ValueError("登录账号已存在。")
            dao.add(user)
            created = dao.get_by_id(user.uid)
            self.audit(
                db,
                current_user,
                "create",
                "users",
                user.uid,
                f"创建账号 {user.username}（{user.role_label}）",
            )
            self.send_json(
                201,
                {
                    "success": True,
                    "id": user.uid,
                    "user": user_to_dict(created or user),
                },
            )
            return

        if method == "POST" and resource_id is not None and len(parts) >= 4 and parts[3] == "reset-password":
            existing = dao.get_by_id(resource_id)
            if existing is None:
                self.send_json(404, {"error": "用户不存在或已被删除。"})
                return
            data = self.read_json()
            new_password = validate_password(clean_text(data.get("password")))
            dao.update_password(resource_id, hash_password(new_password))
            drop_user_sessions(resource_id, keep_token=current_token)
            self.audit(
                db,
                current_user,
                "reset_password",
                "users",
                resource_id,
                f"重置账号 {existing.username} 的密码",
            )
            self.send_json(200, {"success": True, "rows": 1})
            return

        if method == "PUT" and resource_id is not None:
            existing = dao.get_by_id(resource_id)
            if existing is None:
                self.send_json(404, {"error": "用户不存在或已被删除。"})
                return
            data = self.read_json()
            password_changed = bool(clean_text(data.get("password")))
            new_role = clean_text(data.get("role")) or existing.role
            new_status = clean_text(data.get("status")) or existing.status
            if existing.uid == current_user["id"] and new_status == "disabled":
                raise ValueError("不能停用当前正在登录的账号。")
            if (
                existing.role == "admin"
                and (new_role != "admin" or new_status != "active")
                and dao.count_admins(exclude_id=existing.uid, active_only=True) == 0
            ):
                raise ValueError("系统至少需要保留一个启用状态的管理员账号。")
            user = self.build_user(data, existing=existing, db=db)
            duplicate = dao.get_by_username(user.username)
            if duplicate is not None and duplicate.uid != existing.uid:
                raise ValueError("登录账号已存在。")
            dao.update(user)
            refreshed = dao.get_by_id(user.uid) or user

            if user.status == "disabled":
                drop_user_sessions(user.uid, keep_token=current_token)
            else:
                if password_changed:
                    # 通过编辑表单修改密码同样要让该账号的其他会话失效；本人当前会话保留
                    keep_token = current_token if user.uid == current_user["id"] else None
                    drop_user_sessions(user.uid, keep_token=keep_token)
                refresh_user_sessions(user.uid, user_to_dict(refreshed))
            detail = f"修改账号 {user.username}（{user.role_label}·{user.status_label}）"
            if password_changed:
                detail += "，并修改登录密码"
            self.audit(
                db,
                current_user,
                "update",
                "users",
                user.uid,
                detail,
            )
            self.send_json(
                200,
                {
                    "success": True,
                    "rows": 1,
                    "user": user_to_dict(refreshed),
                },
            )
            return

        if method == "DELETE" and resource_id is not None:
            existing = dao.get_by_id(resource_id)
            if existing is None:
                self.send_json(404, {"error": "用户不存在或已被删除。"})
                return
            if existing.uid == current_user["id"]:
                raise ValueError("不能删除当前正在登录的账号。")
            if existing.role == "admin" and dao.count_admins(exclude_id=existing.uid) == 0:
                raise ValueError("系统至少需要保留一个管理员账号。")
            dao.delete_by_id(resource_id)
            drop_user_sessions(resource_id)
            self.audit(
                db,
                current_user,
                "delete",
                "users",
                resource_id,
                f"删除账号 {existing.username}",
            )
            self.send_json(200, {"success": True, "rows": 1})
            return

        self.send_json(405, {"error": "不支持的请求方式。"})
