// 页面启动脚本：在样式与主脚本加载前执行，独立成文件以满足 CSP 的 script-src 'self'。
(function () {
  // 提前应用已保存的主题，避免页面闪烁。
  try {
    if (localStorage.getItem("cms_theme") === "dark") {
      document.documentElement.dataset.theme = "dark";
    }
  } catch (_error) {
    // 忽略本地存储不可用的情况。
  }
  // 直接双击本地 HTML 文件时没有后端地址，自动跳转到本机 Web 服务。
  if (window.location.protocol === "file:") {
    window.location.replace("http://127.0.0.1:8000/");
  }
})();
