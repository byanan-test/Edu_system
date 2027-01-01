"""Web API 显式路由表。

集中声明每个接口的 HTTP 方法、路径模板、处理函数与访问策略，
WebRequestHandler 只负责按表匹配、建立请求上下文并调用处理函数。

匹配规则：
1. 路由按声明顺序匹配，先命中者生效；
2. 路径模板中 ``<name>`` 匹配单个路径段并作为关键字参数传给处理函数，
   ``<name?>`` 匹配单个路径段但允许为空，末尾 ``**`` 匹配剩余任意层路径；
3. ``public`` 路由无需登录；其余路由必须携带有效会话；
4. ``roles`` 在命中后校验，当前角色不在其中时返回 403 与 ``forbidden`` 文案；
5. ``only_for_roles`` 只让指定角色参与匹配，其他角色跳过该路由继续往下匹配，
   用于学生专用接口；学生段末尾的兜底路由负责把未列出的学生请求统一返回 403。
"""

import re
from dataclasses import dataclass, field
from typing import Optional, Pattern, Tuple, Union

from web.permissions import get_teacher_class_ids

ADMIN_ONLY = ("admin",)
STUDENT_ONLY = ("student",)
TEACHER_ONLY = ("teacher",)

_PARAM_SEGMENT = re.compile(r"^<([A-Za-z_][A-Za-z0-9_]*)(\?)?>$")


def _compile_pattern(pattern):
    """把路径模板编译为正则表达式。"""
    segments = [segment for segment in pattern.strip("/").split("/") if segment]
    pieces = []
    last_index = len(segments) - 1
    for index, segment in enumerate(segments):
        if segment == "**":
            if index != last_index:
                raise ValueError(f"通配符 ** 只能出现在路径末尾：{pattern}")
            pieces.append("(?:/.*)?")
            continue
        param = _PARAM_SEGMENT.match(segment)
        if param is not None:
            name, optional = param.group(1), param.group(2)
            pieces.append(f"/(?P<{name}>{'[^/]*' if optional else '[^/]+'})")
        else:
            pieces.append("/" + re.escape(segment))
    return re.compile("^" + "".join(pieces) + "$")


class RequestContext:
    """一次 API 请求的上下文：请求信息，以及鉴权通过后的数据库连接与当前用户。"""

    def __init__(self, method, path, parts, query):
        self.method = method
        self.path = path
        self.parts = parts
        self.query = query
        self.db = None
        self.token = None
        self.user = None
        self.role = None
        self._teacher_class_ids = None
        self._teacher_scope_loaded = False

    def attach_session(self, token, session, db=None):
        """绑定已校验的会话信息与本次请求使用的数据库。"""
        self.token = token
        self.db = db
        self.user = session["user"]
        self.role = self.user.get("role")

    @property
    def teacher_class_ids(self):
        """当前教师账号的授权班级；非教师为 None，未绑定教师档案或未授权为 []。

        首次访问时才查询数据库，避免与学生、公告等不需要班级范围的接口产生额外开销。
        """
        if not self._teacher_scope_loaded:
            self._teacher_class_ids = get_teacher_class_ids(self.db, self.user or {})
            self._teacher_scope_loaded = True
        return self._teacher_class_ids


@dataclass(frozen=True)
class Route:
    """一条 API 路由声明。"""

    methods: Union[str, Tuple[str, ...]]
    pattern: str
    handler: str
    public: bool = False
    roles: Optional[Tuple[str, ...]] = None
    only_for_roles: Optional[Tuple[str, ...]] = None
    forbidden: str = "当前账号无权访问该接口。"
    _methods: Tuple[str, ...] = field(init=False, repr=False, compare=False)
    _regex: Pattern[str] = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        methods = (self.methods,) if isinstance(self.methods, str) else tuple(self.methods)
        object.__setattr__(self, "_methods", methods)
        object.__setattr__(self, "_regex", _compile_pattern(self.pattern))

    def accepts(self, method):
        """判断路由是否接受该 HTTP 方法；``*`` 表示任意方法。"""
        return "*" in self._methods or method in self._methods

    def match(self, path):
        """匹配路径，返回路径参数；不匹配返回 None。"""
        matched = self._regex.match(path)
        return matched.groupdict() if matched else None


ROUTES: Tuple[Route, ...] = (
    # ---- 公开接口：无需登录 ----
    Route("POST", "/api/login", "api_login", public=True),
    Route("GET", "/api/config", "api_config", public=True),
    Route("GET", "/api/health", "api_health", public=True),
    # ---- 登录后通用接口：任意已登录角色 ----
    Route("POST", "/api/logout", "api_logout"),
    Route("GET", "/api/me", "api_me"),
    Route("POST", "/api/my/password", "api_change_password"),
    # ---- 教学公告：所有角色可读，写操作仅管理员/教师（由处理函数校验）----
    Route("*", "/api/announcements/**", "api_announcements"),
    # ---- 教师任课与成绩录入：仅教师角色 ----
    Route(
        "GET",
        "/api/my/teaching-courses",
        "api_my_teaching_courses",
        roles=TEACHER_ONLY,
        forbidden="只有教师账号可以查看本人任教课程。",
    ),
    Route(
        "GET",
        "/api/my/teaching-enrollments",
        "api_my_teaching_enrollments",
        roles=TEACHER_ONLY,
        forbidden="只有教师账号可以查看任教课程的学生成绩。",
    ),
    Route(
        "PUT",
        "/api/my/teaching-enrollments/<enrollment_id>/score",
        "api_my_teaching_score_save",
        roles=TEACHER_ONLY,
        forbidden="只有教师账号可以录入任教课程的成绩。",
    ),
    # ---- 学生专用接口：仅学生角色参与匹配，其他角色继续匹配后续路由 ----
    Route("GET", "/api/my/profile", "api_my_profile", only_for_roles=STUDENT_ONLY),
    Route("GET", "/api/my/enrollments", "api_my_enrollments", only_for_roles=STUDENT_ONLY),
    Route("POST", "/api/my/enrollments", "api_my_enrollment_create", only_for_roles=STUDENT_ONLY),
    Route(
        "DELETE",
        "/api/my/enrollments/<enrollment_id>/**",
        "api_my_enrollment_drop",
        only_for_roles=STUDENT_ONLY,
    ),
    Route("GET", "/api/my/transcript", "api_my_transcript", only_for_roles=STUDENT_ONLY),
    Route(
        "GET",
        "/api/my/transcript/export",
        "api_my_transcript_export",
        only_for_roles=STUDENT_ONLY,
    ),
    Route("GET", "/api/my/enrollment-window", "api_my_enrollment_window", only_for_roles=STUDENT_ONLY),
    Route("GET", "/api/my/available-courses", "api_my_available_courses", only_for_roles=STUDENT_ONLY),
    # 学生账号访问未列出的接口一律 403
    Route("*", "/api/**", "api_student_denied", only_for_roles=STUDENT_ONLY),
    # ---- 管理员接口 ----
    Route(
        "POST",
        "/api/mock/seed",
        "api_mock_seed",
        roles=ADMIN_ONLY,
        forbidden="只有管理员可以生成模拟数据。",
    ),
    Route(
        "POST",
        "/api/mock/clean",
        "api_mock_clean",
        roles=ADMIN_ONLY,
        forbidden="只有管理员可以清除模拟数据。",
    ),
    Route(
        "*",
        "/api/users/**",
        "api_users",
        roles=ADMIN_ONLY,
        forbidden="只有管理员可以管理用户账号。",
    ),
    # 操作日志要求先按方法返回 405、再校验管理员角色，顺序由处理函数保证
    Route("*", "/api/audit-logs/**", "api_audit_logs"),
    Route(
        "*",
        "/api/enrollment-settings/**",
        "api_enrollment_settings",
        roles=ADMIN_ONLY,
        forbidden="只有管理员可以配置选课时间窗。",
    ),
    Route(
        "*",
        "/api/teachers/<teacher_id>/classes/**",
        "api_teacher_classes",
        roles=ADMIN_ONLY,
        forbidden="只有管理员可以分配教师班级。",
    ),
    Route(
        "*",
        "/api/course-teachers/**",
        "api_course_teachers",
        roles=ADMIN_ONLY,
        forbidden="只有管理员可以维护课程任课教师。",
    ),
    Route(
        "POST",
        "/api/enrollments/<enrollment_id>/lock",
        "api_enrollment_lock",
        roles=ADMIN_ONLY,
        forbidden="只有管理员可以锁定或解锁成绩。",
    ),
    Route(
        "POST",
        "/api/enrollments/<enrollment_id>/unlock",
        "api_enrollment_unlock",
        roles=ADMIN_ONLY,
        forbidden="只有管理员可以锁定或解锁成绩。",
    ),
    Route(
        "POST",
        "/api/import/<resource?>/**",
        "api_import",
        roles=ADMIN_ONLY,
        forbidden="只有管理员可以批量导入数据。",
    ),
    # ---- 查询与导出 ----
    Route("GET", "/api/export/<resource?>/**", "api_export"),
    Route(
        "GET",
        "/api/stats",
        "api_stats",
        roles=ADMIN_ONLY,
        forbidden="教师账号暂不开放全校统计概览。",
    ),
    Route("GET", "/api/transcript", "api_transcript"),
    Route("GET", "/api/transcript/export", "api_transcript_export"),
    # ---- 兜底：/api/<资源>[/<编号>] 通用 CRUD 与 options ----
    # 教师可写范围、只读角色等写入限制由处理函数按资源与角色校验
    Route("*", "/api/**", "api_resource_crud"),
)


def find_public_route(method, path):
    """匹配无需登录的公开路由，返回 (route, 路径参数)；未命中返回 (None, None)。"""
    for route in ROUTES:
        if not route.public or not route.accepts(method):
            continue
        params = route.match(path)
        if params is not None:
            return route, params
    return None, None


def match_route(method, path, role):
    """按声明顺序匹配已登录请求的非公开路由，返回 (route, 路径参数)；未命中返回 (None, None)。"""
    for route in ROUTES:
        if route.public or not route.accepts(method):
            continue
        if route.only_for_roles is not None and role not in route.only_for_roles:
            continue
        params = route.match(path)
        if params is not None:
            return route, params
    return None, None
