# 学生教务管理系统（OOP / MySQL）

基于 Python + MySQL 的教务管理系统，提供 **Web 版**（标准库 HTTP 服务 + 原生前端），核心业务包括专业、班级、学生、课程、选课与成绩管理。

## 功能概览

- **数据看板**：专业/班级/学生/课程/选课数量、成绩概览、成绩分段分布、学期趋势折线图、学籍/选课状态与课程类型环形图、专业分布、热门课程。
- **专业管理**：专业编码、名称、院系、说明的增删改查。
- **班级管理**：按专业、年级筛选，分页与排序。
- **学生管理**：按专业、班级、学籍状态筛选，分页与排序；学籍状态校验。
- **课程管理**：按开课专业（含公共课）、课程类型筛选；专业课程与公共课区分；支持配置课程容量（人数上限 1-1000，默认 60）。
- **选课成绩**：专业匹配校验（本专业课 + 公共课）、仅“在读”学生可选课、总评自动计算（平时 30% + 考试 70%）、成绩录入后自动判定“已完成/不及格”；选课人数达到容量上限时拒绝新增/恢复选课；支持 CSV 批量导入选课成绩（先预校验、确认后写入，预校验阶段即检查学号/课程编号、专业匹配、重复选课与容量余量）。
- **学生自助选课与时间窗**：管理员在「选课设置」配置是否开放选课、选课学期与起止时间；开放期间学生可在「在线选课」查看本专业可选的课程、已选人数与余量并自助选课、退课（退课会把记录标记为“已退课”并保留历史，已录入成绩或非“已选课”状态不可退，重新选同一门课会恢复原记录并清空旧成绩）；后端强制校验时间窗、专业匹配、学籍状态、重复选课与课程容量。
- **学生成绩单**：按学生查看全部选课、总评、绩点（4.0 制）、已获学分、平均分与通过门数；支持打印成绩单（专用打印样式）与导出 CSV。
- **教师任课与成绩录入（v2.4）**：新增 `course_teachers`（课程、教师、学期）任课关系表与幂等迁移，初始化时可为已有教师与课程生成默认学期演示任课数据；管理员通过 `/api/course-teachers` 维护任课关系（查询、新增、删除）；教师端提供 `GET /api/my/teaching-courses`（本人任教课程，可按学期过滤）与 `GET /api/my/teaching-enrollments`（任教课程中属于授权班级的学生选课成绩），并通过 `PUT /api/my/teaching-enrollments/<id>/score` 保存平时/考试成绩（自动计算总评与状态）；保存时同时校验任课关系与授权班级范围，未任教或未授权班级返回 403；成绩支持锁定/解锁（`POST /api/enrollments/<id>/lock`、`POST /api/enrollments/<id>/unlock`，仅管理员），锁定后教师修改返回明确中文提示，管理员修改/删除锁定成绩也需先解锁。前端页签与联调安排在第 2 周迭代。
- **教学公告**：管理员可发布、修改、删除公告并设置面向对象（全体/教师/学生）、定向班级与置顶；教师可向已授权班级发布公告并维护自己发布的公告；学生按角色与所属班级查看公告，学生端在「教学公告」中阅读；数据看板展示最新公告。
- **操作审计日志**：自动记录登录/登录失败、退出、增删改、导入导出、密码修改与重置、班级授权、选课设置、模拟数据生成等操作，包含操作人、角色、模块、说明、结果与来源 IP；仅管理员可在「操作日志」中按操作类型/结果与日期范围筛选查询、导出 CSV，并清理指定天数之前的历史日志（7-3650 天）。
- **CSV 导入导出**：学生、课程、选课成绩支持 CSV 导入（先预校验预览、确认后写入）与导出，其他模块支持导出；导出遵循当前筛选/排序条件，导出单元格做公式注入转义后可放心用 Excel 打开。
- **账号权限**：应用级用户登录，角色分为管理员、教师、学生；支持账号启用/停用、最近登录时间、本人修改密码和管理员重置密码；教师可绑定教师档案并按授权班级管理学生与选课成绩；学生账号必须绑定唯一学生档案，登录后只能访问本人信息、自助选课、成绩单和公告；密码使用 PBKDF2-HMAC-SHA256 加盐哈希存储；会话 2 小时滑动过期。
- **安全加固**：系统登录与数据库登录分离，网页端只需应用账号，MySQL 凭据只留在服务端配置中；同一 IP + 账号连续登录失败 5 次锁定 5 分钟，同一来源 IP 在 5 分钟内累计失败 20 次也会被整体限流，被限流拒绝的请求同样写入审计日志（`login_blocked`）；统一输出 CSP、X-Frame-Options、X-Content-Type-Options 等安全响应头，CSP 已移除 `unsafe-inline`（启动脚本 `boot.js` 外置，动态样式通过 CSSOM 设置）；限制 JSON 请求体大小，防止异常大请求；服务端 500 错误不回显数据库/内部异常细节；内存会话表与登录限流器在多线程请求下加锁保护。
- **性能与运维**：数据库连接默认通过空闲连接池复用（`MYSQL_POOL_SIZE` 可调，默认 4，0 为关闭），避免每次查询重新握手认证；`enrollments(course_id, semester, status)` 复合索引（含幂等迁移）；访问日志附带请求耗时（毫秒）；支持 `SIGTERM` / `SIGINT` 优雅停机并关闭连接池；管理员仍使用默认密码时启动会给出安全提示。
- **Web 体验**：深色 / 浅色主题切换（本地记忆）、移动端响应式布局、操作 Toast 轻提示、搜索/筛选防抖、SVG 图表与导入预览弹窗。

## 快速开始

### 环境要求

- Python 3.10+
- MySQL 8.x
- 安装依赖：

```bash
pip install -r requirements.txt
```

### Web 版

双击 `启动Web版.bat`，或执行：

```bash
python web/web_app.py
```

服务启动时会按配置连接并初始化本机 MySQL（首次运行会在启动终端提示输入 MySQL 密码，也可用环境变量或 `db_secret.json` 预先配置，见下方「系统登录与数据库登录分离」）。启动完成后浏览器会自动打开 `http://127.0.0.1:8000`，登录页只填写应用账号（首次初始化会自动创建默认管理员）：
   - 账号：`admin`
   - 密码：`admin123`

> 首次登录后建议点击右上角「修改密码」更换默认密码。管理员可先在「教师管理」维护教师档案并完成班级授权，再通过「开通账号」或「用户管理」创建教师账号；学生账号可在用户表单关联学生档案，也可在「学生管理」中点击「开通账号」。一个教师或学生档案最多绑定一个登录账号。管理员可停用账号或重置他人密码（在用户编辑表单中填写新密码同样生效），重置、改密和停用会使该账号已有会话失效。

### 系统登录与数据库登录分离

系统把两层登录拆开，网页端不再输入或传输任何 MySQL 凭据：

| 层次 | 谁在用 | 凭据存在哪里 |
| --- | --- | --- |
| 应用账号登录（`users` 表，管理员/教师/学生） | 浏览器里的使用者 | 密码以 PBKDF2-HMAC-SHA256 加盐哈希存于 `users` 表；登录成功后只保存内存会话（用户信息 + 过期时间） |
| 数据库登录（MySQL 账号） | Web 服务进程与命令行脚本 | 只在服务端：优先读环境变量，其次读项目根目录的 `db_secret.json`（已忽略提交），都没有时在启动终端提示输入 |

启动时的读取顺序：`MYSQL_HOST` / `MYSQL_PORT` / `MYSQL_USER` / `MYSQL_PASSWORD` / `MYSQL_CHARSET` / `MYSQL_DATABASE` 环境变量 > `db_secret.json` > 默认值（`root@localhost:3306`，空密码）。服务启动即连接并初始化数据库，此后所有请求共用这个服务端数据库管理器（默认通过空闲连接池复用连接，池大小由 `MYSQL_POOL_SIZE` 控制，默认 4）；`POST /api/login` 只校验应用账号与密码，会话、请求上下文和前端代码都不保存数据库密码。

推荐给应用单独建一个最小权限的 MySQL 账号（在 Workbench 用 root 执行一次）：

```sql
CREATE DATABASE IF NOT EXISTS student_cms
  DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'cms_app'@'localhost' IDENTIFIED BY '换成你的强密码';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, DROP, INDEX, REFERENCES, TRIGGER
  ON student_cms.* TO 'cms_app'@'localhost';
```

然后把账号写进项目根目录的 `db_secret.json`（已在 `.gitignore` 中，不会提交）：

```json
{
  "user": "cms_app",
  "password": "换成你的强密码"
}
```

也可以只用环境变量（适合临时切换或 CI）：

```powershell
$env:MYSQL_USER="cms_app"; $env:MYSQL_PASSWORD="你的密码"; python web/web_app.py
```

- `db_secret.json` 与 `MYSQL_PASSWORD` 只被服务端进程读取；公开接口 `/api/config` 仅返回主机、端口、用户名与库名，不返回密码；
- 命令行脚本（`init_db.py`、`seed_mock_data.py`、`seed_courses.py`）同样按这套配置取密码，未配置时再在终端提示输入；
- `CMS_TEST_MYSQL_PASSWORD` 仅用于可选的 MySQL 集成测试，与应用运行凭据互相独立。

### 模拟数据

方式一：以管理员登录 Web 端，在「数据看板」点击 **生成模拟数据**，会自动生成 100 名模拟学生（学号 `MOCK2026001` ~ `MOCK2026100`），为缺少班级的专业创建模拟班级，并按学生专业生成公共课 + 专业课的选课与成绩记录。看板同时提供 **清除模拟数据** 按钮（`POST /api/mock/clean`），可一键删除模拟学生、其选课记录与种子创建的空模拟班级，删除前自动备份到 `backups/`，已绑定登录账号的模拟学生会被跳过。

方式二：双击 `启动模拟数据.bat`，或执行：

```bash
python seed_mock_data.py
```

按提示输入 MySQL 密码即可。脚本可重复执行，已存在的模拟学生和选课记录会自动复用/跳过。

方式三：清理模拟数据。执行以下命令删除全部 `MOCK2026xxx` 模拟学生及其选课记录，并移除种子脚本创建且清理后已无学生的模拟班级；已绑定登录账号的模拟学生会被跳过。删除前会自动把待删除记录备份到 `backups/mock_cleanup_<时间戳>.json`：

```bash
python seed_mock_data.py --clean
```

### 单元测试

```bash
python -m unittest discover -s tests -v
```

默认测试不依赖真实 MySQL，覆盖核心逻辑单元测试、路由表与 API 分发管线单元测试、静态资源版本号与缓存策略测试以及 HTTP 层冒烟测试：成绩计算与状态判定、密码哈希、成绩单绩点、分页筛选排序、统计聚合、CSV 导入导出与成绩单/审计导出辅助、CSV 公式注入转义、选课成绩导入预校验与容量占用、教师任课关系 DAO 与默认任课数据生成、教师任教课程/学生成绩范围、成绩保存的任课关系与授权班级越权 403、成绩锁定与解锁提示、教学公告校验与班级可见范围、审计日志标签与截断、登录限流（账号 + IP 维度、429 审计）、登录接口不接收数据库凭据、服务端数据库配置加载（环境变量优先于 db_secret.json）、共享数据库实例注入、选课时间窗、安全响应头与 CSP（不含 `unsafe-inline`）、内存会话生命周期（仅保存用户与过期时间；创建/滑动过期/按用户失效/资料刷新/多线程并发）、用户编辑改密后会话失效、学生退课保留记录、路由表匹配与角色过滤、HTTP 请求体校验、角色权限（管理员接口限制、教师授权范围、学生接口边界）、异常到状态码映射、站点图标输出与强缓存、静态资源强缓存与版本失效、数据库连接池（复用 / 失效重连 / 归还回滚 / 池上限 / 并发 / 配置开关）、优雅停机与端口解析、访问日志耗时、选课复合索引幂等迁移、默认管理员密码检测等。

查看测试覆盖率（需先安装 `requirements-dev.txt` 中的 coverage）：

```bash
python -m coverage run -m unittest discover -s tests
python -m coverage report -m
```

### 可选 MySQL 集成测试

集成测试会创建临时数据库 `student_cms_test_<进程号>`，测试结束后自动删除，不会触碰业务库 `student_cms`。未设置密码环境变量时自动跳过：

```powershell
$env:CMS_TEST_MYSQL_PASSWORD="你的MySQL密码"
python -m unittest tests.test_mysql_integration -v
```

覆盖建表脚本、公告 CRUD（含定向班级）、审计日志读写查询与清理、选课设置读写、课程容量与选课唯一约束等真实 MySQL 行为。

### 代码检查（ruff）

```bash
pip install -r requirements-dev.txt
python -m ruff check .
```

项目根目录 `pyproject.toml` 已配置 ruff 规则（`E`/`F`/`W`，行宽 120），当前代码检查全部通过。

## 角色权限

| 角色 | 权限 |
| --- | --- |
| 管理员 `admin` | 全部业务增删改查、导入导出、数据看板、成绩单打印/导出、教师档案、班级授权、课程任课教师维护（`/api/course-teachers`）、成绩锁定/解锁（`/api/enrollments/<id>/lock|unlock`）、教学公告管理（含定向班级）、操作日志查询/导出/清理、选课时间窗设置和用户管理 |
| 教师 `teacher` | 仅可查看授权班级，并维护授权班级学生及其选课成绩；教师端通过 `/api/my/teaching-courses`、`/api/my/teaching-enrollments`、`PUT /api/my/teaching-enrollments/<id>/score` 查看本人任教课程并录入成绩，任课关系决定可教课程、授权班级决定可管学生（两者取交集），未任教或未授权班级返回 403，锁定成绩不可修改；通用选课成绩写入同样校验任课关系与锁定状态；可查询课程等基础数据、授权学生成绩单（打印/导出）和面向教师的公告；可向已授权班级发布公告并修改/删除自己发布的公告，不能管理专业、班级、课程、教师、任课关系、成绩锁定、用户、选课设置、全校统计和批量导入 |
| 学生 `student` | 仅可访问 `/api/my/profile`、`/api/my/enrollments`、`/api/my/transcript`（含导出）、`/api/my/available-courses`、`/api/my/enrollment-window`、面向学生的公告和本人学生端页面；在管理员开放的选课时间窗内可自助选课/退课；不能访问全局学生、课程、选课、统计、用户和批量导入导出接口 |

所有登录用户均可通过右上角「修改密码」验证原密码后更新本人密码；管理员可在「用户管理」中重置其他账号密码、启用或停用账号，但不能停用当前登录账号，也不能移除最后一个启用状态的管理员。

学生账号的 `student_id`、教师账号的 `teacher_id` 以及教师授权班级均由后端会话和数据库读取，不接受前端请求参数指定。学生列表、选课列表、下拉选项、导出、成绩单和写操作都会在后端校验班级范围；前端隐藏入口仅用于交互体验。

## CSV 导入导出说明

### 学生导入表头

必需字段：`name, gender, age, phone, major_code`

可选字段：`student_no, status, class_no, description`

### 课程导入表头

必需字段：`course_no, course_name, credit, class_hours`

可选字段：`course_type, major_code, description, capacity`（容量默认 60）

### 选课成绩导入表头

必需字段：`student_no, course_no, semester`

可选字段：`usual_score, exam_score, status`（`status` 默认“已选课”；填写平时/考试成绩后自动计算总评并判定“已完成/不及格”）

支持中文表头别名（如 `姓名`、`专业编码`、`课程名称`、`学号`、`课程编号`、`学期`、`平时成绩`、`考试成绩` 等）。选择文件后会先执行 `dry_run` 预校验并在弹窗中展示可导入/异常行，确认后才会真正写入数据库；导入按行校验（学号/课程编号是否存在、专业是否匹配、学籍状态、重复选课与课程容量余量），返回成功数量与失败行明细。

导出文件为 UTF-8（带 BOM），可直接用 Excel 打开，也可修改后重新导入；对以 `=`、`+`、`-`、`@` 等公式前缀开头的文本单元格会自动加单引号转义，防止 CSV 公式注入。成绩单与操作日志同样支持 CSV 导出。

## 项目结构

| 路径 | 说明 |
| --- | --- |
| **入口与启动** | |
| `迭代计划.md` | 双周迭代计划（v2.4–v2.7，每 2 周验收一次）与进度跟踪 |
| `init_db.py` / `init_db.sql` | 数据库初始化入口与建库脚本（表结构、触发器、默认数据） |
| `seed_courses.py` / `seed_mock_data.py` | 课程种子数据、100 名模拟学生/选课成绩生成与 `--clean` 清理脚本 |
| `启动Web版.bat` / `启动模拟数据.bat` / `备份数据库.bat` | 一键启动与备份脚本 |
| **基础设施** | |
| `db_config.py` | MySQL 连接参数加载：环境变量 > 本地 `db_secret.json` > 默认值（主机、端口、用户、密码、库名） |
| `db_pool.py` | 空闲连接池与池化连接代理：复用连接、借出前 ping、归还前回滚未提交事务、`MYSQL_POOL_SIZE` 可关闭 |
| `database.py` | 连接管理（默认走连接池）、初始化与旧版表结构增量迁移 |
| `password_utils.py` | 密码哈希与校验（PBKDF2） |
| `csv_transfer.py` | CSV 表头别名、导出数据构建（含公式注入转义）、学生/课程/选课成绩导入参数转换 |
| **models/** | 领域实体模型 |
| `models/students.py` | 学生实体类 |
| `models/classes.py`、`models/course.py`、`models/major.py`、`models/enrollment.py` | 班级、课程、专业、选课成绩实体 |
| `models/teacher.py`、`models/course_teacher.py`、`models/user.py`、`models/announcement.py`、`models/audit_log.py` | 教师、教师任课关系、系统用户、教学公告、操作审计日志实体 |
| `models/enrollment_window.py` | 选课时间窗校验与开放状态计算（纯函数，供 DAO 与 Web 层共用） |
| **dao/** | 数据访问对象 |
| `dao/dao_utils.py` | DAO 分页、筛选、排序公共查询逻辑 |
| `dao/*_dao.py` | 各业务模块数据访问对象（学生、班级、课程、专业、选课、教师、任课关系、用户、公告、审计） |
| `dao/stats_dao.py`、`dao/transcript_dao.py`、`dao/settings_dao.py` | 数据看板统计、成绩单聚合与绩点、系统设置读写 |
| **web/** | Web 层（后端 + 前端静态资源） |
| `web/web_app.py` | 静态页面响应、按路由表分发请求、异常到 HTTP 状态码映射与服务启动入口；API 分发核心委托 `web.dispatch` |
| `web/routing.py` | 显式路由表：接口的 HTTP 方法、路径模板、处理函数与角色策略；请求上下文 `RequestContext` |
| `web/dispatch.py` | 可复用的 API 分发管线：会话校验、路由匹配、角色校验、处理函数调用与异常响应映射 |
| `web/handlers/` | 接口 Mixin：`auth`（登录/退出/改密）、`system`（公开配置）、`student`（学生端）、`teaching`（任课关系维护/教师任教课程与成绩录入/成绩锁定）、`users`、`announcements`、`transfer`（导入导出/审计）、`resources`（看板/成绩单/选课设置/通用 CRUD）、`base`（响应/会话/审计基础设施） |
| `web/app_db.py` | 进程级数据库运行时：启动时按服务端配置建立并初始化共享 `DatabaseManager`，请求上下文由此取连接 |
| `web/sessions.py` | 内存会话表：仅保存登录用户与过期时间；创建、滑动过期、按用户失效与资料刷新 |
| `web/permissions.py` | 教师授权班级范围查询 |
| `web/validators.py` | 账号构建校验、专业引用校验与选课约束校验 |
| `web/constants.py` | 资源到 DAO 的映射、中文标签与教师可写资源集合 |
| `web/web_helpers.py` | Web 层参数解析、实体构建、公告校验与序列化公共辅助 |
| `web/web_security.py` | 登录失败限流、安全响应头与请求体大小限制 |
| `web/static_assets.py` | 静态资源版本号计算与缓存策略：HTML 注入资源内容哈希，带版本号的启动脚本/CSS/JS/图标长期强缓存 |
| `web/index.html`、`web/boot.js`、`web/app.js`、`web/styles.css`、`web/favicon.ico` | 前端页面、启动脚本（主题初始化与本地文件跳转，外置以满足 CSP）、主脚本、样式与站点图标（ICO，含 16/32/48/64/128/256 六种尺寸） |
| **tests/** | 测试 |
| `tests/test_core.py` | 核心逻辑单元测试（不依赖 MySQL） |
| `tests/test_routing.py` | 路由表单元测试（路径模板、角色过滤、请求上下文） |
| `tests/test_dispatch.py` | API 分发管线单元测试（轻量替身处理器、异常映射、角色拒绝） |
| `tests/test_static_assets.py` | 静态资源版本号与缓存策略单元测试 |
| `tests/test_http.py` | HTTP 层冒烟测试（临时端口、安全响应头、缓存策略、参数校验、角色策略） |
| `tests/test_optimizations.py` | 本轮优化项单元测试（连接池、IP 限流与 429 审计、优雅停机、端口解析、日志耗时、索引迁移、无内联脚本） |
| `tests/test_mysql_integration.py` | 可选 MySQL 集成测试（临时测试库） |
| **配置** | |
| `pyproject.toml` / `requirements-dev.txt` | ruff 代码检查配置与开发依赖 |
