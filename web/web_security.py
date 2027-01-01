"""Web 安全辅助：登录失败限流、安全响应头与请求体大小限制。"""

import threading
import time

# 单次 JSON 请求体上限（导入 CSV 通过 JSON 文本提交，预留足够空间）。
MAX_JSON_BODY_BYTES = 5 * 1024 * 1024

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    # 页面脚本全部来自同源外部文件（启动脚本 boot.js + 主脚本 app.js），
    # 样式只来自 styles.css；动态样式通过 CSSOM 逐项设置，因此不需要 unsafe-inline。
    "Content-Security-Policy": (
        "default-src 'self'; "
        "img-src 'self' data:; "
        "style-src 'self'; "
        "script-src 'self'; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    ),
}


def login_rate_key(ip, username):
    """生成登录限流键：按来源 IP 与登录账号组合计数。"""
    return f"{(ip or '').strip()}|{(username or '').strip().lower()}"


def login_ip_rate_key(ip):
    """生成按来源 IP 的全局限流键，防止同一来源换账号批量尝试。"""
    return f"{(ip or '').strip()}|*"


class LoginRateLimiter:
    """内存登录限流器：窗口期内失败次数达到阈值后临时锁定。

    多线程 Web 服务会并发读写失败记录，所有操作都通过实例锁串行化。
    """

    def __init__(self, max_attempts=5, window_seconds=300, lock_seconds=300, clock=None):
        self.max_attempts = max(1, int(max_attempts))
        self.window_seconds = max(1, int(window_seconds))
        self.lock_seconds = max(1, int(lock_seconds))
        self._clock = clock or time.time
        self._records = {}
        self._lock = threading.RLock()

    def _now(self):
        return float(self._clock())

    def retry_after(self, key):
        """返回剩余锁定秒数；未锁定返回 0，锁定过期后自动清除记录。"""
        with self._lock:
            record = self._records.get(key)
            if record is None:
                return 0
            now = self._now()
            locked_until = record.get("locked_until", 0)
            if locked_until > now:
                return max(1, int(locked_until - now + 0.999))
            if locked_until:
                self._records.pop(key, None)
            return 0

    def record_failure(self, key):
        """记录一次失败；触发锁定时返回锁定秒数，否则返回 0。"""
        with self._lock:
            now = self._now()
            record = self._records.setdefault(key, {"failures": [], "locked_until": 0})
            failures = [stamp for stamp in record["failures"] if now - stamp < self.window_seconds]
            failures.append(now)
            if len(failures) >= self.max_attempts:
                record["failures"] = []
                record["locked_until"] = now + self.lock_seconds
                return self.lock_seconds
            record["failures"] = failures
            return 0

    def reset(self, key):
        """登录成功后清除该键的失败记录。"""
        with self._lock:
            self._records.pop(key, None)

    def prune(self):
        """清理窗口与锁定均已过期的记录，避免内存持续增长。"""
        with self._lock:
            now = self._now()
            expired = []
            for key, record in self._records.items():
                locked_until = record.get("locked_until", 0)
                if locked_until > now:
                    continue
                failures = [stamp for stamp in record.get("failures", []) if now - stamp < self.window_seconds]
                if failures:
                    record["failures"] = failures
                else:
                    expired.append(key)
            for key in expired:
                self._records.pop(key, None)
