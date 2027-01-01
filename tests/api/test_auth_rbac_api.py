"""认证、会话与 RBAC 接口测试。

这些用例验证“请求是否在访问数据库业务逻辑前被正确拦截”，
因此使用内存会话注入身份，不依赖真实 MySQL 数据。
"""

from __future__ import annotations

import time

import pytest

from conftest import delete_json, get_json, post_json
import web.web_app as web_app


PROTECTED_GET_PATHS = [
    "/api/me",
    "/api/students",
    "/api/courses",
    "/api/audit-logs",
    "/api/enrollment-settings",
    "/api/transcript",
    "/api/export/students",
]

TEACHER_FORBIDDEN_GET_PATHS = [
    "/api/users",
    "/api/audit-logs",
    "/api/enrollment-settings",
    "/api/stats",
    "/api/teachers",
]


def test_public_config_and_security_headers(client):
    response = client.get(f"{client.base_url}/api/config", timeout=5)

    assert response.status_code == 200
    body = response.json()
    assert "database" in body
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    csp = response.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "unsafe-inline" not in csp


def test_health_is_public_and_reports_database_status(client):
    response = client.get(f"{client.base_url}/api/health", timeout=5)

    # 无测试数据库注入时允许返回 503，但不能要求登录或暴露异常堆栈。
    assert response.status_code in (200, 503)
    body = response.json()
    assert body["status"] in ("ok", "unhealthy")
    if response.status_code == 503:
        assert body["database"] in ("not_initialized", "unavailable")


@pytest.mark.parametrize("path", PROTECTED_GET_PATHS)
def test_protected_get_endpoints_require_token(client, path):
    response, body = get_json(client, path)

    assert response.status_code == 401
    assert "登录" in body["error"]


def test_logout_requires_token(client):
    response, body = post_json(client, "/api/logout", {})

    assert response.status_code == 401
    assert "登录" in body["error"]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"username": "admin"},
        {"password": "admin123"},
        {"db_password": "should-not-be-accepted"},
    ],
)
def test_login_requires_app_username_and_password(client, payload):
    response, body = post_json(client, "/api/login", payload)

    assert response.status_code == 400
    assert "用户名和密码" in body["error"]


def test_login_rejects_invalid_json(client):
    response = client.post(
        f"{client.base_url}/api/login",
        data=b"{invalid-json",
        headers={"Content-Type": "application/json"},
        timeout=5,
    )

    assert response.status_code == 400
    assert "JSON" in response.json()["error"]


def test_authenticated_me_returns_current_session_user(client, auth_headers, admin_user):
    headers = auth_headers(admin_user)

    response, body = get_json(client, "/api/me", headers)

    assert response.status_code == 200
    assert body["user"]["username"] == "admin"
    assert body["user"]["role"] == "admin"


def test_expired_session_is_rejected_and_removed(client, auth_headers, admin_user):
    headers = auth_headers(admin_user)
    token = headers["X-Auth-Token"]
    web_app.SESSIONS[token]["expires_at"] = time.time() - 1

    response, body = get_json(client, "/api/me", headers)

    assert response.status_code == 401
    assert "登录" in body["error"]
    assert token not in web_app.SESSIONS


@pytest.mark.parametrize("path", TEACHER_FORBIDDEN_GET_PATHS)
def test_teacher_cannot_access_admin_only_get_apis(
    client, auth_headers, teacher_user, path
):
    headers = auth_headers(teacher_user)

    response, body = get_json(client, path, headers)

    assert response.status_code == 403
    assert body["error"]


def test_teacher_cannot_write_major_resource(client, auth_headers, teacher_user):
    headers = auth_headers(teacher_user)

    response, body = post_json(
        client,
        "/api/majors",
        {"major_name": "越权测试专业"},
        headers,
    )

    assert response.status_code == 403
    assert "授权班级" in body["error"]


def test_teacher_cannot_bulk_import(client, auth_headers, teacher_user):
    headers = auth_headers(teacher_user)

    response, body = post_json(
        client,
        "/api/import/students",
        {"csv_text": "name,gender,age,phone,major_code\n"},
        headers,
    )

    assert response.status_code == 403
    assert "批量导入" in body["error"]


def test_student_cannot_access_admin_student_list(
    client, auth_headers, unbound_student_user
):
    headers = auth_headers(unbound_student_user)

    response, body = get_json(client, "/api/students", headers)

    assert response.status_code == 403
    assert "学生账号只能访问" in body["error"]


def test_unbound_student_portal_returns_binding_error(
    client, auth_headers, unbound_student_user
):
    headers = auth_headers(unbound_student_user)

    response, body = get_json(client, "/api/my/profile", headers)

    assert response.status_code == 403
    assert "未绑定学生档案" in body["error"]


def test_student_cannot_access_unknown_api_catch_all(
    client, auth_headers, bound_student_user
):
    headers = auth_headers(bound_student_user)

    response, body = get_json(client, "/api/unknown-admin-resource", headers)

    assert response.status_code == 403
    assert "学生账号只能访问" in body["error"]


def test_student_drop_enrollment_id_must_be_integer(
    client, auth_headers, bound_student_user
):
    headers = auth_headers(bound_student_user)

    response, body = delete_json(client, "/api/my/enrollments/not-an-id", headers)

    assert response.status_code == 400
    assert "选课记录编号必须是整数" in body["error"]


def test_admin_audit_cleanup_validates_retention_days_before_database(
    client, auth_headers, admin_user
):
    headers = auth_headers(admin_user)

    response, body = post_json(
        client,
        "/api/audit-logs/cleanup",
        {"days": 3},
        headers,
    )

    assert response.status_code == 400
    assert "保留天数不能小于 7" in body["error"]
