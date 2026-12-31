"""审计日志查询、CSV 导出与学生/课程 CSV 导入接口。"""

import csv
import io
from datetime import datetime

from csv_transfer import (
    IMPORT_HEADER_ALIASES,
    IMPORT_REQUIRED_COLUMNS,
    build_audit_export_rows,
    build_course_import_payload,
    build_enrollment_import_payload,
    build_export_rows,
    build_student_import_payload,
)
from dao.audit_dao import AuditDAO
from dao.class_dao import ClassDAO
from dao.course_dao import CourseDAO
from dao.enrollment_dao import EnrollmentDAO
from dao.major_dao import MajorDAO
from dao.student_dao import StudentDAO
from web.constants import RESOURCE_DAO, RESOURCE_LABELS, TEACHER_WRITABLE_RESOURCES
from web.validators import validate_course_capacity, validate_enrollment_course
from web.web_helpers import (
    audit_to_dict,
    build_in_condition,
    build_model,
    extract_filters,
    friendly_db_error,
    parse_int,
)


def build_audit_date_conditions(query):
    """把 start_date/end_date 查询参数转换为审计日志的创建时间范围条件。"""
    start_text = query.get("start_date", [""])[0].strip()
    end_text = query.get("end_date", [""])[0].strip()
    start_date = None
    end_date = None
    if start_text:
        try:
            start_date = datetime.strptime(start_text, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("开始日期格式不正确，应为 YYYY-MM-DD。") from exc
    if end_text:
        try:
            end_date = datetime.strptime(end_text, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("结束日期格式不正确，应为 YYYY-MM-DD。") from exc
    if start_date and end_date and start_date > end_date:
        raise ValueError("开始日期不能晚于结束日期。")

    conditions = []
    if start_text:
        conditions.append(("l.created_at >= %s", [f"{start_text} 00:00:00"]))
    if end_text:
        conditions.append(("l.created_at <= %s", [f"{end_text} 23:59:59"]))
    return conditions


class TransferMixin:
    """操作日志查询/导出/清理与业务数据 CSV 导入导出。"""

    def api_audit_logs(self, ctx):
        """操作审计日志查询、导出与过期清理。

        仅支持 GET 查询/导出与 POST /cleanup；其他方法统一返回 405。
        清理与查询/导出均仅管理员可调用。
        """
        if ctx.method == "POST" and len(ctx.parts) >= 3 and ctx.parts[2] == "cleanup":
            if ctx.role != "admin":
                self.send_json(403, {"error": "只有管理员可以清理操作日志。"})
                return
            self._cleanup_audit_logs(ctx)
            return
        if ctx.method != "GET":
            self.send_json(405, {"error": "操作日志仅支持查询。"})
            return
        if ctx.role != "admin":
            self.send_json(403, {"error": "只有管理员可以查看操作日志。"})
            return
        if len(ctx.parts) >= 3 and ctx.parts[2] == "export":
            self._export_audit_logs(ctx)
            return
        self._list_audit_logs(ctx)

    def _audit_filters(self, query):
        filters = {}
        for key in ("action", "status", "role"):
            value = query.get(key, [""])[0].strip()
            if value:
                filters[key] = value
        return filters

    def _list_audit_logs(self, ctx):
        query = ctx.query
        result = AuditDAO(ctx.db).query(
            keyword=query.get("keyword", [""])[0].strip(),
            filters=self._audit_filters(query),
            sort=query.get("sort", [""])[0].strip() or None,
            order=query.get("order", [""])[0].strip() or None,
            page=query.get("page", ["1"])[0],
            page_size=query.get("page_size", ["10"])[0],
            extra_conditions=build_audit_date_conditions(query),
        )
        self.send_json(
            200,
            {
                "items": [audit_to_dict(item) for item in result["items"]],
                "total": result["total"],
                "page": result["page"],
                "page_size": result["page_size"],
            },
        )

    def _export_audit_logs(self, ctx):
        query = ctx.query
        result = AuditDAO(ctx.db).query(
            keyword=query.get("keyword", [""])[0].strip(),
            filters=self._audit_filters(query),
            sort=query.get("sort", [""])[0].strip() or None,
            order=query.get("order", [""])[0].strip() or None,
            page=1,
            page_size=0,
            extra_conditions=build_audit_date_conditions(query),
        )
        headers, rows = build_audit_export_rows(result["items"])
        self.audit(
            ctx.db,
            ctx.user,
            "export",
            "audit_logs",
            None,
            f"导出操作日志共 {len(rows)} 条",
        )
        self.send_csv("audit_logs.csv", headers, rows)

    def _cleanup_audit_logs(self, ctx):
        """删除指定天数之前的操作日志，并记录清理动作。"""
        data = self.read_json()
        days = parse_int(data.get("days"), "保留天数", 7, 3650)
        deleted = AuditDAO(ctx.db).delete_before(days)
        self.audit(
            ctx.db,
            ctx.user,
            "delete",
            "audit_logs",
            None,
            f"清理 {days} 天前的操作日志共 {deleted} 条",
        )
        self.send_json(200, {"success": True, "days": days, "deleted": deleted})

    def api_export(self, ctx, resource):
        """把指定模块的数据按当前筛选条件导出为 CSV；教师仅限授权班级范围。"""
        if resource not in RESOURCE_DAO:
            raise ValueError("不支持导出该模块。")
        if ctx.role == "teacher" and resource not in TEACHER_WRITABLE_RESOURCES:
            self.send_json(403, {"error": "教师不能导出该模块。"})
            return
        extra_conditions = None
        if ctx.role == "teacher":
            class_ids = ctx.teacher_class_ids
            if not class_ids:
                extra_conditions = [("1 = 0", [])]
            elif resource in ("students", "enrollments"):
                extra_conditions = [build_in_condition("s.class_id", class_ids)]
        self._export_resource(ctx, resource, extra_conditions)

    def _export_resource(self, ctx, resource, extra_conditions=None):
        query = ctx.query
        dao = RESOURCE_DAO[resource](ctx.db)
        result = dao.query(
            keyword=query.get("keyword", [""])[0].strip(),
            filters=extract_filters(resource, query),
            sort=query.get("sort", [""])[0].strip() or None,
            order=query.get("order", [""])[0].strip() or None,
            page=1,
            page_size=0,
            extra_conditions=extra_conditions,
        )
        headers, rows = build_export_rows(resource, result["items"])
        self.audit(
            ctx.db,
            ctx.user,
            "export",
            resource,
            None,
            f"导出 {RESOURCE_LABELS.get(resource, resource)} 共 {len(rows)} 条",
        )
        self.send_csv(f"{resource}.csv", headers, rows)

    def api_import(self, ctx, resource):
        """批量导入学生、课程或选课成绩 CSV，并在非预校验时记录审计日志；仅管理员可调用。"""
        result = self._import_csv(ctx, resource)
        if not result.get("dry_run"):
            self.audit(
                ctx.db,
                ctx.user,
                "import",
                resource,
                None,
                f"导入成功 {result['success_count']} 条，失败 {result['error_count']} 条",
            )
        self.send_json(200, result)

    def _import_csv(self, ctx, resource):
        """导入学生、课程或选课成绩 CSV，逐行校验并返回成功/失败明细。

        请求体带 dry_run=true 时只做预校验，不写入数据库。
        """
        if resource not in IMPORT_REQUIRED_COLUMNS:
            raise ValueError("仅支持导入学生、课程和选课成绩数据。")
        data = self.read_json()
        dry_run = bool(data.get("dry_run"))
        csv_text = data.get("csv_text")
        if not isinstance(csv_text, str) or not csv_text.strip():
            raise ValueError("请选择要导入的 CSV 文件。")

        csv_text = csv_text.lstrip("\ufeff")
        reader = csv.DictReader(io.StringIO(csv_text))
        if reader.fieldnames is None:
            raise ValueError("CSV 文件缺少表头。")

        normalized_fields = []
        for name in reader.fieldnames:
            clean_name = (name or "").strip()
            normalized_fields.append(IMPORT_HEADER_ALIASES.get(clean_name, clean_name))
        reader.fieldnames = normalized_fields

        required = IMPORT_REQUIRED_COLUMNS[resource]
        missing = [name for name in required if name not in normalized_fields]
        if missing:
            raise ValueError("CSV 表头缺少字段：" + "、".join(missing))

        db = ctx.db
        major_map = {}
        class_map = {}
        student_map = {}
        course_map = {}
        if resource in ("students", "courses"):
            major_map = {item.major_code: item.mid for item in MajorDAO(db).get_all()}
        if resource == "students":
            class_map = {item.class_no: item.cid for item in ClassDAO(db).get_all()}
        if resource == "enrollments":
            student_map = {str(item.student_no): item.sid for item in StudentDAO(db).get_all() if item.student_no}
            course_map = {str(item.course_no): item.cid for item in CourseDAO(db).get_all() if item.course_no}
        dao = RESOURCE_DAO[resource](db)

        existing_codes = set()
        existing_keys = set()
        code_field = "student_no" if resource == "students" else "course_no"
        if dry_run and resource == "enrollments":
            for item in EnrollmentDAO(db).get_all():
                existing_keys.add((item.student_id, item.course_id, item.semester))
        elif dry_run:
            for item in dao.get_all():
                code = getattr(item, code_field, None)
                if code:
                    existing_codes.add(str(code))
        seen_codes = set()
        seen_keys = set()
        pending_counts = {}

        success_count = 0
        errors = []
        preview_rows = []
        for row_number, raw_row in enumerate(reader, start=2):
            row = {}
            for key, value in raw_row.items():
                if key is None:
                    continue
                row[key.strip()] = str(value or "").strip()
            if not any(row.values()):
                continue
            try:
                if resource == "students":
                    payload = build_student_import_payload(row, major_map, class_map)
                    summary = (
                        f"{payload.get('name', '')}（"
                        f"{payload.get('student_no') or '无学号'}）· "
                        f"{row.get('major_code', '')}"
                    )
                elif resource == "courses":
                    payload = build_course_import_payload(row, major_map)
                    summary = f"{payload.get('course_name', '')}（{payload.get('course_no', '')}）"
                else:
                    payload = build_enrollment_import_payload(row, student_map, course_map)
                    summary = (
                        f"{row.get('student_no', '')} · {row.get('course_no', '')} · {payload.get('semester', '')}"
                    )

                if dry_run and resource in ("students", "courses"):
                    code = payload.get(code_field)
                    if code and (code in existing_codes or code in seen_codes):
                        label = "学号" if resource == "students" else "课程编号"
                        raise ValueError(f"数据重复：{label} {code} 已存在。")
                    if code:
                        seen_codes.add(code)

                model = build_model(resource, payload)

                if resource == "enrollments":
                    validate_enrollment_course(db, model.student_id, model.course_id)
                    if dry_run:
                        key = (model.student_id, model.course_id, model.semester)
                        if key in existing_keys or key in seen_keys:
                            raise ValueError("数据重复：该学生本学期已存在这门课程的选课记录。")
                        if model.status != "已退课":
                            pending_key = (model.course_id, model.semester)
                            validate_course_capacity(
                                db,
                                model.course_id,
                                model.semester,
                                pending=pending_counts.get(pending_key, 0),
                            )
                            pending_counts[pending_key] = pending_counts.get(pending_key, 0) + 1
                        seen_keys.add(key)
                    elif model.status != "已退课":
                        validate_course_capacity(db, model.course_id, model.semester)

                if not dry_run:
                    dao.add(model)
                success_count += 1
                if dry_run:
                    preview_rows.append(
                        {
                            "row": row_number,
                            "ok": True,
                            "summary": summary,
                            "error": "",
                        }
                    )
            except Exception as exc:
                message = friendly_db_error(exc)
                errors.append(
                    {
                        "row": row_number,
                        "error": message,
                    }
                )
                if dry_run:
                    preview_rows.append(
                        {
                            "row": row_number,
                            "ok": False,
                            "summary": "",
                            "error": message,
                        }
                    )

        result = {
            "success_count": success_count,
            "error_count": len(errors),
            "errors": errors,
        }
        if dry_run:
            result["dry_run"] = True
            result["preview"] = preview_rows
        return result
