# Linux + Docker 部署说明

本方案用于在 Linux 服务器上以 Docker Compose 启动 MySQL 8.4 与教务系统 Web 服务。默认只把 Web 端口绑定到服务器回环地址，避免未配置 HTTPS 时直接暴露到公网。

## 1. 服务器准备

```bash
# Ubuntu/Debian 示例
sudo apt-get update
sudo apt-get install -y docker.io docker-compose-plugin
sudo systemctl enable --now docker
```

将项目代码放到服务器，例如 `/opt/student-cms`。

## 2. 配置密码

```bash
cd /opt/student-cms
cp .env.docker.example .env
vi .env
```

至少修改：

- `MYSQL_PASSWORD`：业务数据库账号密码；
- `MYSQL_ROOT_PASSWORD`：MySQL root 密码；
- `ADMIN_PASSWORD`：首次初始化管理员 `admin` 的密码。

`.env` 已被 `.gitignore` 忽略，不要提交真实密码。`ADMIN_PASSWORD` 只在数据库首次初始化、且不存在管理员时生效；已有数据库修改该变量不会重置现有管理员密码。

## 3. 构建并启动

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f web
```

Web 容器健康检查访问 `http://127.0.0.1:8000/api/health`。看到服务启动日志后，可在服务器本机验证：

```bash
curl http://127.0.0.1:8000/api/health
```

预期返回：

```json
{"status":"ok","database":"student_cms"}
```

## 4. 访问方式

### 方式一：SSH 隧道（适合实训演示，最安全）

在本地电脑执行：

```bash
ssh -L 8000:127.0.0.1:8000 用户名@服务器IP
```

然后本地浏览器打开 `http://127.0.0.1:8000`。

### 方式二：Nginx 反向代理 + HTTPS（正式使用）

先保持 `WEB_BIND_ADDRESS=127.0.0.1`，由宿主机 Nginx 监听 80/443 并反向代理到 `127.0.0.1:8000`。域名和证书准备好后，再配置 Certbot 或企业证书。

不建议在没有 HTTPS、防火墙策略和强密码的情况下直接把 `WEB_BIND_ADDRESS=0.0.0.0` 暴露到公网。

## 5. 数据备份与恢复

### 备份

```bash
mkdir -p backups
docker compose exec -T db mysqldump \
  -u root -p"$MYSQL_ROOT_PASSWORD" \
  --single-transaction --routines --triggers \
  student_cms > "backups/student_cms_$(date +%Y%m%d_%H%M%S).sql"
```

生产环境应把备份文件同步到对象存储或另一台服务器，并定期做恢复演练。

### 恢复

```bash
cat backups/某个备份.sql | docker compose exec -T db mysql -u root -p"$MYSQL_ROOT_PASSWORD" student_cms
```

恢复会写入数据，执行前应先备份当前数据库并确认目标环境。

## 6. 更新代码

```bash
git pull
docker compose up -d --build
```

应用启动时会执行幂等建表和兼容迁移。正式环境更新前应先备份数据库，并确认迁移脚本已在测试库验证。

## 7. 当前方案仍需补齐的生产项

当前 Compose 已解决容器运行、数据卷、重启策略、数据库健康检查和回环绑定，但还不是完整生产体系：

1. 运行账号与迁移账号尚未分离：应用账号在业务库内仍有 DDL 权限；
2. 数据库迁移仍是启动时幂等迁移，缺少版本号、回滚脚本和迁移审计；
3. 会话保存在单进程内存中，多副本部署需要改为共享存储；
4. 尚未提供 Nginx/HTTPS、日志采集、监控告警和自动备份定时任务；
5. 初始管理员密码需要在首次登录后再次确认或轮换；
6. 镜像尚未接入 CI 自动构建、漏洞扫描和版本标签。
