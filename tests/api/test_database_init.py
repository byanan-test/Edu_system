"""数据库初始化安全性与容器化适配测试。"""

from __future__ import annotations

import pytest

from database import DatabaseManager


def test_database_name_only_allows_safe_identifier():
    with pytest.raises(ValueError, match="数据库名"):
        DatabaseManager({}, "student_cms; DROP DATABASE mysql")


def test_schema_for_current_database_removes_database_level_statements():
    manager = DatabaseManager({}, "student_cms")

    sql = manager._schema_for_current_database()

    assert "CREATE DATABASE" not in sql.upper()
    assert "USE student_cms" not in sql
    assert "CREATE TABLE IF NOT EXISTS majors" in sql


def test_initial_admin_password_can_come_from_environment(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "strong-initial-password")
    manager = DatabaseManager({}, "student_cms")
    captured = []

    class FakeCursor:
        def execute(self, sql, params=None):
            captured.append((sql, params))

    manager._seed_default_user(FakeCursor())

    sql, params = captured[0]
    assert "INSERT IGNORE INTO users" in sql
    assert params[0] == "admin"
    # 不能把明文密码直接写入 SQL；参数中保存的是密码哈希。
    assert params[1] != "strong-initial-password"
    assert len(params[1]) > 20
