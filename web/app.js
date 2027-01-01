/* 教务管理系统 Web Demo 前端逻辑：原生 JavaScript，无外部 CDN 依赖。 */

const RESOURCE_LABELS = {
  majors: "专业",
  classes: "班级",
  students: "学生",
  teachers: "教师",
  courses: "课程",
  enrollments: "选课成绩",
  announcements: "教学公告",
  users: "用户账号",
};

const MODULES = {
  stats: {
    title: "数据看板",
    dashboard: true,
    adminOnly: true,
  },

  announcements: {
    title: "教学公告",
    filters: [
      {
        name: "target_role", label: "面向对象", type: "select",
        options: [
          { value: "all", label: "全体" },
          { value: "teacher", label: "教师" },
          { value: "student", label: "学生" },
        ],
        emptyLabel: "全部对象",
      },
      {
        name: "pinned", label: "置顶", type: "select",
        options: [
          { value: "1", label: "已置顶" },
          { value: "0", label: "未置顶" },
        ],
        emptyLabel: "全部",
      },
    ],
    fields: [
      {
        name: "title", label: "公告标题", required: true,
        placeholder: "如 期末考试安排",
      },
      {
        name: "target_role", label: "面向对象", type: "select", required: true,
        options: [
          { value: "all", label: "全体用户" },
          { value: "teacher", label: "教师" },
          { value: "student", label: "学生" },
        ],
        default: "all",
      },
      {
        name: "target_class_id", label: "定向班级", type: "select",
        optionSource: "classes", allowEmpty: true,
        emptyLabel: "不限定班级（按面向对象）",
      },
      {
        name: "pinned", label: "是否置顶", type: "select",
        options: [
          { value: "0", label: "不置顶" },
          { value: "1", label: "置顶" },
        ],
        default: "0",
      },
      {
        name: "content", label: "公告内容", type: "textarea", required: true,
        placeholder: "请输入公告正文", fullWidth: true,
      },
    ],
    columns: [
      { key: "id", title: "编号", width: 70, sortKey: "id" },
      { key: "title", title: "标题", wrap: true, sortKey: "title" },
      {
        key: "target_role", title: "面向对象", width: 100, sortKey: "target_role",
        format: row => row.target_label || row.target_role,
      },
      {
        key: "target_class_id", title: "定向班级", width: 120,
        format: row => row.class_name || (row.target_class_id ? `编号 ${row.target_class_id}` : "不限"),
      },
      {
        key: "pinned", title: "置顶", width: 80, sortKey: "pinned",
        format: row => (row.pinned ? "置顶" : "普通"),
      },
      { key: "publisher_name", title: "发布人", width: 120 },
      {
        key: "created_at", title: "发布时间", width: 170, sortKey: "created_at",
        format: row => formatDateTime(row.created_at),
      },
      { key: "content", title: "内容", wrap: true },
    ],
  },

  "enrollment-settings": {
    title: "选课设置",
    adminOnly: true,
    custom: "enrollment-settings",
  },

  "audit-logs": {
    title: "操作日志",
    adminOnly: true,
    readonly: true,
    exportable: true,
    filters: [
      {
        name: "action", label: "操作类型", type: "select",
        options: [
          { value: "login", label: "登录" },
          { value: "login_failed", label: "登录失败" },
          { value: "logout", label: "退出登录" },
          { value: "create", label: "新增" },
          { value: "update", label: "修改" },
          { value: "delete", label: "删除" },
          { value: "import", label: "导入" },
          { value: "export", label: "导出" },
          { value: "password", label: "修改密码" },
          { value: "reset_password", label: "重置密码" },
          { value: "assign_classes", label: "班级授权" },
          { value: "seed", label: "生成模拟数据" },
          { value: "clean", label: "清除模拟数据" },
        ],
        emptyLabel: "全部操作",
      },
      {
        name: "status", label: "结果", type: "select",
        options: [
          { value: "success", label: "成功" },
          { value: "failed", label: "失败" },
        ],
        emptyLabel: "全部结果",
      },
      { name: "start_date", label: "开始日期", type: "date" },
      { name: "end_date", label: "结束日期", type: "date" },
    ],
    fields: [],
    columns: [
      { key: "id", title: "编号", width: 80, sortKey: "id" },
      {
        key: "created_at", title: "时间", width: 170, sortKey: "created_at",
        format: row => formatDateTime(row.created_at),
      },
      {
        key: "username", title: "操作人", width: 120, sortKey: "username",
        format: row => row.username || "—",
      },
      { key: "role_label", title: "角色", width: 80 },
      {
        key: "action", title: "操作", width: 100, sortKey: "action",
        format: row => row.action_label || row.action,
      },
      {
        key: "resource", title: "模块", width: 100,
        format: row => row.resource_label || RESOURCE_LABELS[row.resource] || row.resource || "—",
      },
      { key: "resource_id", title: "记录编号", width: 90 },
      { key: "detail", title: "说明", wrap: true },
      {
        key: "status", title: "结果", width: 80, sortKey: "status",
        format: row => row.status_label || row.status,
      },
      { key: "ip", title: "来源 IP", width: 120 },
    ],
  },

  transcript: {
    title: "成绩单",
    custom: "transcript",
  },

  users: {
    title: "用户管理",
    adminOnly: true,
    filters: [
      {
        name: "role", label: "角色", type: "select", emptyLabel: "全部角色",
        options: [
          { value: "admin", label: "管理员" },
          { value: "teacher", label: "教师" },
          { value: "student", label: "学生" },
        ],
      },
      {
        name: "status", label: "状态", type: "select", emptyLabel: "全部状态",
        options: [
          { value: "active", label: "启用" },
          { value: "disabled", label: "停用" },
        ],
      },
    ],
    fields: [
      { name: "username", label: "登录账号", required: true, placeholder: "如 teacher01" },
      { name: "display_name", label: "显示名称", placeholder: "如 张老师" },
      {
        name: "role", label: "角色", type: "select", required: true,
        options: [
          { value: "admin", label: "管理员" },
          { value: "teacher", label: "教师" },
          { value: "student", label: "学生" },
        ],
        default: "teacher",
      },
      {
        name: "status", label: "账号状态", type: "select", required: true,
        options: [
          { value: "active", label: "启用" },
          { value: "disabled", label: "停用" },
        ],
        default: "active",
      },
      {
        name: "student_id", label: "关联学生档案", type: "select",
        optionSource: "students", allowEmpty: true,
        emptyLabel: "请选择学生（学生角色必填）",
        showWhenRole: "student",
      },
      {
        name: "teacher_id", label: "关联教师档案", type: "select",
        optionSource: "teachers", allowEmpty: true,
        emptyLabel: "请选择教师档案（教师角色建议绑定）",
        showWhenRole: "teacher",
      },
      {
        name: "password", label: "登录密码", type: "password",
        placeholder: "新增必填（至少 6 位）；编辑留空表示不修改",
      },
    ],
    columns: [
      { key: "id", title: "编号", width: 70, sortKey: "id" },
      { key: "username", title: "登录账号", width: 160, sortKey: "username" },
      { key: "display_name", title: "显示名称", wrap: true, sortKey: "display_name" },
      {
        key: "role", title: "角色", width: 100, sortKey: "role",
        format: row => row.role_label || row.role,
      },
      {
        key: "status", title: "状态", width: 90, sortKey: "status",
        format: row => row.status_label || (row.status === "disabled" ? "停用" : "启用"),
      },
      {
        key: "last_login_at", title: "最近登录", width: 170, sortKey: "last_login_at",
        format: row => formatDateTime(row.last_login_at),
      },
      {
        key: "binding", title: "绑定档案", wrap: true,
        format: row => {
          if (row.role === "student") {
            return row.student_name
              ? `学生：${row.student_name}（${row.student_no || row.student_id}）`
              : "未绑定学生";
          }
          if (row.role === "teacher") {
            return row.teacher_name
              ? `教师：${row.teacher_name}（${row.teacher_no || row.teacher_id}）`
              : "未绑定教师";
          }
          return "—";
        },
      },
    ],
  },

  majors: {
    title: "专业管理",
    exportable: true,
    fields: [
      { name: "major_code", label: "专业编码", required: true, placeholder: "如 CS" },
      { name: "major_name", label: "专业名称", required: true },
      { name: "department", label: "所属院系" },
      { name: "description", label: "专业说明", default: "无" },
    ],
    columns: [
      { key: "id", title: "编号", width: 70, sortKey: "id" },
      { key: "major_code", title: "专业编码", width: 120, sortKey: "major_code" },
      { key: "major_name", title: "专业名称", wrap: true, sortKey: "major_name" },
      { key: "department", title: "所属院系", wrap: true, sortKey: "department" },
      { key: "description", title: "专业说明", wrap: true },
    ],
  },

  classes: {
    title: "班级管理",
    exportable: true,
    filters: [
      {
        name: "major_id", label: "专业", type: "select",
        optionSource: "majors", emptyLabel: "全部专业",
      },
      { name: "grade", label: "年级", type: "text", placeholder: "如 2026级" },
    ],
    fields: [
      { name: "class_no", label: "班级编号", required: true },
      { name: "class_name", label: "班级名称", required: true },
      { name: "grade", label: "年级", required: true, placeholder: "如 2026级" },
      {
        name: "major_id", label: "专业", type: "select",
        optionSource: "majors", required: true,
        allowEmpty: true, emptyLabel: "请选择专业",
      },
      { name: "head_teacher", label: "班主任" },
    ],
    columns: [
      { key: "id", title: "编号", width: 70, sortKey: "id" },
      { key: "class_no", title: "班级编号", width: 140, sortKey: "class_no" },
      { key: "class_name", title: "班级名称", wrap: true, sortKey: "class_name" },
      { key: "grade", title: "年级", width: 110, sortKey: "grade" },
      { key: "major_name", title: "专业", wrap: true, sortKey: "major" },
      { key: "head_teacher", title: "班主任", width: 120, sortKey: "head_teacher" },
    ],
  },

  students: {
    title: "学生管理",
    exportable: true,
    importable: true,
    filters: [
      {
        name: "major_id", label: "专业", type: "select",
        optionSource: "majors", emptyLabel: "全部专业",
      },
      {
        name: "class_id", label: "班级", type: "select",
        optionSource: "classes", emptyLabel: "全部班级",
      },
      {
        name: "status", label: "学籍状态", type: "select",
        options: ["在读", "休学", "毕业", "退学"], emptyLabel: "全部状态",
      },
    ],
    fields: [
      { name: "student_no", label: "学号" },
      { name: "name", label: "姓名", required: true },
      {
        name: "gender", label: "性别", type: "select", required: true,
        options: ["男", "女", "其他"], allowEmpty: true, emptyLabel: "请选择",
      },
      { name: "age", label: "年龄", type: "number", required: true },
      { name: "phone", label: "联系方式", required: true },
      {
        name: "status", label: "学籍状态", type: "select",
        options: ["在读", "休学", "毕业", "退学"], default: "在读",
      },
      {
        name: "class_id", label: "所属班级", type: "select",
        optionSource: "classes", allowEmpty: true, emptyLabel: "未分配",
      },
      {
        name: "major_id", label: "专业", type: "select",
        optionSource: "majors", required: true,
        allowEmpty: true, emptyLabel: "请选择专业",
      },
      { name: "description", label: "描述", default: "无" },
    ],
    columns: [
      { key: "id", title: "编号", width: 70, sortKey: "id" },
      { key: "student_no", title: "学号", width: 130, sortKey: "student_no" },
      { key: "name", title: "姓名", width: 100, sortKey: "name" },
      { key: "gender", title: "性别", width: 70, sortKey: "gender" },
      { key: "age", title: "年龄", width: 70, sortKey: "age" },
      { key: "phone", title: "联系方式", width: 140 },
      { key: "class_name", title: "班级", wrap: true, sortKey: "class" },
      { key: "major_name", title: "专业", wrap: true, sortKey: "major" },
      { key: "status", title: "学籍状态", width: 90, sortKey: "status" },
      {
        key: "account", title: "登录账号", width: 150,
        format: row => row.account_username
          ? `${row.account_username}（${row.account_status === "disabled" ? "停用" : "启用"}）`
          : "未开通",
      },
      { key: "description", title: "描述", wrap: true },
    ],
  },

  teachers: {
    title: "教师管理",
    adminOnly: true,
    exportable: true,
    fields: [
      { name: "teacher_no", label: "工号", placeholder: "如 T001" },
      { name: "name", label: "姓名", required: true },
      { name: "department", label: "所属院系" },
      { name: "title", label: "职称", placeholder: "如 讲师" },
    ],
    columns: [
      { key: "id", title: "编号", width: 70, sortKey: "id" },
      { key: "teacher_no", title: "工号", width: 130, sortKey: "teacher_no" },
      { key: "name", title: "姓名", width: 110, sortKey: "name" },
      { key: "department", title: "所属院系", wrap: true, sortKey: "department" },
      { key: "title", title: "职称", width: 120, sortKey: "title" },
      {
        key: "account", title: "登录账号", width: 150,
        format: row => row.account_username
          ? `${row.account_username}（${row.account_status === "disabled" ? "停用" : "启用"}）`
          : "未开通",
      },
    ],
  },

  courses: {
    title: "课程管理",
    exportable: true,
    importable: true,
    filters: [
      {
        name: "major_id", label: "开课专业", type: "select",
        optionSource: "majors", emptyLabel: "全部专业",
        extraOptions: [{ value: "public", label: "公共课 / 不限专业" }],
      },
      {
        name: "course_type", label: "课程类型", type: "select",
        options: ["必修", "选修", "公共课", "实践课"], emptyLabel: "全部类型",
      },
    ],
    fields: [
      { name: "course_no", label: "课程编号", required: true },
      { name: "course_name", label: "课程名称", required: true },
      {
        name: "credit", label: "学分", type: "number", step: "0.1",
        required: true, default: "2.0",
      },
      {
        name: "class_hours", label: "学时", type: "number",
        required: true, default: "32",
      },
      {
        name: "capacity", label: "课程容量", type: "number",
        required: true, default: "60", placeholder: "人数上限 1-1000",
      },
      {
        name: "course_type", label: "课程类型", type: "select",
        options: ["必修", "选修", "公共课", "实践课"], default: "必修",
      },
      {
        name: "major_id", label: "开课专业", type: "select",
        optionSource: "majors", allowEmpty: true,
        emptyLabel: "公共课 / 不限专业",
      },
      { name: "description", label: "描述", default: "无" },
    ],
    columns: [
      { key: "id", title: "编号", width: 70, sortKey: "id" },
      { key: "course_no", title: "课程编号", width: 140, sortKey: "course_no" },
      { key: "course_name", title: "课程名称", wrap: true, sortKey: "course_name" },
      { key: "credit", title: "学分", width: 80, sortKey: "credit" },
      { key: "class_hours", title: "学时", width: 80, sortKey: "class_hours" },
      { key: "capacity", title: "容量", width: 80, sortKey: "capacity" },
      { key: "course_type", title: "类型", width: 90, sortKey: "course_type" },
      {
        key: "major_name", title: "开课专业", wrap: true, sortKey: "major",
        format: row => row.major_name || "公共课",
      },
      { key: "description", title: "描述", wrap: true },
    ],
  },

  enrollments: {
    title: "选课成绩",
    exportable: true,
    importable: true,
    filters: [
      { name: "semester", label: "学期", type: "text", placeholder: "如 2026-2027-1" },
      {
        name: "status", label: "状态", type: "select",
        options: ["已选课", "已退课", "已完成", "不及格"], emptyLabel: "全部状态",
      },
    ],
    fields: [
      {
        name: "student_id", label: "学生", type: "select",
        optionSource: "students", required: true,
        allowEmpty: true, emptyLabel: "请选择学生",
      },
      {
        name: "course_id", label: "课程", type: "select",
        optionSource: "courses", required: true,
        allowEmpty: true, emptyLabel: "请选择课程",
      },
      {
        name: "semester", label: "学期", required: true,
        default: currentSemester(), placeholder: "如 2026-2027-1",
      },
      {
        name: "status", label: "状态", type: "select",
        options: ["已选课", "已退课", "已完成", "不及格"], default: "已选课",
      },
      { name: "usual_score", label: "平时成绩", type: "number", step: "0.1" },
      { name: "exam_score", label: "考试成绩", type: "number", step: "0.1" },
      { name: "final_score", label: "总评成绩", readonly: true, placeholder: "自动计算" },
    ],
    columns: [
      { key: "id", title: "编号", width: 70, sortKey: "id" },
      {
        key: "student", title: "学生", wrap: true, sortKey: "student",
        format: row => `${row.student_name || ""}（${row.student_no || row.student_id}）`,
      },
      {
        key: "course", title: "课程", wrap: true, sortKey: "course",
        format: row => `${row.course_name || ""}（${row.course_no || row.course_id}）`,
      },
      { key: "semester", title: "学期", width: 150, sortKey: "semester" },
      { key: "usual_score", title: "平时", width: 80, sortKey: "usual_score" },
      { key: "exam_score", title: "考试", width: 80, sortKey: "exam_score" },
      { key: "final_score", title: "总评", width: 80, sortKey: "final_score" },
      { key: "status", title: "状态", width: 90, sortKey: "status" },
    ],
  },
};

let token = sessionStorage.getItem("cms_token") || "";
let currentUser = null;
try {
  currentUser = JSON.parse(sessionStorage.getItem("cms_user") || "null");
} catch (_error) {
  currentUser = null;
}
let optionData = {
  classes: [], students: [], courses: [], majors: [], teachers: [],
};
let currentModule = "stats";
let tableCache = [];
let selectedId = null;
let deleteConfirm = { id: null, timer: null };

function isAdmin() {
  return Boolean(currentUser && currentUser.role === "admin");
}

function isStudent() {
  return Boolean(currentUser && currentUser.role === "student");
}

function defaultModule() {
  if (isStudent()) return "my-overview";
  return currentUser?.role === "teacher" ? "students" : "stats";
}

function canWrite() {
  if (!currentUser) return false;
  const config = MODULES[currentModule];
  if (config && config.readonly) return false;
  if (currentUser.role === "admin") return true;
  if (currentUser.role === "teacher") {
    return ["students", "enrollments", "announcements"].includes(currentModule);
  }
  return false;
}

function renderCurrentUser() {
  const label = $("#current-user");
  if (!label) return;
  if (!currentUser) {
    label.textContent = "";
    return;
  }
  label.textContent = `${currentUser.display_name || currentUser.username}（${currentUser.role_label || currentUser.role}）`;
}
let listState = {
  keyword: "", page: 1, pageSize: 10, total: 0, sort: "", order: "", filters: {},
};

const $ = selector => document.querySelector(selector);
const loginView = $("#login-view");
const appView = $("#app-view");
const statusBar = $("#status-bar");

function currentSemester() {
  const now = new Date();
  const year = now.getFullYear();
  const month = now.getMonth() + 1;
  if (month >= 9) return `${year}-${year + 1}-1`;
  if (month <= 1) return `${year - 1}-${year}-1`;
  return `${year - 1}-${year}-2`;
}

function setStatus(text) {
  statusBar.textContent = text;
}

function showToast(message, type = "info", duration = 3200) {
  const container = $("#toast-container");
  if (!container) {
    setStatus(message);
    return;
  }
  const toast = h("div", { class: `toast ${type}`, text: message });
  container.append(toast);
  setTimeout(() => {
    toast.classList.add("hide");
    setTimeout(() => toast.remove(), 220);
  }, duration);
}

function formatDateTime(value) {
  if (!value) return "—";
  return String(value).replace("T", " ").slice(0, 19);
}

function debounce(fn, wait = 300) {
  let timer = null;
  const wrapped = (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      timer = null;
      fn(...args);
    }, wait);
  };
  wrapped.cancel = () => {
    clearTimeout(timer);
    timer = null;
  };
  return wrapped;
}

function svgEl(tag, attrs = {}, children = []) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attrs).forEach(([key, value]) => {
    if (value === null || value === undefined) return;
    if (key === "text") node.textContent = value;
    else node.setAttribute(key, value);
  });
  const childList = Array.isArray(children) ? children : [children];
  childList.forEach(child => {
    if (child === null || child === undefined) return;
    node.append(child.nodeType ? child : document.createTextNode(String(child)));
  });
  return node;
}

function h(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);

  Object.entries(attrs).forEach(([key, value]) => {
    if (value === null || value === undefined) return;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key === "style" && typeof value === "object") {
      // 样式逐项写入 CSSOM，不使用 style 属性字符串，避免被 CSP 的 style-src 拦截。
      Object.entries(value).forEach(([prop, propValue]) => {
        if (propValue === null || propValue === undefined) return;
        node.style[prop] = String(propValue);
      });
    } else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else {
      node.setAttribute(key, value);
    }
  });

  const childList = Array.isArray(children) ? children : [children];
  childList.forEach(child => {
    if (child === null || child === undefined) return;
    node.append(child.nodeType ? child : document.createTextNode(String(child)));
  });

  return node;
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;

  const response = await fetch(path, {
    ...options,
    headers,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });

  let data = {};
  try {
    data = await response.json();
  } catch (_error) {
    data = {};
  }

  if (response.status === 401) {
    handleSessionExpired();
    throw new Error(data.error || "登录已失效，请重新输入密码。");
  }

  if (!response.ok) {
    throw new Error(data.error || `请求失败（${response.status}）`);
  }

  return data;
}

function handleSessionExpired() {
  token = "";
  currentUser = null;
  sessionStorage.removeItem("cms_token");
  sessionStorage.removeItem("cms_user");
  appView.hidden = true;
  loginView.hidden = false;
  renderCurrentUser();
  $("#login-message").className = "message error";
  $("#login-message").textContent = "登录已失效或会话已过期，请重新登录。";
}

function optionLabel(source, item) {
  if (source === "classes") {
    return `${item.class_name}（${item.class_no}）`;
  }
  if (source === "students") {
    const majorText = item.major_name ? ` · ${item.major_name}` : "";
    return `${item.name}（${item.student_no || "编号" + item.id}）${majorText}`;
  }
  if (source === "majors") {
    return `${item.major_name}（${item.major_code}）`;
  }
  if (source === "teachers") {
    return `${item.name}（${item.teacher_no || item.id}）`;
  }
  return `${item.course_name}（${item.course_no}）`;
}

function renderTabs() {
  const tabs = $("#tabs");
  tabs.innerHTML = "";

  if (isStudent()) {
    [
      { key: "my-overview", title: "我的概览" },
      { key: "my-enrollment", title: "在线选课" },
      { key: "my-transcript", title: "我的成绩" },
      { key: "my-announcements", title: "教学公告" },
    ].forEach(item => {
      tabs.append(h("button", {
        class: `tab-button ${currentModule === item.key ? "active" : ""}`,
        type: "button",
        text: item.title,
        onclick: () => switchModule(item.key),
      }));
    });
    return;
  }

  Object.entries(MODULES).forEach(([key, config]) => {
    if (config.adminOnly && !isAdmin()) return;
    const button = h("button", {
      class: `tab-button ${key === currentModule ? "active" : ""}`,
      type: "button",
      text: config.title,
      onclick: () => switchModule(key),
    });
    tabs.append(button);
  });
}

function fieldElement(field) {
  return document.getElementById(`field-${currentModule}-${field.name}`);
}

function buildField(field) {
  const group = h("div", {
    class: `form-group${field.fullWidth ? " full-width" : ""}`,
  });
  group.append(h("label", {
    for: `field-${currentModule}-${field.name}`,
    text: field.label + (field.required ? " *" : ""),
  }));

  const commonAttrs = {
    id: `field-${currentModule}-${field.name}`,
    name: field.name,
    placeholder: field.placeholder || "",
  };

  let input;
  if (field.type === "select") {
    input = h("select", commonAttrs);
    if (field.allowEmpty) {
      input.append(h("option", { value: "", text: field.emptyLabel || "请选择" }));
    }
    (field.options || []).forEach(option => {
      if (typeof option === "string") {
        input.append(h("option", { value: option, text: option }));
      } else {
        input.append(h("option", { value: option.value, text: option.label }));
      }
    });
  } else if (field.type === "textarea") {
    input = h("textarea", {
      ...commonAttrs,
      rows: field.rows || 4,
    });
  } else {
    input = h("input", {
      ...commonAttrs,
      type: field.type || "text",
      step: field.step || null,
      readonly: field.readonly ? "readonly" : null,
    });
  }

  if (field.default !== undefined) input.value = field.default;
  group.append(input);
  return group;
}

function populateSelectOptions() {
  const config = MODULES[currentModule];

  (config.fields || []).forEach(field => {
    if (field.type !== "select" || !field.optionSource) return;
    const select = fieldElement(field);
    if (!select) return;

    const currentValue = select.value;
    if (field.allowEmpty) {
      select.innerHTML = "";
      select.append(h("option", { value: "", text: field.emptyLabel || "请选择" }));
    } else {
      select.innerHTML = "";
    }

    optionData[field.optionSource].forEach(item => {
      select.append(h("option", {
        value: item.id,
        text: optionLabel(field.optionSource, item),
      }));
    });

    select.value = currentValue;
  });

  populateFilterOptions();
}

function applyUserBindingFieldVisibility() {
  if (currentModule !== "users") return;
  const roleSelect = fieldElement({ name: "role" });
  if (!roleSelect) return;

  [
    { name: "student_id", role: "student" },
    { name: "teacher_id", role: "teacher" },
  ].forEach(({ name, role }) => {
    const select = fieldElement({ name });
    const group = select ? select.closest(".form-group") : null;
    if (!select || !group) return;
    const visible = roleSelect.value === role;
    group.hidden = !visible;
    if (!visible) select.value = "";
  });
}

function populateFilterOptions() {
  const config = MODULES[currentModule];

  (config.filters || []).forEach(filter => {
    if (filter.type !== "select") return;
    const select = document.getElementById(`filter-${currentModule}-${filter.name}`);
    if (!select) return;

    const currentValue = listState.filters[filter.name] || "";
    select.innerHTML = "";
    select.append(h("option", { value: "", text: filter.emptyLabel || "全部" }));

    if (filter.optionSource) {
      (optionData[filter.optionSource] || []).forEach(item => {
        select.append(h("option", {
          value: item.id,
          text: optionLabel(filter.optionSource, item),
        }));
      });
    }
    (filter.extraOptions || []).forEach(option => {
      select.append(h("option", { value: option.value, text: option.label }));
    });
    (filter.options || []).forEach(option => {
      const value = typeof option === "string" ? option : option.value;
      const label = typeof option === "string" ? option : option.label;
      select.append(h("option", { value, text: label }));
    });

    select.value = currentValue;
  });
}

function renderFilterBar() {
  const config = MODULES[currentModule];
  if (!config.filters || !config.filters.length) return null;

  const bar = h("div", { class: "filter-bar" });
  config.filters.forEach(filter => {
    const id = `filter-${currentModule}-${filter.name}`;
    const item = h("div", { class: "filter-item" }, [
      h("label", { for: id, text: filter.label }),
    ]);

    if (filter.type === "select") {
      const select = h("select", { id, class: "filter-control" });
      select.addEventListener("change", () => {
        listState.filters[filter.name] = select.value;
        listState.page = 1;
        loadList();
      });
      item.append(select);
    } else if (filter.type === "date") {
      const input = h("input", { id, class: "filter-control", type: "date" });
      input.addEventListener("change", () => {
        listState.filters[filter.name] = input.value;
        listState.page = 1;
        loadList().catch(error => showToast(error.message, "error"));
      });
      item.append(input);
    } else {
      const input = h("input", {
        id,
        class: "filter-control",
        type: "text",
        placeholder: filter.placeholder || "",
      });
      const apply = () => {
        listState.filters[filter.name] = input.value.trim();
        listState.page = 1;
        loadList().catch(error => showToast(error.message, "error"));
      };
      const debouncedApply = debounce(apply, 350);
      input.addEventListener("keydown", event => {
        if (event.key === "Enter") {
          debouncedApply.cancel();
          apply();
        }
      });
      input.addEventListener("change", apply);
      input.addEventListener("input", debouncedApply);
      item.append(input);
    }
    bar.append(item);
  });

  bar.append(h("button", {
    class: "btn-neutral btn-small",
    type: "button",
    text: "重置筛选",
    onclick: () => {
      listState.filters = {};
      listState.page = 1;
      document.querySelectorAll(".filter-control").forEach(control => {
        control.value = "";
      });
      loadList();
    },
  }));

  return bar;
}

function updateSortIndicators() {
  document.querySelectorAll("#table-head th.sortable").forEach(th => {
    const key = th.dataset.sort;
    const baseTitle = th.dataset.title;
    if (key === listState.sort) {
      th.textContent = `${baseTitle} ${listState.order === "asc" ? "▲" : "▼"}`;
    } else {
      th.textContent = baseTitle;
    }
  });
}

function toggleSort(sortKey) {
  if (listState.sort === sortKey) {
    listState.order = listState.order === "asc" ? "desc" : "asc";
  } else {
    listState.sort = sortKey;
    listState.order = "asc";
  }
  listState.page = 1;
  loadList();
}

function renderPagination() {
  const container = $("#pagination");
  if (!container) return;
  container.innerHTML = "";

  const pageSize = listState.pageSize || 10;
  const totalPages = Math.max(1, Math.ceil(listState.total / pageSize));
  const page = listState.page;

  const info = h("span", {
    class: "page-info",
    text: `共 ${listState.total} 条记录 · 第 ${page} / ${totalPages} 页`,
  });

  const sizeSelect = h("select", { class: "page-size" });
  [10, 20, 50].forEach(size => {
    const option = h("option", { value: size, text: `${size} 条/页` });
    if (size === pageSize) option.selected = true;
    sizeSelect.append(option);
  });
  sizeSelect.addEventListener("change", () => {
    listState.pageSize = Number(sizeSelect.value);
    listState.page = 1;
    loadList();
  });

  const prevButton = h("button", {
    class: "btn-neutral btn-small",
    type: "button",
    text: "上一页",
    onclick: () => changePage(page - 1),
  });
  prevButton.disabled = page <= 1;

  const nextButton = h("button", {
    class: "btn-neutral btn-small",
    type: "button",
    text: "下一页",
    onclick: () => changePage(page + 1),
  });
  nextButton.disabled = page >= totalPages;

  container.append(info, sizeSelect, prevButton, nextButton);
}

function changePage(page) {
  if (page < 1) return;
  listState.page = page;
  loadList();
}

function renderModule() {
  const config = MODULES[currentModule];
  selectedId = null;
  tableCache = [];

  const content = $("#content");
  content.innerHTML = "";

  if (config.dashboard) {
    content.append(h("div", { id: "dashboard-root" }, [
      h("section", { class: "card" }, [
        h("div", { class: "card-title" }, [
          h("div", { class: "card-title-left" }, [
            h("span", { class: "accent" }),
            h("span", { text: "数据看板" }),
          ]),
        ]),
        h("div", { class: "empty", text: "正在加载统计数据……" }),
      ]),
    ]));
    return;
  }

  if (config.custom === "transcript") {
    renderTranscriptModule(content);
    return;
  }

  if (config.custom === "enrollment-settings") {
    renderEnrollmentSettingsModule(content);
    return;
  }

  const formCard = h("section", { class: "card" });
  const formTitle = h("div", { class: "card-title" }, [
    h("div", { class: "card-title-left" }, [
      h("span", { class: "accent" }),
      h("span", { text: config.title + "信息" }),
    ]),
  ]);

  const formGrid = h("div", { class: "form-grid" });
  config.fields.forEach(field => formGrid.append(buildField(field)));

  const actions = h("div", { class: "form-actions" }, [
    h("button", {
      class: "btn-primary", type: "button", text: "＋ 新增",
      onclick: submitForm,
    }),
    h("button", {
      class: "btn-success", type: "button", text: "保存修改",
      onclick: submitForm,
    }),
    h("button", {
      class: "btn-neutral", type: "button", text: "清空表单",
      onclick: clearForm,
    }),
  ]);

  formCard.append(formTitle, formGrid, actions);
  if (!canWrite()) {
    formCard.hidden = true;
  }

  const tableCard = h("section", { class: "card" });
  const searchInput = h("input", {
    id: "search-input",
    type: "text",
    placeholder: "输入关键词后回车",
  });

  const toolbarButtons = [];
  if (config.importable && canWrite() && isAdmin()) {
    toolbarButtons.push(h("button", {
      class: "btn-neutral btn-small", type: "button", text: "导入 CSV",
      onclick: () => triggerImport(),
    }));
  }
  if (config.exportable) {
    toolbarButtons.push(h("button", {
      class: "btn-neutral btn-small", type: "button", text: "导出 CSV",
      onclick: () => exportCsv(),
    }));
  }
  if (currentModule === "audit-logs" && isAdmin()) {
    toolbarButtons.push(h("button", {
      class: "btn-danger btn-small", type: "button", text: "清理过期日志",
      onclick: () => openAuditCleanupModal(),
    }));
  }

  const searchBar = h("div", { class: "search-box" }, [
    h("span", { text: "关键词" }),
    searchInput,
    h("button", {
      class: "btn-primary btn-small", type: "button", text: "查询",
      onclick: () => loadList(searchInput.value.trim()),
    }),
    h("button", {
      class: "btn-neutral btn-small", type: "button", text: "全部",
      onclick: () => {
        searchInput.value = "";
        loadList("");
      },
    }),
    ...toolbarButtons,
  ]);

  const debouncedSearch = debounce(() => {
    loadList(searchInput.value.trim()).catch(error => showToast(error.message, "error"));
  }, 350);

  searchInput.addEventListener("keydown", event => {
    if (event.key === "Enter") {
      debouncedSearch.cancel();
      loadList(searchInput.value.trim()).catch(error => showToast(error.message, "error"));
    }
  });
  searchInput.addEventListener("input", debouncedSearch);

  const tableTitle = h("div", { class: "card-title" }, [
    h("div", { class: "card-title-left" }, [
      h("span", { class: "accent" }),
      h("span", { text: config.title + "列表" }),
    ]),
    searchBar,
  ]);

  const tableWrap = h("div", { class: "table-wrap" });
  const table = h("table");
  const thead = h("thead", { id: "table-head" });
  const headRow = h("tr");
  config.columns.forEach(column => {
    const th = h("th", {
      style: column.width ? { width: `${column.width}px` } : null,
      text: column.title,
    });
    if (column.sortKey) {
      th.classList.add("sortable");
      th.dataset.sort = column.sortKey;
      th.dataset.title = column.title;
      th.addEventListener("click", () => toggleSort(column.sortKey));
    }
    headRow.append(th);
  });
  headRow.append(h("th", { class: "row-actions", text: "操作" }));
  thead.append(headRow);

  const tbody = h("tbody", { id: "table-body" });
  table.append(thead, tbody);
  tableWrap.append(table);

  const filterBar = renderFilterBar();
  const pagination = h("div", { id: "pagination", class: "pagination" });
  tableCard.append(tableTitle);
  if (filterBar) tableCard.append(filterBar);
  tableCard.append(tableWrap, pagination);

  content.append(formCard, tableCard);

  if (currentModule === "enrollments") {
    const usual = fieldElement({ name: "usual_score" });
    const exam = fieldElement({ name: "exam_score" });
    const recalc = () => {
      const a = parseFloat(usual.value);
      const b = parseFloat(exam.value);
      const finalInput = fieldElement({ name: "final_score" });
      const statusSelect = fieldElement({ name: "status" });
      let finalValue = null;
      if (Number.isFinite(a) && Number.isFinite(b)) {
        finalValue = a * 0.3 + b * 0.7;
        finalInput.value = finalValue.toFixed(2);
      } else {
        finalInput.value = "";
      }

      if (statusSelect && statusSelect.value !== "已退课") {
        if (finalValue === null) {
          if (statusSelect.value === "已完成" || statusSelect.value === "不及格") {
            statusSelect.value = "已选课";
          }
        } else {
          statusSelect.value = finalValue < 60 ? "不及格" : "已完成";
        }
      }
    };
    usual.addEventListener("input", recalc);
    exam.addEventListener("input", recalc);

    const studentSelect = fieldElement({ name: "student_id" });
    studentSelect.addEventListener("change", () => {
      filterCoursesByStudent(studentSelect.value);
    });
  }

  if (currentModule === "students") {
    const classSelect = fieldElement({ name: "class_id" });
    classSelect.addEventListener("change", () => {
      const selectedClass = optionData.classes.find(
        item => String(item.id) === classSelect.value
      );
      const majorSelect = fieldElement({ name: "major_id" });
      if (selectedClass?.major_id && majorSelect) {
        majorSelect.value = String(selectedClass.major_id);
      }
    });
  }

  populateSelectOptions();

  if (currentModule === "users") {
    const roleSelect = fieldElement({ name: "role" });
    if (roleSelect) {
      roleSelect.addEventListener("change", applyUserBindingFieldVisibility);
    }
    applyUserBindingFieldVisibility();
  }

  if (currentModule === "announcements" && currentUser?.role === "teacher") {
    const roleSelect = fieldElement({ name: "target_role" });
    const roleGroup = roleSelect ? roleSelect.closest(".form-group") : null;
    if (roleGroup) roleGroup.hidden = true;
    const classSelect = fieldElement({ name: "target_class_id" });
    const classGroup = classSelect ? classSelect.closest(".form-group") : null;
    const classLabel = classGroup ? classGroup.querySelector("label") : null;
    if (classLabel) classLabel.textContent = "定向班级 *";
  }
}

async function filterCoursesByStudent(studentId, selectedCourseId = null) {
  const courseSelect = fieldElement({ name: "course_id" });
  if (!courseSelect) return;

  let courses = optionData.courses;
  if (studentId) {
    const data = await api(`/api/courses?student_id=${encodeURIComponent(studentId)}`);
    courses = data.items || [];
  }

  courseSelect.innerHTML = "";
  courseSelect.append(h("option", { value: "", text: "请选择课程" }));
  courses.forEach(course => {
    courseSelect.append(h("option", {
      value: course.id,
      text: optionLabel("courses", course),
    }));
  });

  if (selectedCourseId) {
    courseSelect.value = String(selectedCourseId);
  }
}

function renderRows(rows) {
  const tbody = $("#table-body");
  const config = MODULES[currentModule];
  tbody.innerHTML = "";

  if (!rows.length) {
    const colSpan = config.columns.length + 1;
    tbody.append(h("tr", {}, [
      h("td", {
        class: "empty",
        colspan: colSpan,
        text: config.readonly ? "暂无数据。" : "暂无数据，可在上方表单新增。",
      }),
    ]));
    return;
  }

  rows.forEach(row => {
    const cells = config.columns.map(column => {
      const value = column.format ? column.format(row) : row[column.key];
      return h("td", {
        class: column.wrap ? "wrap-cell" : "",
        text: value === null || value === undefined ? "" : value,
      });
    });

    if (canWrite() || (currentModule === "students" && isAdmin())) {
      const actionButtons = [];

      if (currentModule === "users" && isAdmin()) {
        actionButtons.push(h("button", {
          class: "btn-neutral btn-small",
          type: "button",
          text: "重置密码",
          onclick: event => {
            event.stopPropagation();
            openPasswordModal("reset", row);
          },
        }));
      }

      if (currentModule === "students" && isAdmin()) {
        actionButtons.push(h("button", {
          class: row.account_id ? "btn-neutral btn-small" : "btn-success btn-small",
          type: "button",
          text: row.account_id ? "查看账号" : "开通账号",
          onclick: event => {
            event.stopPropagation();
            if (row.account_id) {
              openExistingUser(row.account_username);
            } else {
              openCreateUserForStudent(row);
            }
          },
        }));
      }

      if (currentModule === "teachers" && isAdmin()) {
        actionButtons.push(h("button", {
          class: row.account_id ? "btn-neutral btn-small" : "btn-success btn-small",
          type: "button",
          text: row.account_id ? "查看账号" : "开通账号",
          onclick: event => {
            event.stopPropagation();
            if (row.account_id) {
              openExistingUser(row.account_username);
            } else {
              openCreateUserForTeacher(row);
            }
          },
        }));
        actionButtons.push(h("button", {
          class: "btn-neutral btn-small",
          type: "button",
          text: "班级授权",
          onclick: event => {
            event.stopPropagation();
            openTeacherClassModal(row);
          },
        }));
      }

      if (canWrite()) {
        const deleteButton = h("button", {
          class: "btn-danger btn-small",
          type: "button",
          text: "删除",
          onclick: event => {
            event.stopPropagation();
            handleDelete(row.id, deleteButton);
          },
        });
        actionButtons.push(deleteButton);
      }

      cells.push(h("td", { class: "row-actions" }, actionButtons));
    } else {
      cells.push(h("td", { class: "row-actions" }, [
        h("span", { class: "readonly-tag", text: "只读" }),
      ]));
    }

    const tr = h("tr", {
      class: selectedId === row.id ? "selected" : "",
      onclick: canWrite() ? () => fillForm(row) : null,
    }, cells);

    tbody.append(tr);
  });
}

async function fillForm(row) {
  if (!canWrite()) return;
  selectedId = row.id;
  const config = MODULES[currentModule];

  config.fields.forEach(field => {
    const input = fieldElement(field);
    let value = row[field.name];
    if (value === null || value === undefined) value = "";
    input.value = value;

    // 选课记录创建后，学生和课程关联不通过编辑接口变更。
    if (currentModule === "enrollments" &&
        (field.name === "student_id" || field.name === "course_id")) {
      input.disabled = true;
    }
  });

  if (currentModule === "enrollments" && row.student_id) {
    await filterCoursesByStudent(row.student_id, row.course_id);
    fieldElement({ name: "student_id" }).value = String(row.student_id);
    fieldElement({ name: "course_id" }).value = String(row.course_id);
    fieldElement({ name: "student_id" }).disabled = true;
    fieldElement({ name: "course_id" }).disabled = true;
  }

  if (currentModule === "users") {
    applyUserBindingFieldVisibility();
  }

  renderRows(tableCache);
  setStatus(`已选中编号 ${row.id}，修改后点击“保存修改”。`);
}

function clearForm() {
  selectedId = null;
  const config = MODULES[currentModule];

  config.fields.forEach(field => {
    const input = fieldElement(field);
    input.value = field.default !== undefined ? field.default : "";
    input.disabled = false;
  });

  if (currentModule === "users") {
    applyUserBindingFieldVisibility();
  }

  document.querySelectorAll("#table-body tr.selected").forEach(row => {
    row.classList.remove("selected");
  });

  setStatus("表单已清空");
}

let passwordModalContext = { mode: "self", user: null };

function openPasswordModal(mode = "self", user = null) {
  const modal = $("#password-modal");
  const form = $("#password-form");
  const title = $("#password-modal-title");
  const tip = $("#password-modal-tip");
  const oldGroup = $("#password-old-group");
  const message = $("#password-message");

  passwordModalContext = { mode, user };
  form.reset();
  message.textContent = "";
  message.className = "message";

  if (mode === "reset" && user) {
    title.textContent = `重置密码：${user.display_name || user.username}`;
    tip.textContent = "管理员重置后，该账号的其他登录会话会立即失效。";
    oldGroup.hidden = true;
    $("#password-new").focus();
  } else {
    title.textContent = "修改我的密码";
    tip.textContent = "需验证原密码；修改成功后，其他设备上的登录会话会退出。";
    oldGroup.hidden = false;
    $("#password-old").focus();
  }

  modal.hidden = false;
}

function closePasswordModal() {
  $("#password-modal").hidden = true;
  $("#password-form").reset();
  $("#password-message").textContent = "";
}

async function submitPasswordForm(event) {
  event.preventDefault();
  const message = $("#password-message");
  const oldPassword = $("#password-old").value;
  const newPassword = $("#password-new").value;
  const confirmPassword = $("#password-confirm").value;

  message.className = "message error";
  if (newPassword.length < 6) {
    message.textContent = "新密码长度不能少于 6 位。";
    return;
  }
  if (newPassword !== confirmPassword) {
    message.textContent = "两次输入的新密码不一致。";
    return;
  }

  try {
    if (passwordModalContext.mode === "reset" && passwordModalContext.user) {
      const userId = passwordModalContext.user.id;
      await api(`/api/users/${userId}/reset-password`, {
        method: "POST",
        body: { password: newPassword },
      });
      setStatus(`已重置用户 ${passwordModalContext.user.username} 的密码。`);
    } else {
      await api("/api/my/password", {
        method: "POST",
        body: { old_password: oldPassword, new_password: newPassword },
      });
      setStatus("密码修改成功。");
      showToast("密码修改成功", "success");
    }
    closePasswordModal();
  } catch (error) {
    message.textContent = error.message;
    showToast(error.message, "error");
  }
}

async function openCreateUserForStudent(student) {
  await switchModule("users");
  clearForm();

  fieldElement({ name: "role" }).value = "student";
  applyUserBindingFieldVisibility();
  fieldElement({ name: "student_id" }).value = String(student.id);
  fieldElement({ name: "display_name" }).value = student.name || "";
  fieldElement({ name: "username" }).value = student.student_no || "";
  fieldElement({ name: "password" }).focus();
  setStatus(`正在为学生“${student.name}”开通登录账号，请设置初始密码。`);
}

async function openCreateUserForTeacher(teacher) {
  await switchModule("users");
  clearForm();

  fieldElement({ name: "role" }).value = "teacher";
  applyUserBindingFieldVisibility();
  fieldElement({ name: "teacher_id" }).value = String(teacher.id);
  fieldElement({ name: "display_name" }).value = teacher.name || "";
  fieldElement({ name: "username" }).value = teacher.teacher_no || "";
  fieldElement({ name: "password" }).focus();
  setStatus(`正在为教师“${teacher.name}”开通登录账号，请设置初始密码。`);
}

async function openExistingUser(username) {
  await switchModule("users");
  const searchInput = $("#search-input");
  if (searchInput) searchInput.value = username || "";
  await loadList(username || "");
  setStatus("已按登录账号筛选，点击表格行可编辑状态或重置密码。");
}

let teacherClassContext = null;

async function openTeacherClassModal(teacher) {
  teacherClassContext = teacher;
  const modal = $("#teacher-class-modal");
  const list = $("#teacher-class-list");
  const message = $("#teacher-class-message");
  $("#teacher-class-tip").textContent =
    `为教师“${teacher.name}”选择可管理的班级；未勾选任何班级时，该教师看不到学生和选课数据。`;
  message.textContent = "";
  list.innerHTML = "班级加载中...";
  modal.hidden = false;

  try {
    const [classData, assignment] = await Promise.all([
      api("/api/classes?page_size=0"),
      api(`/api/teachers/${teacher.id}/classes`),
    ]);
    const classes = classData.items || [];
    const selectedIds = new Set((assignment.class_ids || []).map(Number));
    list.innerHTML = "";

    if (!classes.length) {
      list.textContent = "暂无班级，请先创建班级。";
      return;
    }

    classes.forEach(item => {
      const checkbox = h("input", {
        type: "checkbox",
        value: String(item.id),
        checked: selectedIds.has(Number(item.id)) ? "checked" : null,
      });
      list.append(h("label", {}, [
        checkbox,
        document.createTextNode(optionLabel("classes", item)),
      ]));
    });
  } catch (error) {
    message.className = "message error";
    message.textContent = error.message;
  }
}

function closeTeacherClassModal() {
  $("#teacher-class-modal").hidden = true;
  $("#teacher-class-list").innerHTML = "";
  $("#teacher-class-message").textContent = "";
  teacherClassContext = null;
}

async function submitTeacherClasses() {
  if (!teacherClassContext) return;
  const classIds = Array.from(
    document.querySelectorAll("#teacher-class-list input[type='checkbox']:checked")
  ).map(input => Number(input.value));
  const message = $("#teacher-class-message");

  try {
    await api(`/api/teachers/${teacherClassContext.id}/classes`, {
      method: "PUT",
      body: { class_ids: classIds },
    });
    setStatus(`已更新教师“${teacherClassContext.name}”的班级授权。`);
    closeTeacherClassModal();
  } catch (error) {
    message.className = "message error";
    message.textContent = error.message;
  }
}

function collectPayload() {
  const config = MODULES[currentModule];
  const payload = {};

  config.fields.forEach(field => {
    if (field.readonly) return;

    const input = fieldElement(field);
    if (input.closest(".form-group") && input.closest(".form-group").hidden) {
      payload[field.name] = null;
      return;
    }

    let value = input.value.trim();

    if (field.type === "number") {
      if (value === "") {
        value = null;
      } else {
        value = Number(value);
        if (Number.isNaN(value)) throw new Error(`${field.label}必须是数字。`);
      }
    } else if (field.type === "select" && field.optionSource) {
      value = value === "" ? null : Number(value);
    } else {
      value = value === "" ? null : value;
    }

    if (field.required && (value === null || value === "")) {
      throw new Error(`请填写或选择${field.label}。`);
    }

    payload[field.name] = value;
  });

  if (currentModule === "announcements" && currentUser?.role === "teacher") {
    payload.target_role = "student";
    if (!payload.target_class_id) {
      throw new Error("请选择要发布的班级。");
    }
  }

  return payload;
}

async function submitForm() {
  if (!canWrite()) {
    setStatus("当前账号为只读角色，不能修改数据。");
    return;
  }
  let payload;
  try {
    payload = collectPayload();
  } catch (error) {
    setStatus(error.message);
    return;
  }

  try {
    if (selectedId) {
      await api(`/api/${currentModule}/${selectedId}`, {
        method: "PUT",
        body: payload,
      });
      setStatus("修改已保存");
      showToast("修改已保存", "success");
    } else {
      await api(`/api/${currentModule}`, {
        method: "POST",
        body: payload,
      });
      setStatus("新增成功");
      showToast("新增成功", "success");
    }

    if (currentModule === "users") {
      const me = await api("/api/me");
      currentUser = me.user;
      sessionStorage.setItem("cms_user", JSON.stringify(currentUser));
      renderCurrentUser();
      if (!isAdmin()) {
        await switchModule(defaultModule());
        setStatus("账号角色已变更，已切换到默认可用页面。");
        return;
      }
      renderTabs();
    }

    clearForm();
    await loadOptions();
    await loadList();
  } catch (error) {
    setStatus(error.message);
    showToast(error.message, "error");
  }
}

function resetDeleteButton() {
  if (deleteConfirm.timer) clearTimeout(deleteConfirm.timer);
  deleteConfirm = { id: null, timer: null };
  document.querySelectorAll(".btn-danger.confirming").forEach(button => {
    button.textContent = "删除";
    button.classList.remove("confirming");
  });
}

async function handleDelete(id, button) {
  if (!canWrite()) {
    setStatus("当前账号为只读角色，不能删除数据。");
    return;
  }
  if (deleteConfirm.id !== id) {
    resetDeleteButton();
    deleteConfirm.id = id;
    button.textContent = "再点确认";
    button.classList.add("confirming");
    deleteConfirm.timer = setTimeout(resetDeleteButton, 3000);
    return;
  }

  try {
    await api(`/api/${currentModule}/${id}`, { method: "DELETE" });
    resetDeleteButton();
    if (selectedId === id) clearForm();
    await loadOptions();
    await loadList();
    setStatus("删除成功");
    showToast("删除成功", "success");
  } catch (error) {
    resetDeleteButton();
    setStatus(error.message);
    showToast(error.message, "error");
  }
}

async function downloadCsv(url, filename) {
  const response = await fetch(url, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (response.status === 401) {
    handleSessionExpired();
    return;
  }
  if (!response.ok) {
    let message = "导出失败。";
    try {
      const data = await response.json();
      message = data.error || message;
    } catch (_error) {
      // 忽略非 JSON 错误内容
    }
    throw new Error(message);
  }

  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(objectUrl);
}

async function exportCsv() {
  try {
    const params = buildListParams({ paging: false });
    const isAuditLog = currentModule === "audit-logs";
    const endpoint = isAuditLog
      ? `/api/audit-logs/export?${params.toString()}`
      : `/api/export/${currentModule}?${params.toString()}`;
    await downloadCsv(endpoint, `${currentModule}.csv`);
    setStatus("已导出当前筛选结果。");
    showToast("已导出当前筛选结果", "success");
  } catch (error) {
    setStatus(error.message);
    showToast(error.message, "error");
  }
}

function triggerImport() {
  const input = document.createElement("input");
  input.type = "file";
  input.accept = ".csv,text/csv";
  input.addEventListener("change", () => {
    const file = input.files && input.files[0];
    if (file) importCsvFile(file);
  });
  input.click();
}

async function importCsvFile(file) {
  try {
    const text = await file.text();
    const preview = await api(`/api/import/${currentModule}`, {
      method: "POST",
      body: { csv_text: text, dry_run: true },
    });
    openImportPreviewModal(text, preview);
  } catch (error) {
    setStatus(error.message);
    showToast(error.message, "error");
  }
}

function openImportPreviewModal(csvText, preview) {
  const config = MODULES[currentModule];
  const rows = preview.preview || [];
  const mask = h("div", { class: "modal-mask" });
  const modal = h("div", { class: "modal-card import-preview-card" });
  const close = () => mask.remove();

  modal.append(h("h3", { text: `导入预览 · ${config.title}` }));
  modal.append(h("p", {
    class: "modal-tip",
    text: `预校验结果：可导入 ${preview.success_count} 条，异常 ${preview.error_count} 条。确认后才会写入数据库。`,
  }));

  const list = h("div", { class: "import-preview-list" });
  if (!rows.length) {
    list.append(h("div", { class: "empty", text: "CSV 中没有可导入的数据行。" }));
  } else {
    const table = h("table", { class: "mini-table" });
    const headRow = h("tr");
    ["行号", "内容", "校验结果"].forEach(title => {
      headRow.append(h("th", { text: title }));
    });
    const tbody = h("tbody");
    rows.slice(0, 50).forEach(item => {
      tbody.append(h("tr", { class: item.ok ? "" : "row-invalid" }, [
        h("td", { text: `第 ${item.row} 行` }),
        h("td", { class: "wrap-cell", text: item.ok ? item.summary : "—" }),
        h("td", { class: "wrap-cell", text: item.ok ? "通过" : item.error }),
      ]));
    });
    table.append(h("thead", {}, [headRow]), tbody);
    list.append(table);
    if (rows.length > 50) {
      list.append(h("div", {
        class: "modal-tip",
        text: `仅展示前 50 行，共 ${rows.length} 行。`,
      }));
    }
  }
  modal.append(list);

  const message = h("div", { class: "message", text: "" });
  modal.append(message);

  const confirmButton = h("button", {
    class: "btn-primary",
    type: "button",
    text: "确认导入",
    disabled: preview.success_count === 0 ? "disabled" : null,
    onclick: async () => {
      confirmButton.disabled = true;
      confirmButton.textContent = "正在导入……";
      try {
        const result = await api(`/api/import/${currentModule}`, {
          method: "POST",
          body: { csv_text: csvText },
        });
        close();
        await loadOptions();
        await loadList();

        const summary = `导入完成：成功 ${result.success_count} 条，失败 ${result.error_count} 条。`;
        if (result.errors && result.errors.length) {
          const details = result.errors
            .slice(0, 8)
            .map(item => `第 ${item.row} 行：${item.error}`)
            .join("\n");
          const suffix = result.errors.length > 8 ? "\n……" : "";
          alert(`${summary}\n\n${details}${suffix}`);
        }
        setStatus(summary);
        showToast(summary, result.error_count ? "info" : "success");
      } catch (error) {
        message.textContent = error.message;
        message.classList.add("error");
        confirmButton.disabled = false;
        confirmButton.textContent = "确认导入";
        showToast(error.message, "error");
      }
    },
  });
  const cancelButton = h("button", {
    class: "btn-neutral", type: "button", text: "取消", onclick: close,
  });
  modal.append(h("div", { class: "form-actions modal-actions" }, [
    confirmButton, cancelButton,
  ]));

  mask.addEventListener("click", event => {
    if (event.target === mask) close();
  });
  mask.append(modal);
  document.body.append(mask);
}

function openAuditCleanupModal() {
  const mask = h("div", { class: "modal-mask" });
  const modal = h("div", { class: "modal-card" });
  const close = () => mask.remove();
  const daysInput = h("input", {
    type: "number", min: "7", max: "3650", value: "90", class: "filter-control",
  });
  const message = h("div", { class: "message", text: "" });
  modal.append(h("h3", { text: "清理过期操作日志" }));
  modal.append(h("p", {
    class: "modal-tip",
    text: "将删除早于指定天数之前的历史操作日志，删除后无法恢复。",
  }));
  modal.append(h("div", { class: "form-group" }, [
    h("label", { text: "保留最近天数（7-3650）" }),
    daysInput,
  ]));
  modal.append(message);

  const confirmButton = h("button", {
    class: "btn-danger",
    type: "button",
    text: "确认清理",
    onclick: async () => {
      const days = Number(daysInput.value);
      if (!Number.isInteger(days) || days < 7 || days > 3650) {
        message.className = "message error";
        message.textContent = "保留天数必须是 7 到 3650 之间的整数。";
        return;
      }
      confirmButton.disabled = true;
      confirmButton.textContent = "正在清理……";
      try {
        const result = await api("/api/audit-logs/cleanup", {
          method: "POST",
          body: { days },
        });
        close();
        showToast(`已清理 ${result.deleted} 条过期日志`, "success");
        setStatus(`已清理 ${days} 天前的操作日志共 ${result.deleted} 条。`);
        await loadList();
      } catch (error) {
        message.className = "message error";
        message.textContent = error.message;
        confirmButton.disabled = false;
        confirmButton.textContent = "确认清理";
        showToast(error.message, "error");
      }
    },
  });
  const cancelButton = h("button", {
    class: "btn-neutral", type: "button", text: "取消", onclick: close,
  });
  modal.append(h("div", { class: "form-actions modal-actions" }, [
    confirmButton, cancelButton,
  ]));

  mask.addEventListener("click", event => {
    if (event.target === mask) close();
  });
  mask.append(modal);
  document.body.append(mask);
}

async function loadOptions() {
  optionData = await api("/api/options");
  populateSelectOptions();
}

function buildListParams({ paging = true } = {}) {
  const params = new URLSearchParams();
  if (listState.keyword) params.set("keyword", listState.keyword);
  Object.entries(listState.filters).forEach(([key, value]) => {
    if (value !== "" && value !== null && value !== undefined) {
      params.set(key, value);
    }
  });
  if (listState.sort) {
    params.set("sort", listState.sort);
    params.set("order", listState.order || "desc");
  }
  if (paging) {
    params.set("page", String(listState.page));
    params.set("page_size", String(listState.pageSize));
  }
  return params;
}

async function loadList(keyword) {
  if (keyword !== undefined) {
    listState.keyword = keyword;
    listState.page = 1;
  }
  const params = buildListParams();
  const data = await api(`/api/${currentModule}?${params.toString()}`);
  tableCache = data.items || [];
  listState.total = data.total || 0;
  listState.page = data.page || 1;
  if (data.page_size) listState.pageSize = data.page_size;
  renderRows(tableCache);
  updateSortIndicators();
  renderPagination();
  const totalPages = Math.max(
    1, Math.ceil(listState.total / (listState.pageSize || 10))
  );
  setStatus(`共 ${listState.total} 条记录，第 ${listState.page} / ${totalPages} 页`);
}

function renderTranscriptModule(content) {
  content.append(h("section", { class: "card" }, [
    h("div", { class: "card-title" }, [
      h("div", { class: "card-title-left" }, [
        h("span", { class: "accent" }),
        h("span", { text: "学生成绩单" }),
      ]),
      h("div", { class: "search-box" }, [
        h("span", { text: "选择学生" }),
        h("select", { id: "transcript-student", class: "filter-control" }),
        h("button", {
          class: "btn-primary btn-small",
          type: "button",
          text: "查看成绩单",
          onclick: () => loadTranscript().catch(error => setStatus(error.message)),
        }),
      ]),
    ]),
  ]));
  content.append(h("div", { id: "transcript-root" }, [
    h("section", { class: "card" }, [
      h("div", { class: "empty", text: "请选择学生后查看成绩单。" }),
    ]),
  ]));
}

function populateTranscriptStudents() {
  const select = $("#transcript-student");
  if (!select) return;
  const currentValue = select.value;
  select.innerHTML = "";
  select.append(h("option", { value: "", text: "请选择学生" }));
  (optionData.students || []).forEach(student => {
    select.append(h("option", {
      value: student.id,
      text: `${student.name}（${student.student_no || "编号" + student.id}）`,
    }));
  });
  select.value = currentValue;
  select.onchange = () => {
    if (select.value) {
      loadTranscript().catch(error => setStatus(error.message));
    }
  };
}

async function loadTranscript() {
  const select = $("#transcript-student");
  const root = $("#transcript-root");
  if (!select || !root) return;

  const studentId = select.value;
  if (!studentId) {
    setStatus("请先选择学生。");
    return;
  }

  const data = await api(`/api/transcript?student_id=${encodeURIComponent(studentId)}`);
  const student = data.student;
  const summary = data.summary;
  root.innerHTML = "";

  root.append(h("section", { class: "card" }, [
    h("div", { class: "card-title" }, [
      h("div", { class: "card-title-left" }, [
        h("span", { class: "accent" }),
        h("span", { text: `${student.name} 的成绩单` }),
      ]),
      h("div", { class: "search-box" }, [
        h("button", {
          class: "btn-neutral btn-small",
          type: "button",
          text: "打印成绩单",
          onclick: () => window.print(),
        }),
        h("button", {
          class: "btn-neutral btn-small",
          type: "button",
          text: "导出 CSV",
          onclick: () => downloadCsv(
            `/api/transcript/export?student_id=${encodeURIComponent(studentId)}`,
            `成绩单_${student.name}.csv`
          ).catch(error => showToast(error.message, "error")),
        }),
      ]),
    ]),
    h("div", { class: "transcript-info" }, [
      h("span", { text: `学号：${student.student_no || "未填写"}` }),
      h("span", { text: `班级：${student.class_name || "未分配"}` }),
      h("span", { text: `专业：${student.major_name || "未设置"}` }),
      h("span", { text: `学籍状态：${student.status}` }),
    ]),
  ]));

  root.append(statCard("学业汇总", [
    { label: "选课总数", value: summary.total_courses, sub: "条选课记录" },
    { label: "通过门数", value: summary.passed_courses, sub: "总评 ≥ 60" },
    {
      label: "已获学分",
      value: summary.earned_credits,
      sub: `已修 ${summary.attempted_credits} 学分`,
    },
    {
      label: "平均总评",
      value: summary.average_score === null ? "—" : summary.average_score,
      sub: "百分制",
    },
    {
      label: "平均绩点",
      value: summary.gpa === null ? "—" : summary.gpa,
      sub: "4.0 制",
    },
  ]));

  const tableCard = h("section", { class: "card" });
  tableCard.append(h("div", { class: "card-title" }, [
    h("div", { class: "card-title-left" }, [
      h("span", { class: "accent" }),
      h("span", { text: "课程成绩明细" }),
    ]),
  ]));

  const tableWrap = h("div", { class: "table-wrap" });
  const table = h("table");
  const headRow = h("tr");
  ["学期", "课程编号", "课程名称", "学分", "类型", "平时", "考试", "总评", "绩点", "状态"]
    .forEach(title => headRow.append(h("th", { text: title })));
  const thead = h("thead", {}, [headRow]);
  const tbody = h("tbody");

  if (!data.records.length) {
    tbody.append(h("tr", {}, [
      h("td", { class: "empty", colspan: 10, text: "该学生暂无选课记录。" }),
    ]));
  } else {
    data.records.forEach(record => {
      tbody.append(h("tr", {}, [
        h("td", { text: record.semester }),
        h("td", { text: record.course_no }),
        h("td", { class: "wrap-cell", text: record.course_name }),
        h("td", { text: record.credit }),
        h("td", { text: record.course_type }),
        h("td", { text: record.usual_score === null ? "" : record.usual_score }),
        h("td", { text: record.exam_score === null ? "" : record.exam_score }),
        h("td", { text: record.final_score === null ? "" : record.final_score }),
        h("td", { text: record.gpa === null ? "" : record.gpa }),
        h("td", { text: record.status }),
      ]));
    });
  }

  table.append(thead, tbody);
  tableWrap.append(table);
  tableCard.append(tableWrap);
  root.append(tableCard);
  setStatus(`已加载 ${student.name} 的成绩单，共 ${data.records.length} 条记录`);
}

function statCard(title, items) {
  return h("section", { class: "card" }, [
    h("div", { class: "card-title" }, [
      h("div", { class: "card-title-left" }, [
        h("span", { class: "accent" }),
        h("span", { text: title }),
      ]),
    ]),
    h("div", { class: "stat-grid" }, items.map(item =>
      h("div", { class: "stat-card" }, [
        h("div", { class: "stat-label", text: item.label }),
        h("div", { class: "stat-value", text: String(item.value) }),
        h("div", { class: "stat-sub", text: item.sub || "" }),
      ])
    )),
  ]);
}

function barPanel(title, items, labelKey, unit) {
  const maxValue = Math.max(1, ...items.map(item => Number(item.count) || 0));
  const body = h("div", { class: "panel-body" });

  if (!items.length) {
    body.append(h("div", { class: "empty", text: "暂无数据" }));
  } else {
    items.forEach(item => {
      const count = Number(item.count) || 0;
      const width = Math.max(4, Math.round(count / maxValue * 100));
      body.append(h("div", { class: "bar-row" }, [
        h("div", { class: "bar-label", text: item[labelKey] }),
        h("div", { class: "bar-track" }, [
          h("div", { class: "bar-fill", style: { width: `${width}%` } }),
        ]),
        h("div", { class: "bar-value", text: `${count} ${unit}` }),
      ]));
    });
  }

  return h("section", { class: "card" }, [
    h("div", { class: "card-title" }, [
      h("div", { class: "card-title-left" }, [
        h("span", { class: "accent" }),
        h("span", { text: title }),
      ]),
    ]),
    body,
  ]);
}

function chartCard(title, body) {
  return h("section", { class: "card" }, [
    h("div", { class: "card-title" }, [
      h("div", { class: "card-title-left" }, [
        h("span", { class: "accent" }),
        h("span", { text: title }),
      ]),
    ]),
    body,
  ]);
}

function donutPanel(title, items, labelKey, unit) {
  const total = items.reduce((sum, item) => sum + (Number(item.count) || 0), 0);
  const body = h("div", { class: "panel-body" });

  if (!items.length || total <= 0) {
    body.append(h("div", { class: "empty", text: "暂无数据" }));
    return chartCard(title, body);
  }

  const radius = 46;
  const circumference = 2 * Math.PI * radius;
  const svg = svgEl("svg", {
    class: "chart-svg chart-donut",
    viewBox: "0 0 120 120",
    role: "img",
    "aria-label": title,
  });
  svg.append(svgEl("circle", {
    class: "donut-track",
    cx: 60, cy: 60, r: radius, fill: "none", "stroke-width": 14,
  }));

  const legend = h("div", { class: "chart-legend" });
  let offset = 0;
  items.forEach((item, index) => {
    const value = Number(item.count) || 0;
    if (value <= 0) return;
    const length = (value / total) * circumference;
    svg.append(svgEl("circle", {
      class: `donut-slice slice-${index % 6}`,
      cx: 60, cy: 60, r: radius, fill: "none", "stroke-width": 14,
      "stroke-dasharray": `${length} ${circumference - length}`,
      "stroke-dashoffset": -offset,
      transform: "rotate(-90 60 60)",
    }));
    offset += length;
    const percent = Math.round(value / total * 1000) / 10;
    legend.append(h("div", { class: "legend-item" }, [
      h("span", { class: `legend-swatch slice-bg-${index % 6}` }),
      h("span", { text: item[labelKey] || "未分类" }),
      h("span", { class: "legend-value", text: `${value} ${unit} · ${percent}%` }),
    ]));
  });

  svg.append(svgEl("text", {
    x: 60, y: 58, "text-anchor": "middle", class: "donut-total", text: total,
  }));
  svg.append(svgEl("text", {
    x: 60, y: 73, "text-anchor": "middle", class: "donut-unit", text: `总计（${unit}）`,
  }));

  body.append(h("div", { class: "donut-wrap" }, [svg, legend]));
  return chartCard(title, body);
}

function trendPanel(title, items) {
  const body = h("div", { class: "panel-body" });

  if (!items.length) {
    body.append(h("div", { class: "empty", text: "暂无数据" }));
    return chartCard(title, body);
  }

  const width = 340;
  const height = 170;
  const left = 34;
  const right = 14;
  const top = 14;
  const bottom = 30;
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;
  const svg = svgEl("svg", {
    class: "chart-svg chart-line",
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": title,
  });

  [0, 25, 50, 75, 100].forEach(value => {
    const y = top + plotHeight - (value / 100) * plotHeight;
    svg.append(svgEl("line", {
      class: "chart-grid", x1: left, y1: y, x2: width - right, y2: y,
    }));
    svg.append(svgEl("text", {
      class: "chart-axis-text", x: left - 6, y: y + 3,
      "text-anchor": "end", text: value,
    }));
  });

  const step = items.length > 1 ? plotWidth / (items.length - 1) : 0;
  const pointX = index => (
    items.length > 1 ? left + step * index : left + plotWidth / 2
  );
  const pointY = value => (
    top + plotHeight - (Math.max(0, Math.min(100, value)) / 100) * plotHeight
  );

  items.forEach((item, index) => {
    svg.append(svgEl("text", {
      class: "chart-axis-text",
      x: pointX(index),
      y: height - 10,
      "text-anchor": "middle",
      text: String(item.semester || "").slice(2),
    }));
  });

  const scorePoints = [];
  const passPoints = [];
  items.forEach((item, index) => {
    const x = pointX(index);
    if (item.avg_final !== null && item.avg_final !== undefined) {
      const y = pointY(Number(item.avg_final));
      scorePoints.push(`${x},${y}`);
      svg.append(svgEl("circle", {
        class: "line-dot-score", cx: x, cy: y, r: 3,
      }));
    }
    const passValue = Number(item.pass_rate);
    if (Number.isFinite(passValue)) {
      const y = pointY(passValue);
      passPoints.push(`${x},${y}`);
      svg.append(svgEl("circle", {
        class: "line-dot-pass", cx: x, cy: y, r: 3,
      }));
    }
  });
  if (scorePoints.length > 1) {
    svg.append(svgEl("polyline", {
      class: "line-series score", points: scorePoints.join(" "),
    }));
  }
  if (passPoints.length > 1) {
    svg.append(svgEl("polyline", {
      class: "line-series pass", points: passPoints.join(" "),
    }));
  }

  const legend = h("div", { class: "chart-line-legend" }, [
    h("span", { class: "legend-item" }, [
      h("span", { class: "legend-swatch slice-bg-0" }),
      h("span", { text: "平均总评" }),
    ]),
    h("span", { class: "legend-item" }, [
      h("span", { class: "legend-swatch slice-bg-1" }),
      h("span", { text: "及格率（%）" }),
    ]),
  ]);

  const table = h("table", { class: "mini-table" });
  const headRow = h("tr");
  ["学期", "选课数", "平均总评", "及格率"].forEach(text => {
    headRow.append(h("th", { text }));
  });
  const tbody = h("tbody");
  items.forEach(item => {
    tbody.append(h("tr", {}, [
      h("td", { text: item.semester }),
      h("td", { text: `${item.count} 条` }),
      h("td", { text: item.avg_final === null ? "—" : item.avg_final }),
      h("td", { text: `${item.pass_rate}%` }),
    ]));
  });
  table.append(h("thead", {}, [headRow]), tbody);
  body.append(legend, svg, table);
  return chartCard(title, body);
}

async function seedMockData() {
  if (!confirm("将生成 100 名模拟学生，分配到班级并生成选课与成绩记录，是否继续？")) {
    return;
  }
  try {
    setStatus("正在生成模拟数据，请稍候……");
    const result = await api("/api/mock/seed", { method: "POST" });
    await loadDashboard();
    const message = `模拟数据生成完成：本次新增学生 ${result.students_created} 名、班级 ${result.classes_created} 个、选课 ${result.enrollments_created} 条；当前共 ${result.students_total} 名学生、${result.enrollments_total} 条选课。`;
    setStatus(message);
    alert(message);
  } catch (error) {
    setStatus(error.message);
    alert(error.message);
  }
}

async function cleanMockData() {
  if (!confirm("将删除全部 MOCK2026 开头的模拟学生、其选课记录及种子创建的空模拟班级（已绑定登录账号的学生会跳过，删除前自动备份），是否继续？")) {
    return;
  }
  try {
    setStatus("正在清除模拟数据，请稍候……");
    const result = await api("/api/mock/clean", { method: "POST" });
    await loadDashboard();
    let message = `模拟数据清除完成：删除学生 ${result.students_deleted} 名、选课 ${result.enrollments_deleted} 条、空班级 ${result.classes_deleted} 个。`;
    if (result.students_skipped > 0) {
      message += `跳过已绑定账号的学生 ${result.students_skipped} 名。`;
    }
    if (result.backup_file) {
      message += `\n清理前备份：${result.backup_file}`;
    }
    setStatus(message);
    alert(message);
  } catch (error) {
    setStatus(error.message);
    alert(error.message);
  }
}

async function loadDashboard() {
  const root = $("#dashboard-root");
  if (!root) return;

  const data = await api("/api/stats");
  root.innerHTML = "";

  if (isAdmin()) {
    root.append(h("section", { class: "card" }, [
      h("div", { class: "card-title" }, [
        h("div", { class: "card-title-left" }, [
          h("span", { class: "accent" }),
          h("span", { text: "演示数据" }),
        ]),
        h("div", { class: "search-box" }, [
          h("span", { text: "一键生成 100 名模拟学生、对应班级与选课成绩" }),
          h("button", {
            class: "btn-primary btn-small",
            type: "button",
            text: "生成模拟数据",
            onclick: () => seedMockData(),
          }),
          h("button", {
            class: "btn-danger btn-small",
            type: "button",
            text: "清除模拟数据",
            onclick: () => cleanMockData(),
          }),
        ]),
      ]),
    ]));
  }

  try {
    const announcementData = await api("/api/announcements?page_size=3");
    const items = announcementData.items || [];
    if (items.length) {
      root.append(h("section", { class: "card" }, [
        h("div", { class: "card-title" }, [
          h("div", { class: "card-title-left" }, [
            h("span", { class: "accent" }),
            h("span", { text: "最新公告" }),
          ]),
        ]),
        h("div", { id: "dashboard-announcements" }),
      ]));
      renderAnnouncementList($("#dashboard-announcements"), items);
    }
  } catch (_error) {
    // 公告加载失败不影响看板其他数据展示。
  }

  const counts = data.counts;
  root.append(statCard("数据概览", [
    { label: "专业总数", value: counts.majors, sub: "个专业" },
    { label: "班级总数", value: counts.classes, sub: "个班级" },
    { label: "学生总数", value: counts.students, sub: "名学生" },
    { label: "课程总数", value: counts.courses, sub: "门课程" },
    { label: "选课记录", value: counts.enrollments, sub: "条选课" },
  ]));

  const scores = data.scores;
  root.append(statCard("成绩概览", [
    {
      label: "平均总评",
      value: scores.avg_final === null ? "—" : scores.avg_final,
      sub: `已录成绩 ${scores.scored_count} 条`,
    },
    {
      label: "最高总评",
      value: scores.max_final === null ? "—" : scores.max_final,
      sub: "分",
    },
    {
      label: "最低总评",
      value: scores.min_final === null ? "—" : scores.min_final,
      sub: "分",
    },
    { label: "及格率", value: `${scores.pass_rate}%`, sub: "总评 ≥ 60 分" },
  ]));

  root.append(h("div", { class: "panel-grid" }, [
    barPanel("成绩分段分布", data.score_distribution, "segment", "条"),
    trendPanel("学期成绩趋势", data.semester_trend),
  ]));

  root.append(h("div", { class: "panel-grid" }, [
    donutPanel("学籍状态分布", data.students_by_status, "status", "人"),
    donutPanel("选课状态分布", data.enrollments_by_status, "status", "条"),
    donutPanel("课程类型分布", data.courses_by_type, "course_type", "门"),
    barPanel("专业学生分布", data.students_by_major, "major_name", "人"),
  ]));
  root.append(barPanel("选课人数 Top 课程", data.top_courses, "course_name", "人"));

  setStatus("统计数据已更新");
}

function renderAnnouncementList(root, items) {
  if (!root) return;
  root.innerHTML = "";
  const list = h("div", { class: "announcement-list" });

  if (!items.length) {
    list.append(h("div", { class: "empty", text: "暂无公告。" }));
  } else {
    items.forEach(item => {
      const targetClass = item.target_role === "student"
        ? "student"
        : (item.target_role === "teacher" ? "teacher" : "");
      const badges = [];
      if (item.pinned) {
        badges.push(h("span", { class: "badge pinned", text: "置顶" }));
      }
      badges.push(h("span", {
        class: `badge ${targetClass}`.trim(),
        text: item.target_class_id
          ? `班级：${item.class_name || "编号 " + item.target_class_id}`
          : (item.target_label || "全体"),
      }));

      list.append(h("article", { class: "announcement-item" }, [
        h("div", { class: "announcement-head" }, [
          h("span", { class: "announcement-title", text: item.title }),
          ...badges,
          h("span", {
            class: "announcement-meta",
            text: `${item.publisher_name || "系统"} · ${formatDateTime(item.created_at)}`,
          }),
        ]),
        h("div", { class: "announcement-content", text: item.content || "" }),
      ]));
    });
  }

  root.append(list);
}

async function loadMyAnnouncements() {
  const root = $("#my-announcements-root");
  if (!root) return;
  const data = await api("/api/announcements?page_size=20");
  const items = data.items || [];
  renderAnnouncementList(root, items);
  setStatus(`已加载 ${items.length} 条教学公告。`);
}

function renderStudentModule() {
  const content = $("#content");
  content.innerHTML = "";

  if (currentModule === "my-announcements") {
    content.append(h("section", { class: "card" }, [
      h("div", { class: "card-title" }, [
        h("div", { class: "card-title-left" }, [
          h("span", { class: "accent" }),
          h("span", { text: "教学公告" }),
        ]),
      ]),
      h("div", { id: "my-announcements-root" }, [
        h("div", { class: "empty", text: "正在加载公告……" }),
      ]),
    ]));
    return;
  }

  if (currentModule === "my-enrollment") {
    content.append(
      h("section", { class: "card" }, [
        h("div", { class: "card-title" }, [
          h("div", { class: "card-title-left" }, [
            h("span", { class: "accent" }),
            h("span", { text: "选课时间窗" }),
          ]),
        ]),
        h("div", { id: "my-enrollment-window-root" }, [
          h("div", { class: "empty", text: "正在加载选课状态……" }),
        ]),
      ]),
      h("section", { class: "card" }, [
        h("div", { class: "card-title" }, [
          h("div", { class: "card-title-left" }, [
            h("span", { class: "accent" }),
            h("span", { text: "可选课程" }),
          ]),
        ]),
        h("div", { id: "my-enrollment-courses-root" }, [
          h("div", { class: "empty", text: "正在加载可选课程……" }),
        ]),
      ])
    );
    return;
  }

  if (currentModule === "my-transcript") {
    content.append(h("section", { class: "card" }, [
      h("div", { class: "card-title" }, [
        h("div", { class: "card-title-left" }, [
          h("span", { class: "accent" }),
          h("span", { text: "我的成绩单" }),
        ]),
        h("div", { class: "search-box" }, [
          h("button", {
            class: "btn-neutral btn-small",
            type: "button",
            text: "打印成绩单",
            onclick: () => window.print(),
          }),
          h("button", {
            class: "btn-neutral btn-small",
            type: "button",
            text: "导出 CSV",
            onclick: () => downloadCsv("/api/my/transcript/export", "my_transcript.csv")
              .catch(error => showToast(error.message, "error")),
          }),
        ]),
      ]),
      h("div", { id: "my-transcript-root" }, [
        h("div", { class: "empty", text: "正在加载成绩单……" }),
      ]),
    ]));
    return;
  }

  content.append(
    h("section", { class: "card" }, [
      h("div", { class: "card-title" }, [
        h("div", { class: "card-title-left" }, [
          h("span", { class: "accent" }),
          h("span", { text: "我的基本信息" }),
        ]),
      ]),
      h("div", { id: "my-profile-root" }, [
        h("div", { class: "empty", text: "正在加载个人信息……" }),
      ]),
    ]),
    h("section", { class: "card" }, [
      h("div", { class: "card-title" }, [
        h("div", { class: "card-title-left" }, [
          h("span", { class: "accent" }),
          h("span", { text: "我的选课记录" }),
        ]),
      ]),
      h("div", { id: "my-enrollments-root" }, [
        h("div", { class: "empty", text: "正在加载选课记录……" }),
      ]),
    ])
  );
}

function renderMyEnrollmentTable(root, records) {
  const tableWrap = h("div", { class: "table-wrap" });
  const table = h("table");
  const headRow = h("tr");
  ["学期", "课程编号", "课程名称", "平时", "考试", "总评", "状态"]
    .forEach(title => headRow.append(h("th", { text: title })));
  const tbody = h("tbody");

  if (!records.length) {
    tbody.append(h("tr", {}, [
      h("td", { class: "empty", colspan: 7, text: "暂无选课记录。" }),
    ]));
  } else {
    records.forEach(item => {
      tbody.append(h("tr", {}, [
        h("td", { text: item.semester }),
        h("td", { text: item.course_no }),
        h("td", { class: "wrap-cell", text: item.course_name }),
        h("td", { text: item.usual_score === null ? "" : item.usual_score }),
        h("td", { text: item.exam_score === null ? "" : item.exam_score }),
        h("td", { text: item.final_score === null ? "" : item.final_score }),
        h("td", { text: item.status }),
      ]));
    });
  }

  table.append(h("thead", {}, [headRow]), tbody);
  tableWrap.append(table);
  root.append(tableWrap);
}

async function loadMyOverview() {
  const profileRoot = $("#my-profile-root");
  const enrollmentRoot = $("#my-enrollments-root");
  const [profileData, enrollmentData] = await Promise.all([
    api("/api/my/profile"),
    api("/api/my/enrollments"),
  ]);
  const student = profileData.student;

  profileRoot.innerHTML = "";
  profileRoot.append(h("div", { class: "transcript-info" }, [
    h("span", { text: `姓名：${student.name || ""}` }),
    h("span", { text: `学号：${student.student_no || "未填写"}` }),
    h("span", { text: `班级：${student.class_name || "未分配"}` }),
    h("span", { text: `专业：${student.major_name || "未设置"}` }),
    h("span", { text: `学籍状态：${student.status}` }),
  ]));

  enrollmentRoot.innerHTML = "";
  renderMyEnrollmentTable(enrollmentRoot, enrollmentData.items || []);
  setStatus(`已加载本人信息和 ${enrollmentData.total || 0} 条选课记录。`);
}

async function loadMyTranscript() {
  const root = $("#my-transcript-root");
  const data = await api("/api/my/transcript");
  const student = data.student;
  const summary = data.summary;
  root.innerHTML = "";

  root.append(h("div", { class: "transcript-info" }, [
    h("span", { text: `姓名：${student.name}` }),
    h("span", { text: `学号：${student.student_no || "未填写"}` }),
    h("span", { text: `班级：${student.class_name || "未分配"}` }),
    h("span", { text: `专业：${student.major_name || "未设置"}` }),
  ]));

  root.append(statCard("学业汇总", [
    { label: "选课总数", value: summary.total_courses, sub: "条记录" },
    { label: "通过门数", value: summary.passed_courses, sub: "总评 ≥ 60" },
    { label: "已获学分", value: summary.earned_credits, sub: `已修 ${summary.attempted_credits}` },
    { label: "平均总评", value: summary.average_score === null ? "—" : summary.average_score, sub: "百分制" },
    { label: "平均绩点", value: summary.gpa === null ? "—" : summary.gpa, sub: "4.0 制" },
  ]));

  const tableWrap = h("div", { class: "table-wrap" });
  const table = h("table");
  const headRow = h("tr");
  ["学期", "课程编号", "课程名称", "学分", "类型", "平时", "考试", "总评", "绩点", "状态"]
    .forEach(title => headRow.append(h("th", { text: title })));
  const tbody = h("tbody");

  if (!data.records.length) {
    tbody.append(h("tr", {}, [
      h("td", { class: "empty", colspan: 10, text: "暂无成绩记录。" }),
    ]));
  } else {
    data.records.forEach(record => {
      tbody.append(h("tr", {}, [
        h("td", { text: record.semester }),
        h("td", { text: record.course_no }),
        h("td", { class: "wrap-cell", text: record.course_name }),
        h("td", { text: record.credit }),
        h("td", { text: record.course_type }),
        h("td", { text: record.usual_score === null ? "" : record.usual_score }),
        h("td", { text: record.exam_score === null ? "" : record.exam_score }),
        h("td", { text: record.final_score === null ? "" : record.final_score }),
        h("td", { text: record.gpa === null ? "" : record.gpa }),
        h("td", { text: record.status }),
      ]));
    });
  }

  table.append(h("thead", {}, [headRow]), tbody);
  tableWrap.append(table);
  root.append(tableWrap);
  setStatus(`已加载本人成绩单，共 ${data.records.length} 条记录。`);
}

function renderEnrollmentWindowStatus(root, windowInfo) {
  if (!root) return;
  root.innerHTML = "";
  root.append(h("div", { class: "transcript-info" }, [
    h("span", {
      class: `badge ${windowInfo.open ? "teacher" : "pinned"}`,
      text: windowInfo.open ? "选课开放中" : "选课未开放",
    }),
    h("span", { text: `学期：${windowInfo.semester || "—"}` }),
    h("span", {
      text: `开始：${windowInfo.start ? windowInfo.start.replace("T", " ") : "未设置"}`,
    }),
    h("span", {
      text: `结束：${windowInfo.end ? windowInfo.end.replace("T", " ") : "未设置"}`,
    }),
  ]));
  root.append(h("div", { class: "transcript-info" }, [
    h("span", { text: windowInfo.message || "" }),
    h("span", {
      class: "announcement-meta",
      text: `服务器时间：${windowInfo.server_time || "—"}`,
    }),
  ]));
}

async function loadMyEnrollmentPage() {
  const windowRoot = $("#my-enrollment-window-root");
  const coursesRoot = $("#my-enrollment-courses-root");
  if (!windowRoot || !coursesRoot) return;
  const data = await api("/api/my/available-courses");
  const windowInfo = data.window || {};
  renderEnrollmentWindowStatus(windowRoot, windowInfo);
  renderMyCourseTable(
    coursesRoot,
    data.items || [],
    windowInfo,
    data.student_status
  );
  setStatus(windowInfo.message || `已加载 ${(data.items || []).length} 门可选课程。`);
}

function renderMyCourseTable(root, courses, windowInfo, studentStatus) {
  root.innerHTML = "";
  const tableWrap = h("div", { class: "table-wrap" });
  const table = h("table");
  const headRow = h("tr");
  ["课程编号", "课程名称", "类型", "学分", "学时", "已选/容量", "余量", "状态", "操作"]
    .forEach(title => headRow.append(h("th", { text: title })));
  const tbody = h("tbody");

  if (!courses.length) {
    tbody.append(h("tr", {}, [
      h("td", {
        class: "empty",
        colspan: 9,
        text: "当前没有可选课程，请联系管理员检查专业与课程设置。",
      }),
    ]));
  } else {
    courses.forEach(course => {
      const capacity = Number(course.capacity ?? 60);
      const enrolledCount = Number(course.enrolled_count ?? 0);
      const remaining = Number.isFinite(Number(course.remaining))
        ? Number(course.remaining)
        : Math.max(0, capacity - enrolledCount);
      const full = remaining <= 0;

      let actionCell;
      if (course.enrolled) {
        const canDrop = windowInfo.open && course.enrollment_status === "已选课";
        actionCell = h("td", { class: "row-actions" }, [
          canDrop
            ? h("button", {
              class: "btn-danger btn-small",
              type: "button",
              text: "退课",
              onclick: () => selfDropCourse(course),
            })
            : h("span", {
              class: "readonly-tag",
              text: course.enrollment_status || "已选",
            }),
        ]);
      } else {
        actionCell = h("td", { class: "row-actions" }, [
          h("button", {
            class: "btn-primary btn-small",
            type: "button",
            text: full ? "已满" : "选课",
            disabled: windowInfo.open && !full ? null : "disabled",
            onclick: () => selfEnrollCourse(course),
          }),
        ]);
      }

      let statusText = "未选";
      if (course.enrolled) {
        statusText = `已选（${course.enrollment_status || "已选课"}）`;
      } else if (studentStatus && studentStatus !== "在读") {
        statusText = `学籍${studentStatus}`;
      } else if (full) {
        statusText = "名额已满";
      }

      tbody.append(h("tr", {}, [
        h("td", { text: course.course_no }),
        h("td", { class: "wrap-cell", text: course.course_name }),
        h("td", { text: course.course_type }),
        h("td", { text: course.credit }),
        h("td", { text: course.class_hours }),
        h("td", { text: `${enrolledCount}/${capacity}` }),
        h("td", { text: full ? "0" : String(remaining) }),
        h("td", { text: statusText }),
        actionCell,
      ]));
    });
  }

  table.append(h("thead", {}, [headRow]), tbody);
  tableWrap.append(table);
  root.append(tableWrap);
}

async function selfEnrollCourse(course) {
  try {
    await api("/api/my/enrollments", {
      method: "POST",
      body: { course_id: course.id },
    });
    showToast(`选课成功：${course.course_name}`, "success");
    await loadMyEnrollmentPage();
  } catch (error) {
    setStatus(error.message);
    showToast(error.message, "error");
  }
}

async function selfDropCourse(course) {
  if (!confirm(`确认退选课程“${course.course_name}”吗？`)) return;
  try {
    await api(`/api/my/enrollments/${course.enrollment_id}`, {
      method: "DELETE",
    });
    showToast(`已退课：${course.course_name}`, "success");
    await loadMyEnrollmentPage();
  } catch (error) {
    setStatus(error.message);
    showToast(error.message, "error");
  }
}

function renderEnrollmentSettingsModule(content) {
  content.append(
    h("section", { class: "card" }, [
      h("div", { class: "card-title" }, [
        h("div", { class: "card-title-left" }, [
          h("span", { class: "accent" }),
          h("span", { text: "选课时间窗设置" }),
        ]),
      ]),
      h("div", { class: "form-grid" }, [
        h("div", { class: "form-group" }, [
          h("label", { for: "enrollment-setting-open", text: "是否开放选课" }),
          h("select", { id: "enrollment-setting-open" }, [
            h("option", { value: "0", text: "关闭" }),
            h("option", { value: "1", text: "开放" }),
          ]),
        ]),
        h("div", { class: "form-group" }, [
          h("label", { for: "enrollment-setting-semester", text: "选课学期" }),
          h("input", {
            id: "enrollment-setting-semester",
            type: "text",
            placeholder: `留空默认 ${currentSemester()}，如 2026-2027-1`,
          }),
        ]),
        h("div", { class: "form-group" }, [
          h("label", { for: "enrollment-setting-start", text: "开始时间（可选）" }),
          h("input", { id: "enrollment-setting-start", type: "datetime-local" }),
        ]),
        h("div", { class: "form-group" }, [
          h("label", { for: "enrollment-setting-end", text: "结束时间（可选）" }),
          h("input", { id: "enrollment-setting-end", type: "datetime-local" }),
        ]),
      ]),
      h("div", { class: "form-actions" }, [
        h("button", {
          class: "btn-primary",
          type: "button",
          text: "保存选课设置",
          onclick: () => saveEnrollmentSettings(),
        }),
        h("button", {
          class: "btn-neutral",
          type: "button",
          text: "刷新状态",
          onclick: () => loadEnrollmentSettings()
            .catch(error => showToast(error.message, "error")),
        }),
      ]),
    ]),
    h("section", { class: "card" }, [
      h("div", { class: "card-title" }, [
        h("div", { class: "card-title-left" }, [
          h("span", { class: "accent" }),
          h("span", { text: "当前选课状态" }),
        ]),
      ]),
      h("div", { id: "enrollment-settings-status" }, [
        h("div", { class: "empty", text: "正在加载选课状态……" }),
      ]),
    ])
  );
}

async function loadEnrollmentSettings() {
  const data = await api("/api/enrollment-settings");
  const settings = data.settings || {};
  const openSelect = $("#enrollment-setting-open");
  if (!openSelect) return;
  openSelect.value = settings.enrollment_open === "1" ? "1" : "0";
  $("#enrollment-setting-semester").value = settings.enrollment_semester || "";
  $("#enrollment-setting-start").value = settings.enrollment_start || "";
  $("#enrollment-setting-end").value = settings.enrollment_end || "";
  renderEnrollmentWindowStatus(
    $("#enrollment-settings-status"),
    data.window || {}
  );
  setStatus("选课设置已加载。");
}

async function saveEnrollmentSettings() {
  try {
    const payload = {
      enrollment_open: $("#enrollment-setting-open").value,
      enrollment_semester: $("#enrollment-setting-semester").value.trim(),
      enrollment_start: $("#enrollment-setting-start").value,
      enrollment_end: $("#enrollment-setting-end").value,
    };
    const data = await api("/api/enrollment-settings", {
      method: "PUT",
      body: payload,
    });
    renderEnrollmentWindowStatus(
      $("#enrollment-settings-status"),
      data.window || {}
    );
    setStatus("选课设置已保存。");
    showToast("选课设置已保存", "success");
  } catch (error) {
    setStatus(error.message);
    showToast(error.message, "error");
  }
}

async function switchModule(key) {
  if (isStudent()) {
    if (!["my-overview", "my-enrollment", "my-transcript", "my-announcements"].includes(key)) {
      key = "my-overview";
    }
    currentModule = key;
    renderTabs();
    renderStudentModule();
    try {
      if (key === "my-transcript") {
        await loadMyTranscript();
      } else if (key === "my-announcements") {
        await loadMyAnnouncements();
      } else if (key === "my-enrollment") {
        await loadMyEnrollmentPage();
      } else {
        await loadMyOverview();
      }
    } catch (error) {
      setStatus(error.message);
      const root = key === "my-transcript"
        ? $("#my-transcript-root")
        : (key === "my-announcements"
          ? $("#my-announcements-root")
          : (key === "my-enrollment"
            ? $("#my-enrollment-courses-root")
            : $("#my-profile-root")));
      if (root) {
        root.innerHTML = "";
        root.append(h("div", { class: "empty error", text: error.message }));
      }
    }
    return;
  }

  if (MODULES[key].adminOnly && !isAdmin()) {
    key = "stats";
  }
  currentModule = key;
  selectedId = null;
  listState = {
    keyword: "", page: 1, pageSize: 10, total: 0,
    sort: "", order: "", filters: {},
  };
  renderTabs();
  renderModule();

  try {
    const config = MODULES[key];
    if (config.dashboard) {
      await loadDashboard();
      return;
    }
    if (config.custom === "transcript") {
      await loadOptions();
      populateTranscriptStudents();
      return;
    }
    if (config.custom === "enrollment-settings") {
      await loadEnrollmentSettings();
      return;
    }
    await loadOptions();
    await loadList();
  } catch (error) {
    setStatus(error.message);
    showToast(error.message, "error");
  }
}

async function bootApp() {
  const me = await api("/api/me");
  currentUser = me.user;
  sessionStorage.setItem("cms_user", JSON.stringify(currentUser));
  loginView.hidden = true;
  appView.hidden = false;
  renderCurrentUser();
  await switchModule(defaultModule());
}

$("#login-form").addEventListener("submit", async event => {
  event.preventDefault();
  const message = $("#login-message");
  const username = $("#login-username").value.trim();
  const password = $("#login-password").value;

  if (!username || !password) {
    message.className = "message error";
    message.textContent = "请输入登录账号和登录密码。";
    return;
  }

  message.className = "message";
  message.textContent = "正在验证账号……";

  try {
    const data = await api("/api/login", {
      method: "POST",
      body: { username, password },
    });

    token = data.token;
    currentUser = data.user;
    sessionStorage.setItem("cms_token", token);
    sessionStorage.setItem("cms_user", JSON.stringify(currentUser));
    if (loginRemember) {
      try {
        if (loginRemember.checked) localStorage.setItem("cms_login_username", username);
        else localStorage.removeItem("cms_login_username");
      } catch (_error) {
        // 本地存储不可用时忽略记住账号。
      }
    }
    message.textContent = "";
    $("#login-password").value = "";
    await bootApp();
  } catch (error) {
    message.className = "message error";
    message.textContent = error.message;
  }
});

$("#logout-button").addEventListener("click", async () => {
  try {
    await api("/api/logout", { method: "POST" });
  } catch (_error) {
    // 即使服务端退出接口失败，也清除本地登录状态。
  }
  token = "";
  currentUser = null;
  sessionStorage.removeItem("cms_token");
  sessionStorage.removeItem("cms_user");
  appView.hidden = true;
  loginView.hidden = false;
  renderCurrentUser();
  $("#login-username").value = loginRemember && loginRemember.checked ? $("#login-username").value.trim() : "";
  $("#login-password").value = "";
  if (loginPasswordInput) {
    loginPasswordInput.type = "password";
    if (loginPasswordToggle) {
      loginPasswordToggle.textContent = "显示";
      loginPasswordToggle.setAttribute("aria-label", "显示密码");
    }
  }
});

$("#change-password-button").addEventListener("click", () => {
  openPasswordModal("self");
});

$("#password-form").addEventListener("submit", submitPasswordForm);
$("#password-cancel-button").addEventListener("click", closePasswordModal);
$("#password-modal").addEventListener("click", event => {
  if (event.target === $("#password-modal")) closePasswordModal();
});

$("#teacher-class-save").addEventListener("click", submitTeacherClasses);
$("#teacher-class-cancel").addEventListener("click", closeTeacherClassModal);
$("#teacher-class-modal").addEventListener("click", event => {
  if (event.target === $("#teacher-class-modal")) closeTeacherClassModal();
});

function warnIfOpenedAsFile() {
  if (window.location.protocol !== "file:") return false;

  const message = $("#login-message");
  message.className = "message error";
  message.replaceChildren();

  message.append(document.createTextNode(
    "当前是直接打开 HTML 文件，无法连接后端。请先运行“启动Web版.bat”，再通过 "
  ));

  const link = document.createElement("a");
  link.href = "http://127.0.0.1:8000";
  link.textContent = "http://127.0.0.1:8000";
  message.append(link);
  message.append(document.createTextNode(" 访问。"));

  $("#login-form button[type='submit']").disabled = true;
  return true;
}

function applyTheme(theme) {
  const isDark = theme === "dark";
  document.documentElement.dataset.theme = isDark ? "dark" : "";
  try {
    localStorage.setItem("cms_theme", isDark ? "dark" : "light");
  } catch (_error) {
    // 本地存储不可用时仅当前会话生效。
  }
  const button = $("#theme-toggle-button");
  if (button) button.textContent = isDark ? "浅色模式" : "深色模式";
  const loginButtonText = $("#login-theme-toggle-text");
  if (loginButtonText) loginButtonText.textContent = isDark ? "浅色模式" : "深色模式";
}

let currentTheme = "light";
try {
  currentTheme = localStorage.getItem("cms_theme") === "dark" ? "dark" : "light";
} catch (_error) {
  currentTheme = "light";
}
applyTheme(currentTheme);

const themeToggleButton = $("#theme-toggle-button");
if (themeToggleButton) {
  themeToggleButton.addEventListener("click", () => {
    applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  });
}

const loginThemeToggleButton = $("#login-theme-toggle");
if (loginThemeToggleButton) {
  loginThemeToggleButton.addEventListener("click", () => {
    applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  });
}

const loginUsernameInput = $("#login-username");
const loginPasswordInput = $("#login-password");
const loginPasswordToggle = $("#login-password-toggle");
if (loginPasswordToggle && loginPasswordInput) {
  loginPasswordToggle.addEventListener("click", () => {
    const showPassword = loginPasswordInput.type === "password";
    loginPasswordInput.type = showPassword ? "text" : "password";
    loginPasswordToggle.textContent = showPassword ? "隐藏" : "显示";
    loginPasswordToggle.setAttribute("aria-label", showPassword ? "隐藏密码" : "显示密码");
    loginPasswordInput.focus();
  });
}

const loginRemember = $("#login-remember");
try {
  const savedUsername = localStorage.getItem("cms_login_username") || "";
  if (savedUsername && loginUsernameInput) {
    loginUsernameInput.value = savedUsername;
    if (loginRemember) loginRemember.checked = true;
  }
} catch (_error) {
  // 本地存储不可用时忽略记住账号。
}

const openedAsFile = warnIfOpenedAsFile();

if (!openedAsFile && token) {
  bootApp().catch(() => handleSessionExpired());
}
