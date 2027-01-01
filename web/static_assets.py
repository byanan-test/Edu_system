"""静态资源版本号与缓存策略。

index.html 中的启动脚本、样式、主脚本与图标引用写成 ``?v=__ASSET_VERSION__``，服务端返回 HTML 时
按当前 boot.js、styles.css、app.js 与 favicon.ico 的内容哈希注入真实版本号：文件内容变化 →
资源 URL 变化，浏览器会自然绕过旧缓存。带正确版本号的资源允许长期强缓存，其余静态响应一律 no-store。
"""

import hashlib
import os

ASSET_VERSION_PLACEHOLDER = "?v=__ASSET_VERSION__"
VERSIONED_ASSETS = ("boot.js", "styles.css", "app.js", "favicon.ico")
CACHE_IMMUTABLE = "public, max-age=31536000, immutable"
CACHE_NO_STORE = "no-store"

_version_cache = {}


def compute_asset_version(web_dir):
    """按受版本控制的前端资源内容计算短哈希版本号。

    以文件 mtime 作为缓存键：文件未变化时直接复用上次结果，避免每次请求都读盘。
    """
    paths = [os.path.join(web_dir, name) for name in VERSIONED_ASSETS]
    try:
        signature = tuple(os.stat(path).st_mtime_ns for path in paths)
    except OSError:
        signature = None

    cached = _version_cache.get(web_dir)
    if cached is not None and signature is not None and cached[0] == signature:
        return cached[1]

    digest = hashlib.sha256()
    for path in paths:
        try:
            with open(path, "rb") as file:
                digest.update(file.read())
        except OSError:
            continue
    version = digest.hexdigest()[:10]
    if signature is not None:
        _version_cache[web_dir] = (signature, version)
    return version


def inject_asset_version(html, version):
    """把 HTML 中的版本占位符替换为当前版本号。"""
    return html.replace(ASSET_VERSION_PLACEHOLDER, f"?v={version}")


def cache_control_for(file_name, request_version, current_version):
    """决定静态资源缓存策略。

    HTML 每次都要重新验证，避免继续引用旧版本资源；带当前版本号的 CSS/JS 可长期强缓存；
    未带版本号或版本号已过期的请求直接返回 no-store，防止旧 URL 再次被浏览器缓存。
    """
    if file_name == "index.html":
        return CACHE_NO_STORE
    if request_version and request_version == current_version:
        return CACHE_IMMUTABLE
    return CACHE_NO_STORE


def load_static(file_name, request_version=None, web_dir=None):
    """读取静态文件并决定缓存策略，返回 (响应字节, Cache-Control)；文件不存在返回 (None, no-store)。"""
    web_dir = web_dir or os.path.dirname(os.path.abspath(__file__))
    file_path = os.path.join(web_dir, file_name)
    if not os.path.isfile(file_path):
        return None, CACHE_NO_STORE

    with open(file_path, "rb") as file:
        body = file.read()

    if file_name == "index.html":
        version = compute_asset_version(web_dir)
        html = inject_asset_version(body.decode("utf-8"), version)
        return html.encode("utf-8"), CACHE_NO_STORE

    return body, cache_control_for(file_name, request_version, compute_asset_version(web_dir))
