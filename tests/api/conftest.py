"""pytest + requests 接口测试公共夹具。

这些用例只覆盖无需真实 MySQL 的认证、路由和权限前置校验。
需要数据库落库断言的端到端用例应放入独立集成测试，并通过环境变量提供测试库。
"""

from __future__ import annotations

import os
import sys
import threading
import time
import uuid

import pytest
import requests

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import web.web_app as web_app  # noqa: E402


class QuietHandler(web_app.WebRequestHandler):
    """关闭测试服务的控制台访问日志。"""

    def log_message(self, format, *args):  # noqa: A002 - 保持与标准库方法签名一致
        return


@pytest.fixture(scope="session")
def api_server():
    server = web_app.WebServer(("127.0.0.1", 0), QuietHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"

    # 等待端口可连接，避免慢机器上首个请求偶发失败。
    deadline = time.time() + 5
    last_error = None
    while time.time() < deadline:
        try:
            requests.get(f"{base_url}/api/config", timeout=1)
            break
        except requests.RequestException as exc:
            last_error = exc
            time.sleep(0.05)
    else:  # pragma: no cover - 仅测试环境启动异常时触发
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        raise RuntimeError(f"测试 HTTP 服务启动失败：{last_error}")

    yield base_url

    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


@pytest.fixture()
def client(api_server):
    session = requests.Session()
    session.base_url = api_server
    yield session
    session.close()


def _url(base_url: str, path: str) -> str:
    return f"{base_url}{path}"


@pytest.fixture()
def auth_headers(api_server):
    """注入内存会话并返回带 X-Auth-Token 的请求头。"""
    tokens: list[str] = []

    def _inject(user: dict) -> dict[str, str]:
        token = f"pytest-{user.get('role', 'user')}-{uuid.uuid4().hex}"
        web_app.SESSIONS[token] = {
            "user": user,
            "expires_at": time.time() + 60,
        }
        tokens.append(token)
        return {"X-Auth-Token": token}

    yield _inject

    for token in tokens:
        web_app.SESSIONS.pop(token, None)


@pytest.fixture()
def admin_user():
    return {"id": 1, "username": "admin", "role": "admin", "display_name": "系统管理员"}


@pytest.fixture()
def teacher_user():
    return {"id": 2, "username": "teacher", "role": "teacher", "teacher_id": None}


@pytest.fixture()
def unbound_student_user():
    return {"id": 5, "username": "student", "role": "student", "student_id": None}


@pytest.fixture()
def bound_student_user():
    return {"id": 6, "username": "student2", "role": "student", "student_id": 9}


def get_json(client, path, headers=None):
    response = client.get(_url(client.base_url, path), headers=headers, timeout=5)
    return response, response.json()


def post_json(client, path, payload=None, headers=None):
    response = client.post(
        _url(client.base_url, path),
        json={} if payload is None else payload,
        headers=headers,
        timeout=5,
    )
    return response, response.json()


def delete_json(client, path, headers=None):
    response = client.delete(_url(client.base_url, path), headers=headers, timeout=5)
    return response, response.json()
