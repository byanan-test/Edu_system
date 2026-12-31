"""API 请求分发管线：按路由表调用处理函数，并统一把异常映射为 JSON 响应。

本模块不依赖 HTTP 连接：只要对象实现了 ``get_session`` 与 ``send_json``
（真实的 WebRequestHandler，或单元测试中的轻量替身），就能用 ``dispatch_api``
处理一次 API 请求。
"""

import traceback

from pymysql.err import DataError, IntegrityError, OperationalError

from web.app_db import resolve_database
from web.routing import RequestContext, find_public_route, match_route
from web.web_helpers import friendly_db_error

_DB_ERROR_TYPES = (OperationalError, IntegrityError, DataError)


def map_exception(exc):
    """把处理过程中抛出的异常映射为 (HTTP 状态码, JSON 响应体)。"""
    if isinstance(exc, ValueError):
        return 400, {"error": str(exc)}

    if isinstance(exc, OperationalError):
        code = exc.args[0] if exc.args else None
        if code in (1045, 1044):
            return 401, {"error": "MySQL 用户名或密码错误，或该账号没有数据库访问权限。"}
        if code == 2003:
            return 503, {"error": "无法连接 MySQL 服务，请确认 MySQL 已启动。"}
        if code == 1644:
            message = exc.args[1] if len(exc.args) > 1 else "操作被业务规则拒绝。"
            return 400, {"error": message}
        if code in (3819, 4025):
            return 400, {"error": "数据不符合字段约束（如年龄、学分、成绩范围或状态取值），请检查后重试。"}
        # 其余数据库异常可能包含 SQL、表名或连接串等内部信息，不回显给客户端
        return 500, {"error": "数据库连接失败或数据库操作异常，请稍后重试。"}

    if isinstance(exc, IntegrityError):
        return 409, {"error": friendly_db_error(exc)}

    if isinstance(exc, DataError):
        return 400, {"error": friendly_db_error(exc)}

    # 未知异常的详细信息只写入服务端日志（见 dispatch_api），响应保持通用文案
    return 500, {"error": "服务器处理失败，请稍后重试。"}


def dispatch_api(handler, method, path, query=None):
    """处理一次 API 请求：建立上下文、按路由表调用处理函数并输出响应。

    ``handler`` 需提供 ``get_session()``（返回 ``(token, session)``，未登录时
    返回 ``(None, None)``）与 ``send_json(status, payload)``；路由对应的处理函数
    从 ``getattr(handler, route.handler)`` 取得，统一以 ``(ctx, **路径参数)`` 调用。
    """
    parts = tuple(part for part in path.split("/") if part)
    ctx = RequestContext(method, path, parts, query or {})
    try:
        _dispatch(handler, ctx)
    except Exception as exc:
        status, payload = map_exception(exc)
        if status == 500 and not isinstance(exc, _DB_ERROR_TYPES):
            traceback.print_exc()
        handler.send_json(status, payload)


def _dispatch(handler, ctx):
    """按路由表找到处理函数并调用；只有公开路由无需登录即可访问。"""
    route, params = find_public_route(ctx.method, ctx.path)
    if route is None:
        token, session = handler.get_session()
        if session is None:
            handler.send_json(401, {"error": "登录已失效或会话已过期，请重新登录。"})
            return
        ctx.attach_session(token, session, resolve_database(handler))
        route, params = match_route(ctx.method, ctx.path, ctx.role)
        if route is None:
            handler.send_json(404, {"error": "接口不存在。"})
            return
        if route.roles is not None and ctx.role not in route.roles:
            handler.send_json(403, {"error": route.forbidden})
            return
    getattr(handler, route.handler)(ctx, **params)
