"""本轮优化项单元测试：连接池、登录限流增强、优雅停机、启动辅助与索引迁移。"""

import io
import os
import pathlib
import re
import signal
import sys
import threading
import time
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import database
from db_pool import ConnectionPool, PooledConnection
from web import web_app
from web.handlers import auth as auth_module
from web.handlers.auth import default_admin_password_in_use
from web.handlers.base import BaseHandler
from web.web_security import LoginRateLimiter, login_ip_rate_key, login_rate_key


class FakeCursor:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeRawConnection:
    """模拟 pymysql 连接：记录 ping / rollback / commit / close 调用。"""

    def __init__(self):
        self.events = []
        self.open = True
        self.ping_error = None
        self.rollback_error = None

    def ping(self):
        self.events.append("ping")
        if self.ping_error is not None:
            raise self.ping_error

    def rollback(self):
        self.events.append("rollback")
        if self.rollback_error is not None:
            raise self.rollback_error

    def commit(self):
        self.events.append("commit")

    def cursor(self, *args, **kwargs):
        self.events.append("cursor")
        return FakeCursor()

    def close(self):
        self.events.append("close")
        self.open = False


class ConnectionPoolTests(unittest.TestCase):
    def make_pool(self, max_idle=2):
        created = []

        def factory():
            raw = FakeRawConnection()
            created.append(raw)
            return raw

        return ConnectionPool(factory, max_idle=max_idle), created

    def test_close_returns_connection_to_idle_pool_and_reuses_it(self):
        pool, created = self.make_pool()
        first = pool.acquire()
        self.assertIsInstance(first, PooledConnection)
        first.close()

        self.assertEqual(len(created), 1)
        self.assertEqual(pool.stats()["idle"], 1)
        self.assertIn("rollback", created[0].events)  # 归还前回滚未提交事务
        self.assertTrue(created[0].open)  # 没有被真正断开

        second = pool.acquire()
        self.assertEqual(len(created), 1)
        self.assertEqual(pool.stats()["reused"], 1)
        self.assertEqual(pool.stats()["idle"], 0)
        second.close()

    def test_close_is_idempotent_and_returned_connection_is_unusable(self):
        pool, _ = self.make_pool()
        conn = pool.acquire()
        conn.close()
        conn.close()  # 重复关闭不报错，也不会二次归还
        self.assertEqual(pool.stats()["idle"], 1)
        with self.assertRaises(RuntimeError):
            conn.cursor()
        with self.assertRaises(RuntimeError):
            conn.commit()

    def test_dead_idle_connection_is_discarded_and_replaced(self):
        pool, created = self.make_pool()
        first = pool.acquire()
        first.close()
        created[0].open = False  # 模拟空闲期间连接被服务端断开

        second = pool.acquire()
        self.assertEqual(len(created), 2)
        self.assertEqual(created[0].events[-1], "close")
        second.close()

    def test_ping_failure_discards_connection(self):
        pool, created = self.make_pool()
        first = pool.acquire()
        first.close()
        created[0].ping_error = RuntimeError("server has gone away")

        second = pool.acquire()
        self.assertEqual(len(created), 2)
        self.assertIn("close", created[0].events)
        second.close()

    def test_pool_limits_idle_connections(self):
        pool, created = self.make_pool(max_idle=1)
        first = pool.acquire()
        second = pool.acquire()
        first.close()
        second.close()

        self.assertEqual(pool.stats()["idle"], 1)
        self.assertEqual(len([raw for raw in created if not raw.open]), 1)

    def test_rollback_failure_discards_connection(self):
        pool, created = self.make_pool()
        conn = pool.acquire()
        created[0].rollback_error = RuntimeError("connection lost")
        conn.close()

        self.assertEqual(pool.stats()["idle"], 0)
        self.assertFalse(created[0].open)

    def test_commit_and_rollback_are_forwarded(self):
        pool, created = self.make_pool()
        conn = pool.acquire()
        conn.commit()
        conn.rollback()
        self.assertEqual(created[0].events[-2:], ["commit", "rollback"])
        conn.close()

    def test_close_pool_closes_idle_connections_and_rejects_acquire(self):
        pool, created = self.make_pool()
        conn = pool.acquire()
        conn.close()

        pool.close()
        self.assertTrue(pool.stats()["closed"])
        self.assertFalse(created[0].open)
        with self.assertRaises(RuntimeError):
            pool.acquire()

    def test_concurrent_acquire_uses_distinct_connections(self):
        pool, created = self.make_pool(max_idle=4)
        barrier = threading.Barrier(4)
        barrier_errors = []

        def worker():
            try:
                barrier.wait(timeout=5)
                conn = pool.acquire()
                time.sleep(0.03)
                conn.close()
            except Exception as exc:  # pragma: no cover - 并发异常时用于定位
                barrier_errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)

        self.assertEqual(barrier_errors, [])
        self.assertEqual(len(created), 4)
        self.assertEqual(pool.stats()["idle"], 4)
        self.assertEqual(pool.stats()["reused"], 0)


class DatabaseManagerPoolTests(unittest.TestCase):
    def make_manager(self, pool_size=2):
        manager = database.DatabaseManager({"host": "127.0.0.1"}, "cms_pool_test", pool_size=pool_size)
        created = []

        def fake_new_connection():
            raw = FakeRawConnection()
            created.append(raw)
            return raw

        manager._new_database_connection = fake_new_connection
        return manager, created

    def test_connect_database_reuses_pooled_connection(self):
        manager, created = self.make_manager()
        for _ in range(3):
            connection = manager.connect_database()
            connection.cursor()
            connection.close()

        self.assertEqual(len(created), 1)
        self.assertGreaterEqual(manager.pool_stats()["reused"], 2)
        manager.close_pool()
        self.assertIsNone(manager.pool_stats())

    def test_pool_size_zero_disables_pooling(self):
        manager, created = self.make_manager(pool_size=0)
        first = manager.connect_database()
        first.close()
        second = manager.connect_database()
        second.close()

        self.assertEqual(len(created), 2)
        self.assertIsNone(manager.pool_stats())

    def test_resolve_pool_size_reads_environment(self):
        cases = [
            (None, database.DEFAULT_POOL_SIZE),
            ("", database.DEFAULT_POOL_SIZE),
            ("0", 0),
            ("8", 8),
            ("-3", 0),
            ("100", 32),
            ("abc", database.DEFAULT_POOL_SIZE),
        ]
        for raw, expected in cases:
            env = {} if raw is None else {"MYSQL_POOL_SIZE": raw}
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(database.resolve_pool_size(), expected, raw)


class LoginHardeningTests(unittest.TestCase):
    class DummyHandler(auth_module.AuthMixin):
        database = object()

        def __init__(self, payload, ip="127.0.0.1"):
            self.payload = payload
            self.client_address = (ip, 12345)
            self.responses = []
            self.audits = []

        def read_json(self):
            return self.payload

        def send_json(self, status, payload):
            self.responses.append((status, payload))

        def audit(self, *args, **kwargs):
            self.audits.append((args, kwargs))

    @staticmethod
    def _admin_user():
        from password_utils import hash_password

        return SimpleNamespace(
            uid=1,
            username="admin",
            password_hash=hash_password("secret-123"),
            display_name="系统管理员",
            role="admin",
            role_label="管理员",
            status="active",
            status_label="启用",
            last_login_at=None,
            student_id=None,
            student_name=None,
            student_no=None,
            teacher_id=None,
            teacher_name=None,
            teacher_no=None,
        )

    def test_rate_limited_login_returns_429_and_writes_audit(self):
        account_limiter = LoginRateLimiter(max_attempts=1, window_seconds=60, lock_seconds=120)
        account_limiter.record_failure(login_rate_key("127.0.0.1", "admin"))
        ip_limiter = LoginRateLimiter(max_attempts=5, window_seconds=60, lock_seconds=120)

        handler = self.DummyHandler({"username": "admin", "password": "whatever"})
        with (
            mock.patch.object(auth_module, "LOGIN_LIMITER", account_limiter),
            mock.patch.object(auth_module, "LOGIN_IP_LIMITER", ip_limiter),
        ):
            handler.api_login(None)

        status, payload = handler.responses[-1]
        self.assertEqual(status, 429)
        self.assertIn("登录失败次数过多", payload["error"])
        args, kwargs = handler.audits[-1]
        self.assertEqual(args[2], "login_blocked")
        self.assertEqual(args[3], "users")
        self.assertEqual(kwargs["status"], "failed")
        self.assertEqual(kwargs["username"], "admin")

    def test_same_ip_failures_across_usernames_trigger_ip_lock(self):
        account_limiter = LoginRateLimiter(max_attempts=5, window_seconds=300, lock_seconds=300)
        ip_limiter = LoginRateLimiter(max_attempts=2, window_seconds=300, lock_seconds=300)
        empty_dao = lambda db: SimpleNamespace(get_by_username=lambda name: None)  # noqa: E731

        with (
            mock.patch.object(auth_module, "LOGIN_LIMITER", account_limiter),
            mock.patch.object(auth_module, "LOGIN_IP_LIMITER", ip_limiter),
            mock.patch.object(auth_module, "UserDAO", empty_dao),
        ):
            first = self.DummyHandler({"username": "user-a", "password": "x"})
            with self.assertRaises(ValueError):
                first.api_login(None)
            second = self.DummyHandler({"username": "user-b", "password": "x"})
            with self.assertRaises(ValueError):
                second.api_login(None)
            third = self.DummyHandler({"username": "user-c", "password": "x"})
            third.api_login(None)

        status, payload = third.responses[-1]
        self.assertEqual(status, 429)
        self.assertIn("登录失败次数过多", payload["error"])
        # 换账号重试同样被 IP 维度拦下，并留下审计记录
        self.assertEqual(third.audits[-1][0][2], "login_blocked")

    def test_successful_login_clears_account_and_ip_failures(self):
        account_limiter = LoginRateLimiter(max_attempts=3, window_seconds=300, lock_seconds=300)
        ip_limiter = LoginRateLimiter(max_attempts=3, window_seconds=300, lock_seconds=300)
        account_key = login_rate_key("127.0.0.1", "admin")
        ip_key = login_ip_rate_key("127.0.0.1")
        account_limiter.record_failure(account_key)
        ip_limiter.record_failure(ip_key)

        fake_user = self._admin_user()

        class FakeUserDAO:
            def __init__(self, db):
                self.db = db

            def get_by_username(self, username):
                return fake_user if username == "admin" else None

            def record_login(self, uid):
                pass

        handler = self.DummyHandler({"username": "admin", "password": "secret-123"})
        handler.database = mock.MagicMock()
        handler.database.list_tables.return_value = ["users"]
        with (
            mock.patch.object(auth_module, "LOGIN_LIMITER", account_limiter),
            mock.patch.object(auth_module, "LOGIN_IP_LIMITER", ip_limiter),
            mock.patch.object(auth_module, "UserDAO", FakeUserDAO),
        ):
            handler.api_login(None)

        self.assertEqual(handler.responses[-1][0], 200)
        self.assertNotIn(account_key, account_limiter._records)
        self.assertNotIn(ip_key, ip_limiter._records)

    def test_ip_rate_key_is_shared_across_usernames_but_not_accounts(self):
        self.assertEqual(login_ip_rate_key("127.0.0.1"), "127.0.0.1|*")
        self.assertNotEqual(login_ip_rate_key("127.0.0.1"), login_rate_key("127.0.0.1", "admin"))
        self.assertNotEqual(login_ip_rate_key("127.0.0.1"), login_ip_rate_key("10.0.0.1"))


class DefaultAdminPasswordTests(unittest.TestCase):
    def test_detects_default_password(self):
        from password_utils import hash_password

        user = SimpleNamespace(password_hash=hash_password("admin123"))
        with mock.patch.object(auth_module, "UserDAO") as dao_cls:
            dao_cls.return_value.get_by_username.return_value = user
            self.assertTrue(default_admin_password_in_use(object()))

    def test_returns_false_for_custom_password_or_missing_admin(self):
        from password_utils import hash_password

        for user in (SimpleNamespace(password_hash=hash_password("Str0ng-Pass")), None):
            with mock.patch.object(auth_module, "UserDAO") as dao_cls:
                dao_cls.return_value.get_by_username.return_value = user
                self.assertFalse(default_admin_password_in_use(object()))

    def test_returns_false_when_database_query_fails(self):
        with mock.patch.object(auth_module, "UserDAO", side_effect=RuntimeError("db down")):
            self.assertFalse(default_admin_password_in_use(object()))


class GracefulShutdownTests(unittest.TestCase):
    class FakeServer:
        def __init__(self):
            self.called = threading.Event()

        def shutdown(self):
            self.called.set()

    def test_graceful_shutdown_runs_in_background_thread(self):
        server = self.FakeServer()
        thread = web_app.graceful_shutdown(server)
        thread.join(timeout=2)
        self.assertFalse(thread.is_alive())
        self.assertTrue(server.called.is_set())

    def test_install_shutdown_handlers_registers_sigterm_and_sigint(self):
        server = self.FakeServer()
        registered = {}

        def fake_signal(signum, handler):
            registered[signum] = handler

        with mock.patch.object(web_app.signal, "signal", side_effect=fake_signal):
            installed = web_app.install_shutdown_handlers(server)

        self.assertEqual(installed, ["SIGTERM", "SIGINT"])
        self.assertEqual(set(registered), {signal.SIGTERM, signal.SIGINT})
        registered[signal.SIGTERM](signal.SIGTERM, None)
        self.assertTrue(server.called.wait(timeout=2))

    def test_install_shutdown_handlers_tolerates_unsupported_signal(self):
        server = web_app.WebServer.__new__(web_app.WebServer)
        with mock.patch.object(web_app.signal, "signal", side_effect=ValueError("not main thread")):
            self.assertEqual(web_app.install_shutdown_handlers(server), [])


class PortHelpersTests(unittest.TestCase):
    def test_resolve_port_reads_valid_env(self):
        with mock.patch.dict(os.environ, {"PORT": "8123"}, clear=False):
            self.assertEqual(web_app.resolve_port(), 8123)

    def test_resolve_port_falls_back_on_missing_or_invalid_values(self):
        for raw in (None, "", "abc", "0", "70000"):
            env = {} if raw is None else {"PORT": raw}
            with mock.patch.dict(os.environ, env, clear=True):
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(web_app.resolve_port(), 8000, raw)

    def test_find_available_port_reports_actual_range(self):
        with mock.patch.object(web_app, "WebServer", side_effect=OSError("busy")):
            with self.assertRaises(RuntimeError) as raised:
                web_app.find_available_port(8100, max_try=3)
        message = str(raised.exception)
        self.assertIn("8100 到 8102", message)
        self.assertIn("PORT", message)


class AccessLogTimingTests(unittest.TestCase):
    def test_log_request_appends_elapsed_milliseconds(self):
        handler = object.__new__(BaseHandler)
        handler.requestline = "GET /api/stats HTTP/1.1"
        handler._request_started_at = time.perf_counter() - 0.05
        messages = []
        handler.log_message = lambda fmt, *args: messages.append(fmt % args)

        handler.log_request(200, "-")

        self.assertEqual(len(messages), 1)
        self.assertIn('"GET /api/stats HTTP/1.1" 200 -', messages[0])
        self.assertRegex(messages[0], r"\d+ms$")


class EnrollmentIndexMigrationTests(unittest.TestCase):
    class RecordingCursor:
        def __init__(self, index_exists=False):
            self.executed = []
            self.index_exists = index_exists
            self.last_sql = ""

        def execute(self, sql, params=None):
            self.executed.append((sql, params))
            self.last_sql = sql

        def fetchone(self):
            if self.index_exists and "information_schema.STATISTICS" in self.last_sql:
                return {"exists": 1}
            return None

    def test_adds_composite_index_when_missing(self):
        cursor = self.RecordingCursor()
        database.DatabaseManager({}, "cms_index_test")._migrate_enrollments(cursor)

        index_sqls = [
            sql
            for sql, _ in cursor.executed
            if sql.strip().upper().startswith("ALTER TABLE") and "idx_enrollments_course_semester_status" in sql
        ]
        self.assertEqual(len(index_sqls), 1)
        self.assertIn("(course_id, semester, status)", index_sqls[0])

    def test_skips_composite_index_when_already_present(self):
        cursor = self.RecordingCursor(index_exists=True)
        database.DatabaseManager({}, "cms_index_test")._migrate_enrollments(cursor)

        index_sqls = [
            sql
            for sql, _ in cursor.executed
            if sql.strip().upper().startswith("ALTER TABLE") and "idx_enrollments_course_semester_status" in sql
        ]
        self.assertEqual(index_sqls, [])


class InlineScriptRemovalTests(unittest.TestCase):
    def test_index_uses_external_boot_script_only(self):
        web_dir = pathlib.Path(database.__file__).resolve().parent / "web"
        html = (web_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn('<script src="/boot.js?v=__ASSET_VERSION__"></script>', html)
        inline_scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", html)
        self.assertEqual(inline_scripts, [])
        boot_js = (web_dir / "boot.js").read_text(encoding="utf-8")
        self.assertIn("cms_theme", boot_js)

    def test_app_js_sets_dynamic_styles_through_cssom(self):
        web_dir = pathlib.Path(database.__file__).resolve().parent / "web"
        app_js = (web_dir / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("style: `", app_js)
        self.assertIn("node.style[prop]", app_js)


if __name__ == "__main__":
    unittest.main()
