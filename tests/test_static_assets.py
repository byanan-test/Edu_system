"""静态资源版本号与缓存策略单元测试（使用临时目录，不依赖真实前端文件）。"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from web import static_assets


class StaticAssetTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.web_dir = self.temp_dir.name
        self.write("styles.css", "body { color: #111; }")
        self.write("app.js", "console.log('cms');")
        self.write(
            "index.html",
            '<link rel="stylesheet" href="/styles.css?v=__ASSET_VERSION__">'
            '<script src="/app.js?v=__ASSET_VERSION__"></script>',
        )

    def write(self, name, content):
        path = os.path.join(self.web_dir, name)
        with open(path, "w", encoding="utf-8", newline="\n") as file:
            file.write(content)
        self._bump_mtime(path)

    @staticmethod
    def _bump_mtime(path):
        """显式推进 mtime，避免同一时钟刻度内连续写入导致缓存键不变。"""
        stat = os.stat(path)
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))

    def test_version_is_stable_and_changes_with_content(self):
        version = static_assets.compute_asset_version(self.web_dir)
        self.assertRegex(version, r"^[0-9a-f]{10}$")
        self.assertEqual(version, static_assets.compute_asset_version(self.web_dir))

        # 只改 mtime 不改内容，版本号保持不变
        self._bump_mtime(os.path.join(self.web_dir, "styles.css"))
        self.assertEqual(version, static_assets.compute_asset_version(self.web_dir))

        # 内容变化后版本号随之变化
        self.write("styles.css", "body { color: #222; }")
        changed = static_assets.compute_asset_version(self.web_dir)
        self.assertNotEqual(version, changed)

        self.write("app.js", "console.log('changed');")
        self.assertNotEqual(changed, static_assets.compute_asset_version(self.web_dir))

    def test_load_index_injects_version_and_disables_cache(self):
        version = static_assets.compute_asset_version(self.web_dir)
        body, cache_control = static_assets.load_static("index.html", web_dir=self.web_dir)
        self.assertEqual(cache_control, "no-store")
        html = body.decode("utf-8")
        self.assertIn(f"/styles.css?v={version}", html)
        self.assertIn(f"/app.js?v={version}", html)
        self.assertNotIn("__ASSET_VERSION__", html)

    def test_versioned_asset_is_immutable_others_are_not_cached(self):
        version = static_assets.compute_asset_version(self.web_dir)
        body, cache_control = static_assets.load_static("app.js", version, self.web_dir)
        self.assertEqual(body, b"console.log('cms');")
        self.assertEqual(cache_control, static_assets.CACHE_IMMUTABLE)

        for request_version in (None, "", "stale"):
            _, cache_control = static_assets.load_static("app.js", request_version, self.web_dir)
            self.assertEqual(cache_control, "no-store", request_version)

    def test_missing_file_returns_none(self):
        body, cache_control = static_assets.load_static("missing.css", web_dir=self.web_dir)
        self.assertIsNone(body)
        self.assertEqual(cache_control, "no-store")


if __name__ == "__main__":
    unittest.main()
