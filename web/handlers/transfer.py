"""审计日志查询、CSV 导出与学生/课程 CSV 导入接口。"""

import csv
import io

from csv_transfer import (
    IMPORT_HEADER_ALIASES,
    IMPORT_REQUIRED_COLUMNS,
    build_audit_export_rows,
    build_course_import_payload,
    build_export_rows,
    build_student_import_payload,
)
from dao.audit_dao import AuditDAO
from dao.class_dao import ClassDAO
from dao.major_dao import MajorDAO
from web.constants import RESOURCE_DAO, RESOURCE_LABELS
from web.web_helpers import audit_to_dict, build_model, extract_filters, friendly_db_error


class TransferMixin:
    """操作日志查询/导出与业务数据 CSV 导入导出。"""

    def handle_audit_logs(self, db, query):
        """操作审计日志查询：仅管理员可调用。"""
        filters = {}
        for key in ("action", "status", "role"):
            value = query.get(key, [""])[0].strip()
            if value:
                filters[key] = value

        result = AuditDAO(db).query(
            keyword=query.get("keyword", [""])[0].strip(),
            filters=filters,
            sort=query.get("sort", [""])[0].strip() or None,
            order=query.get("order", [""])[0].strip() or None,
            page=query.get("page", ["1"])[0],
            page_size=query.get("page_size", ["10"])[0],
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

    def handle_audit_export(self, db, query, current_user=None):
        """按当前筛选条件导出全部操作日志为 CSV。"""
        filters = {}
        for key in ("action", "status", "role"):
            value = query.get(key, [""])[0].strip()
            if value:
                filters[key] = value

        result = AuditDAO(db).query(
            keyword=query.get("keyword", [""])[0].strip(),
            filters=filters,
            sort=query.get("sort", [""])[0].strip() or None,
            order=query.get("order", [""])[0].strip() or None,
            page=1,
            page_size=0,
        )
        headers, rows = build_audit_export_rows(result["items"])
        self.audit(
            db,
            current_user,
            "export",
            "audit_logs",
            None,
            f"导出操作日志共 {len(rows)} 条",
        )
        self.send_csv("audit_logs.csv", headers, rows)

    def handle_export(self, db, resource, query, extra_conditions=None, current_user=None):
        """把指定模块的数据按当前筛选条件导出为 CSV。"""
        dao = RESOURCE_DAO[resource](db)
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
            db,
            current_user,
            "export",
            resource,
            None,
            f"导出 {RESOURCE_LABELS.get(resource, resource)} 共 {len(rows)} 条",
        )
        self.send_csv(f"{resource}.csv", headers, rows)

    def handle_import(self, db, resource):
        """导入学生或课程 CSV，逐行校验并返回成功/失败明细。

        请求体带 dry_run=true 时只做预校验，不写入数据库。
        """
        if resource not in IMPORT_REQUIRED_COLUMNS:
            raise ValueError("仅支持导入学生和课程数据。")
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

        major_map = {item.major_code: item.mid for item in MajorDAO(db).get_all()}
        class_map = {item.class_no: item.cid for item in ClassDAO(db).get_all()}
        dao = RESOURCE_DAO[resource](db)

        existing_codes = set()
        code_field = "student_no" if resource == "students" else "course_no"
        if dry_run:
            for item in dao.get_all():
                code = getattr(item, code_field, None)
                if code:
                    existing_codes.add(str(code))
        seen_codes = set()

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
                else:
                    payload = build_course_import_payload(row, major_map)
                    summary = f"{payload.get('course_name', '')}（{payload.get('course_no', '')}）"

                if dry_run:
                    code = payload.get(code_field)
                    if code and (code in existing_codes or code in seen_codes):
                        label = "学号" if resource == "students" else "课程编号"
                        raise ValueError(f"数据重复：{label} {code} 已存在。")
                    if code:
                        seen_codes.add(code)

                model = build_model(resource, payload)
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
