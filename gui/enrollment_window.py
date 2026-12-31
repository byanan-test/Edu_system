"""选课时间窗：设置校验与开放状态计算（纯函数，便于测试）。"""

from datetime import datetime
import re

SETTING_KEYS = (
    "enrollment_open",
    "enrollment_start",
    "enrollment_end",
    "enrollment_semester",
)

DEFAULT_SETTINGS = {
    "enrollment_open": "0",
    "enrollment_start": "",
    "enrollment_end": "",
    "enrollment_semester": "",
}

SEMESTER_PATTERN = re.compile(r"^\d{4}-\d{4}-[12]$")
INPUT_FORMAT = "%Y-%m-%dT%H:%M"
DISPLAY_FORMAT = "%Y-%m-%d %H:%M"


def default_semester(now=None):
    """按当前日期推算学期，与前端 currentSemester 规则保持一致。"""
    now = now or datetime.now()
    year = now.year
    month = now.month
    if month >= 9:
        return f"{year}-{year + 1}-1"
    if month <= 1:
        return f"{year - 1}-{year}-1"
    return f"{year - 1}-{year}-2"


def normalize_datetime_text(value, label):
    """把常见日期时间写法规范化为 datetime-local 所需的 YYYY-MM-DDTHH:MM。"""
    text = str(value or "").strip()
    if not text:
        return ""
    for pattern in (
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            return datetime.strptime(text, pattern).strftime(INPUT_FORMAT)
        except ValueError:
            continue
    raise ValueError(f"{label}格式不正确，应为 2026-12-31T08:00。")


def parse_setting_datetime(text):
    """解析设置中的时间文本；空值或非法值返回 None。"""
    text = str(text or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, INPUT_FORMAT)
    except ValueError:
        return None


def validate_window_settings(data):
    """校验管理员提交的选课设置并返回规范化字典。"""
    data = data or {}
    raw_open = data.get("enrollment_open", "0")
    open_value = (
        "1"
        if str(raw_open).strip().lower() in ("1", "true", "yes", "on")
        else "0"
    )

    start = normalize_datetime_text(data.get("enrollment_start"), "选课开始时间")
    end = normalize_datetime_text(data.get("enrollment_end"), "选课结束时间")
    if start and end and start >= end:
        raise ValueError("选课结束时间必须晚于开始时间。")

    semester = str(data.get("enrollment_semester") or "").strip()
    if semester and not SEMESTER_PATTERN.fullmatch(semester):
        raise ValueError("选课学期格式不正确，应为 2026-2027-1 或 2026-2027-2。")

    return {
        "enrollment_open": open_value,
        "enrollment_start": start,
        "enrollment_end": end,
        "enrollment_semester": semester,
    }


def evaluate_window(settings, now=None):
    """根据设置与当前时间计算选课窗口状态及提示文案。"""
    now = now or datetime.now()
    settings = settings or {}
    enabled = str(settings.get("enrollment_open", "0")).strip() == "1"
    start_text = str(settings.get("enrollment_start") or "").strip()
    end_text = str(settings.get("enrollment_end") or "").strip()
    start = parse_setting_datetime(start_text)
    end = parse_setting_datetime(end_text)
    semester = (
        str(settings.get("enrollment_semester") or "").strip()
        or default_semester(now)
    )

    is_open = enabled
    if not enabled:
        message = "管理员尚未开放选课。"
    elif start and now < start:
        is_open = False
        message = f"选课将于 {start.strftime(DISPLAY_FORMAT)} 开始。"
    elif end and now > end:
        is_open = False
        message = f"选课已于 {end.strftime(DISPLAY_FORMAT)} 结束。"
    else:
        message = "选课进行中，请在截止时间前完成选课与退课。"

    return {
        "open": is_open,
        "enabled": enabled,
        "start": start_text,
        "end": end_text,
        "semester": semester,
        "message": message,
        "server_time": now.strftime("%Y-%m-%d %H:%M:%S"),
    }
