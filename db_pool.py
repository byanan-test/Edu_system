"""MySQL 空闲连接池：复用已建立的连接，减少每次查询的握手与认证开销。

DatabaseManager.connect_database() 默认从池中借用连接；DAO 仍按原有习惯调用
connection.close()，池化连接代理会把它归还到池里而不是真正断开。

设计取舍：
- 只限制空闲连接数量（max_idle），并发高峰时按需新建连接，不阻塞请求线程；
- 借出前 ping 一次，服务端已断开的连接自动丢弃并新建；
- 归还前回滚未提交事务，保持与“用完即断开”时 InnoDB 自动回滚一致的语义；
- 通过环境变量 MYSQL_POOL_SIZE 配置空闲连接数，0 表示关闭连接复用。
"""

import threading

DEFAULT_POOL_SIZE = 4


class PooledConnection:
    """池化连接代理：对外接口与 pymysql 连接一致，close() 表示归还连接池。"""

    def __init__(self, raw, pool):
        self._raw = raw
        self._pool = pool
        self._returned = False

    def _ensure_open(self):
        if self._returned:
            raise RuntimeError("连接已归还连接池，不能继续使用。")

    def cursor(self, *args, **kwargs):
        self._ensure_open()
        return self._raw.cursor(*args, **kwargs)

    def commit(self):
        self._ensure_open()
        self._raw.commit()

    def rollback(self):
        self._ensure_open()
        self._raw.rollback()

    def close(self):
        """归还连接而不是断开；重复调用是安全的。"""
        if self._returned:
            return
        self._returned = True
        self._pool.release(self._raw)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        self._ensure_open()
        return getattr(self._raw, name)


class ConnectionPool:
    """线程安全的空闲连接池。"""

    def __init__(self, connect_factory, max_idle=DEFAULT_POOL_SIZE):
        self._connect = connect_factory
        self._max_idle = max(0, int(max_idle))
        self._idle = []
        self._lock = threading.Lock()
        self._closed = False
        self._created = 0
        self._reused = 0

    def acquire(self):
        """借出一条可用连接；有空闲连接时复用，否则新建。"""
        while True:
            with self._lock:
                if self._closed:
                    raise RuntimeError("连接池已关闭。")
                raw = self._idle.pop() if self._idle else None
            if raw is None:
                raw = self._connect()
                with self._lock:
                    self._created += 1
                return PooledConnection(raw, self)

            if self._is_alive(raw):
                with self._lock:
                    self._reused += 1
                return PooledConnection(raw, self)
            # 空闲期间被服务端断开（wait_timeout 等），丢弃后继续取连接
            self._discard(raw)

    def release(self, raw):
        """归还连接：回滚未提交事务后放回空闲列表；池满或已关闭时真正断开。"""
        with self._lock:
            pool_closed = self._closed
        if pool_closed:
            self._discard(raw)
            return

        try:
            raw.rollback()
        except Exception:
            self._discard(raw)
            return

        with self._lock:
            if not self._closed and len(self._idle) < self._max_idle:
                self._idle.append(raw)
                return
        self._discard(raw)

    def close(self):
        """关闭池并断开所有空闲连接；已借出的连接在归还时断开。"""
        with self._lock:
            self._closed = True
            idle, self._idle = self._idle, []
        for raw in idle:
            self._discard(raw)

    def stats(self):
        """返回池运行状态，供测试与运维观察使用。"""
        with self._lock:
            return {
                "idle": len(self._idle),
                "max_idle": self._max_idle,
                "created": self._created,
                "reused": self._reused,
                "closed": self._closed,
            }

    @staticmethod
    def _is_alive(raw):
        try:
            if not raw.open:
                return False
            raw.ping()
            return True
        except Exception:
            return False

    @staticmethod
    def _discard(raw):
        try:
            raw.close()
        except Exception:
            pass
