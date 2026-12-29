# OmniView 远程 Docker 部署指南

本文档记录 OmniView 的生产部署方式。**当前正式部署服务器为 `10.66.35.10`（rootless Docker / `appuser`），后续系统更新请直接部署到该服务器**；原服务器 `202.118.208.9` 上的部署保留作历史与回退参考。

## 0. 当前部署（新服务器 10.66.35.10，2026-12-29）

- **访问地址**：`http://10.66.35.10:5173`（健康检查：`http://10.66.35.10:5173/health`）
- **部署日期**：2026-12-29
- **服务器**：`10.66.35.10`（SSH `appuser`，本机已配置公钥免密；`appuser` 无 sudo）
- **Docker**：rootless 模式，部署在 `/u01/docker`，由 `appuser` 的 systemd 用户服务 `docker.service` 管理（已开启 linger，随系统自启）；Docker `29.7.2`、Compose `v5.8.1`
- **部署目录**：`/u01/omniview`（归属 `appuser:appuser`）
- **Compose 文件**：`docker-compose.prod.yml`；Compose 项目名 `omniview`
- **镜像版本**：`1.22.4`（`omniview-backend:1.22.4`、`omniview-frontend:1.22.4`、`omniview-worker:1.22.4`，使用当前本地最新代码构建）
- **基础镜像**：`mysql:8.0.40`、`redis:alpine`
- **容器**：`omniview-mysql`、`omniview-redis`、`omniview-backend`、`omniview-frontend` 以及 14 个 `omniview-worker-*` 容器（switch×2、vcenter×2、f5×1、zdns×2、zdns-ip×2、qax×3、dingjia×2）
- **端口**：仅 `omniview-frontend` 发布宿主机 `5173/tcp`（已由 firewalld 永久放行）；app/MySQL/Redis/Worker 均不发布宿主机端口
- **网络**：`omniview-edge`（frontend ↔ backend）、`omniview-internal`（backend ↔ mysql/redis/workers）
- **数据卷**：`omniview-mysql-data`（MySQL）

### rootless 适配

- `.env` 增加 `DOCKER_SOCK_PATH=/run/user/1000/docker.sock`；`docker-compose.prod.yml` 中 backend 的挂载改为 `${DOCKER_SOCK_PATH:-/var/run/docker.sock}:/var/run/docker.sock:ro`，使备份导出镜像功能在 rootless 下通过 `appuser` 的 Docker socket 正常工作。
- 容器内进程以 root 运行并映射为宿主机 `appuser`（UID 1000），因此 `data/`、`data/uploads`、`data/backup`、`secrets/` 归属 `appuser:appuser` 且权限 700/600 即可正常读写。
- `switchReader/config.json` 是环境相关且被 `.gitignore` 忽略的配置，部署脚本不会上传覆盖，新服务器保留了从旧服务器迁移的原文件。

### 从原服务器迁移的数据

已从 `202.118.208.9` 在线导出并导入当前实时数据（原服务器未修改）：

| 数据 | 数量 |
| --- | --- |
| 用户 | 136 |
| 二级单位 | 453 |
| 资产清单 | 704 |
| 虚拟机清单 | 704 |
| 扫描结果 | 44902 |
| 历史记录 | 616042 |
| 操作日志 | 63092 |
| 椒图服务器 | 175 |
| F5 设备 | 1 |
| 智能 DNS 设备 | 1 |
| 鼎甲备份记录 | 546 |
| 备份历史 | 118 |

同时迁移了：

- `/u01/omniview/.env`（保留原 MySQL/Redis/JWT/Worker Token 等全部配置，追加 `DOCKER_SOCK_PATH`）
- `/u01/omniview/secrets/local_remark.key`（SHA-256 与原服务器一致：`2f23f19e...ea4e969c5`）
- `/u01/omniview/data/backup/`（3 个自动备份包，约 46 MB）
- `/u01/omniview/switchReader/config.json`（原服务器运行时配置）

### 验证结果

- 全部 18 个容器运行正常，backend / mysql / redis `healthy`
- `http://127.0.0.1:5173/health` 与 `http://10.66.35.10:5173/health` 返回 `{"status":"ok"}`，首页返回 200
- 数据表 `users / departments / asset_inventory / vm_inventory / scan_results / history_records / operation_logs / qax_servers / f5_devices / zdns_devices / dingjia_backup_records / backup_history` 行数与原服务器完全一致
- 14 个 Worker 已全部自动注册并 `online`（版本 `1.22.4`，心跳正常）
- 本地备注解密验证通过：`asset_inventory.local_remark` 共 382 条非空密文，抽样使用 `secrets/local_remark.key` 解密成功
- backend 容器内通过挂载的 rootless socket 访问 Docker 成功：`docker version` 返回 `client=27.5.1 server=29.7.2`
- 宿主机仅监听 `5173`（OmniView）、`3000`（SMSServiceConsole）、`3001`（MeetingHub），无 MySQL/Redis/backend 端口暴露
- `/.env`、`/.git/config` 返回 404，`TRACE` 返回 405，安全响应头正常
- 已执行一次 `scripts/deploy-remote.sh --offline --no-build --open-firewall` 更新流程验证，业务数据保持不变

### 首次迁移步骤（已完成，供以后参考）

```bash
# 本地（需要 root 免密登录旧服务器 202.118.208.9）
ssh root@202.118.208.9 'docker exec omniview-mysql sh -c '\''exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --quick --routines --triggers --set-gtid-purged=OFF --default-character-set=utf8mb4 ipam'\''' 2>/dev/null | gzip > old-db.sql.gz
ssh root@202.118.208.9 'cat /u01/omniview/.env' > new.env
echo 'DOCKER_SOCK_PATH=/run/user/1000/docker.sock' >> new.env
ssh root@202.118.208.9 'cat /u01/omniview/secrets/local_remark.key' > local_remark.key
ssh root@202.118.208.9 'cat /u01/omniview/switchReader/config.json' > switch-config.json
ssh root@202.118.208.9 'tar -C /u01/omniview/data -czf - backup uploads' > old-data.tar.gz

# 新服务器（appuser）
ssh appuser@10.66.35.10 'mkdir -p /u01/omniview/data /u01/omniview/secrets /u01/omniview/switchReader'
scp new.env appuser@10.66.35.10:/u01/omniview/.env
scp local_remark.key appuser@10.66.35.10:/u01/omniview/secrets/local_remark.key
scp switch-config.json appuser@10.66.35.10:/u01/omniview/switchReader/config.json
scp old-data.tar.gz appuser@10.66.35.10:/u01/omniview/
ssh appuser@10.66.35.10 'cd /u01/omniview && tar --no-same-owner -xzf old-data.tar.gz -C data && rm old-data.tar.gz && chmod 600 .env secrets/local_remark.key switchReader/config.json && chmod 700 data secrets data/backup data/uploads data/uploads/* && chmod 600 data/backup/*'

# 首次启动空栈后导入数据库（仅首次）
./scripts/deploy-remote.sh --offline
ssh appuser@10.66.35.10 'cd /u01/omniview && docker compose -f docker-compose.prod.yml stop $(docker compose -f docker-compose.prod.yml ps --services | grep -vE "^(mysql|redis)$")'
scp old-db.sql.gz appuser@10.66.35.10:/u01/omniview/local-db.sql.gz
ssh appuser@10.66.35.10 'cd /u01/omniview && gzip -dc local-db.sql.gz | docker compose -f docker-compose.prod.yml exec -T mysql sh -c '"'"'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" ipam'"'"' && rm -f local-db.sql.gz && touch .data-imported && chmod 600 .data-imported && docker compose -f docker-compose.prod.yml up -d --no-build --remove-orphans'
```

## 1. 远程更新部署（后续系统更新）

前置条件：本机已配置 `appuser@10.66.35.10` 公钥免密；本机 Docker 可构建镜像；已具备 `mysql:8.0.40`、`redis:alpine` 镜像（新服务器已加载，首次之后无需重复上传）。

代码更新后，在项目根目录（Git Bash）执行：

```bash
./scripts/deploy-remote.sh --offline
```

脚本会自动：

1. 检查远程 SSH / Docker / Compose 与端口；
2. 读取 `VERSION`，以 `OMNIVIEW_VERSION=<VERSION>` 在本机构建 `backend`、`frontend`、`worker-switch-1`（三个镜像 tag；`--no-build` 可跳过构建）；
3. 打包项目源码上传（排除 `.env`、`data/`、`secrets/`、`docs/`、`backups/`、`switchReader/config.json`、`node_modules/`、`__pycache__` 等）；
4. 保留远程 `.env` 全部密码/密钥，仅更新 `OMNIVIEW_VERSION`、`DOCKER_SOCK_PATH`（rootless 自动为 `/run/user/<uid>/docker.sock`）；
5. `--offline`：上传 `omniview-backend/frontend/worker:<VERSION>` 镜像；`mysql:8.0.40`、`redis:alpine` 仅远程缺失时上传；
6. 远程执行 `docker compose -f docker-compose.prod.yml up -d --no-build --remove-orphans`（不会覆盖 `data/`、`secrets/`、`switchReader/config.json` 和 MySQL 数据卷）；
7. 通过 `http://127.0.0.1:5173/health` 等待健康；
8. 输出容器状态；`--open-firewall` 对非 root 的 `appuser` 仅提示，不中断部署（`5173/tcp` 已放行）。

> 更新前不需要、也不能重新导入数据库；新服务器已写入 `.data-imported` 标记。首次部署与数据迁移见第 0 节。

## 2. 常用运维命令

```bash
ssh appuser@10.66.35.10
systemctl --user status docker.service
cd /u01/omniview
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs --tail=120 backend
docker compose -f docker-compose.prod.yml logs --tail=60 frontend worker-switch-1
curl -fsS http://127.0.0.1:5173/health
```

宿主机端口检查：

```bash
ss -lnt | grep -E ':(3000|3001|5173|3306|6379|8000)\b'   # 仅应有 3000、3001、5173
```

## 3. 备份与恢复

```bash
cd /u01/omniview
mkdir -p backups
docker compose -f docker-compose.prod.yml exec -T mysql sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --quick --routines --triggers --set-gtid-purged=OFF ipam' | gzip > "backups/ipam-$(date +%F-%H%M).sql.gz"
cp secrets/local_remark.key "backups/local_remark.key-$(date +%F-%H%M)"
tar -czf "backups/data-$(date +%F-%H%M).tar.gz" data
```

恢复数据库后需重启 backend 与 workers：

```bash
gzip -dc backups/ipam-YYYY-MM-DD-HHMM.sql.gz | docker compose -f docker-compose.prod.yml exec -T mysql sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" ipam'
docker compose -f docker-compose.prod.yml restart backend
```

`secrets/local_remark.key` 必须与数据库同时恢复，否则 `asset_inventory.local_remark` 无法解密；告警短信的阿里云 AccessKey ID/Secret 也使用该本地密钥加密存入 `system_settings`，同样依赖此文件。

## 4. 安全与隔离说明

- 新服务器使用 `appuser` 的 rootless Docker，不需要 root/sudo；
- 仅 `frontend`（nginx）发布宿主机端口 `5173`，nginx 不能解析/访问 mysql、redis、worker；
- 原服务器 `202.118.208.9` 的部署未做修改，保留作回退；确认新服务器稳定后再下线旧部署；
- 新服务器同机还运行 SMSServiceConsole（`3000`）和 MeetingHub（`3001`），端口与 Compose 项目互相隔离。
- 告警短信配置与发送记录：阿里云 AccessKey 使用 `secrets/local_remark.key` 加密存储；发送总开关默认关闭，只有开启后到达每日发送时段才会真实发送；关闭期间仍生成待发送记录，可在「系统运维 → 告警短信」中手动发送。
