#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REMOTE_HOST="${DEPLOY_HOST:-10.66.35.10}"
REMOTE_USER="${DEPLOY_USER:-appuser}"
REMOTE_PATH="${DEPLOY_PATH:-/u01/omniview}"
APP_PORT="${DEPLOY_APP_PORT:-5173}"
COMPOSE_FILE="docker-compose.prod.yml"
VERSION="$(tr -d ' \t\r\n' < "$ROOT_DIR/VERSION")"
BUILD=1
OFFLINE=0
OPEN_FIREWALL=0

usage() {
  cat <<'USAGE'
用法：
  scripts/deploy-remote.sh [选项]

选项：
  --host <IP/域名>       远程服务器，默认 10.66.35.10
  --user <用户>          远程 SSH 用户，默认 appuser（rootless Docker）
  --path <目录>          远程部署目录，默认 /u01/omniview
  --app-port <端口>      前端 nginx 对外端口，默认 5173
  --offline              从本机 docker save 上传所需镜像，远程不访问 Docker Hub
  --no-build             跳过本机构建，直接使用已有本地镜像
  --open-firewall        在远程 firewalld 放行前端端口（非 root 用户无权限时仅提示，不中断部署）
  -h, --help             显示帮助

说明：
  - 版本号读取自项目根目录 VERSION，构建/上传 omniview-{backend,frontend,worker}:<VERSION> 镜像；
  - 只更新应用代码与镜像，不会覆盖远程 .env、data/、secrets/、switchReader/config.json 和 MySQL 数据卷；
  - 首次迁移数据请按 DEPLOY.md 第 0 节手工导入（本脚本不包含 --with-data）。

示例：
  docker compose -f docker-compose.prod.yml build backend frontend worker-switch-1
  scripts/deploy-remote.sh --offline
USAGE
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --host) REMOTE_HOST="${2:?}"; shift 2 ;;
    --user) REMOTE_USER="${2:?}"; shift 2 ;;
    --path) REMOTE_PATH="${2:?}"; shift 2 ;;
    --app-port) APP_PORT="${2:?}"; shift 2 ;;
    --offline) OFFLINE=1; shift ;;
    --no-build) BUILD=0; shift ;;
    --open-firewall) OPEN_FIREWALL=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数：$1" >&2; usage; exit 1 ;;
  esac
done

if [ -z "$VERSION" ]; then
  echo "无法读取 VERSION 文件" >&2
  exit 1
fi
if ! [[ "$APP_PORT" =~ ^[0-9]+$ ]] || [ "$APP_PORT" -lt 1 ] || [ "$APP_PORT" -gt 65535 ]; then
  echo "端口不正确：$APP_PORT" >&2
  exit 1
fi

SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=15 -o ServerAliveCountMax=4)
REMOTE="${REMOTE_USER}@${REMOTE_HOST}"
remote() { ssh "${SSH_OPTS[@]}" "$REMOTE" "$@"; }
upload() { scp "${SSH_OPTS[@]}" "$1" "$REMOTE:$2"; }

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "[1/8] 检查远程连接、Docker 与端口（版本 ${VERSION}）..."
remote "command -v docker >/dev/null && docker compose version >/dev/null && mkdir -p '$REMOTE_PATH'"
if remote "test -f '$REMOTE_PATH/.env'"; then
  echo "  检测到已有远程 .env，按更新部署处理，跳过端口占用预检"
else
  if remote "ss -lnt 2>/dev/null | grep -q ':${APP_PORT} '"; then
    echo "远程端口 ${APP_PORT} 已被占用，请用 --app-port 指定其他端口" >&2
    exit 1
  fi
fi

echo "[2/8] 构建本机镜像..."
export OMNIVIEW_VERSION="$VERSION"
if [ "$BUILD" -eq 1 ]; then
  (cd "$ROOT_DIR" && docker compose -f "$COMPOSE_FILE" build backend frontend worker-switch-1)
else
  echo "  跳过本机构建"
  for image in "omniview-backend:${VERSION}" "omniview-frontend:${VERSION}" "omniview-worker:${VERSION}"; do
    if ! docker image inspect "$image" >/dev/null 2>&1; then
      echo "本机缺少镜像 $image。请先执行 docker compose -f $COMPOSE_FILE build backend frontend worker-switch-1" >&2
      exit 1
    fi
  done
fi

echo "[3/8] 打包应用文件（不包含 .env/data/secrets/backups/docs/switchReader 本地配置）..."
tar -C "$ROOT_DIR" \
  --exclude='./.git' \
  --exclude='./.claude' \
  --exclude='./node_modules' \
  --exclude='./frontend/node_modules' \
  --exclude='./frontend/dist' \
  --exclude='*/__pycache__' \
  --exclude='*.pyc' \
  --exclude='./backend/.env' \
  --exclude='./backend/*.db' \
  --exclude='./backend/*TEMP*' \
  --exclude='./backend/uploads' \
  --exclude='./data' \
  --exclude='./backups' \
  --exclude='./backup_data' \
  --exclude='./uploads' \
  --exclude='./docs' \
  --exclude='./secrets' \
  --exclude='./.env' \
  --exclude='./.env.*' \
  --exclude='./switchReader/config.json' \
  --exclude='./switchReader/.idea' \
  --exclude='./switchReader/*.xlsx' \
  --exclude='./switchReader/*_test.py' \
  --exclude='./tools' \
  --exclude='./*.xlsx' \
  --exclude='./*.log' \
  --exclude='./.tmp*' \
  -czf "$TMP_DIR/app.tar.gz" .
upload "$TMP_DIR/app.tar.gz" "$REMOTE_PATH/app.tar.gz"
remote "cd '$REMOTE_PATH' && tar --no-same-owner -xzf app.tar.gz && rm -f app.tar.gz && mkdir -p data/uploads data/backup secrets && chmod 700 data data/uploads data/backup secrets"

echo "[4/8] 初始化/更新远程 .env ..."
if remote "docker info --format '{{json .SecurityOptions}}' 2>/dev/null | grep -q rootless"; then
  REMOTE_UID="$(remote 'id -u')"
  DOCKER_SOCK_PATH="/run/user/${REMOTE_UID}/docker.sock"
  echo "  检测到远程为 rootless Docker，DOCKER_SOCK_PATH=${DOCKER_SOCK_PATH}"
else
  DOCKER_SOCK_PATH="/var/run/docker.sock"
fi
if ! remote "test -f '$REMOTE_PATH/.env'"; then
  ROOT_PW="$(openssl rand -hex 24)"
  APP_PW="$(openssl rand -hex 24)"
  REDIS_PW="$(openssl rand -hex 24)"
  JWT_SECRET="$(openssl rand -hex 32)"
  WORKER_TOKEN="$(openssl rand -hex 24)"
  ENV_FILE="$TMP_DIR/remote.env"
  umask 077
  cat > "$ENV_FILE" <<ENVEOF
MYSQL_ROOT_PASSWORD=${ROOT_PW}
MYSQL_PASSWORD=${APP_PW}
JWT_SECRET=${JWT_SECRET}
JWT_ALGORITHM=HS256
JWT_EXPIRE_MINUTES=480
REDIS_PASSWORD=${REDIS_PW}
REDIS_URL=redis://:${REDIS_PW}@redis:6379/0
DATABASE_URL=mysql+pymysql://ipam:${APP_PW}@mysql:3306/ipam?charset=utf8mb4
WORKER_TOKEN=${WORKER_TOKEN}
OMNIVIEW_VERSION=${VERSION}
FRONTEND_HOST_PORT=${APP_PORT}
DOCKER_SOCK_PATH=${DOCKER_SOCK_PATH}
ENVEOF
  echo "  生成新的远程 .env（密码不会显示）"
  ssh "${SSH_OPTS[@]}" "$REMOTE" "umask 077; cat > '$REMOTE_PATH/.env' && chmod 600 '$REMOTE_PATH/.env'" < "$ENV_FILE"
  rm -f "$ENV_FILE"
else
  echo "  保留现有 .env 凭据，更新版本与 Docker socket 配置"
  ssh "${SSH_OPTS[@]}" "$REMOTE" "bash -s" <<REMOTE
set -euo pipefail
cd '$REMOTE_PATH'
set_env() {
  key="\$1"; value="\$2"
  if grep -q "^\${key}=" .env; then
    sed -i "s|^\${key}=.*|\${key}=\${value}|" .env
  else
    printf '%s=%s\n' "\$key" "\$value" >> .env
  fi
}
set_env OMNIVIEW_VERSION '$VERSION'
set_env DOCKER_SOCK_PATH '$DOCKER_SOCK_PATH'
grep -q '^FRONTEND_HOST_PORT=' .env || printf 'FRONTEND_HOST_PORT=%s\n' '$APP_PORT' >> .env
chmod 600 .env
REMOTE
fi

if [ "$OFFLINE" -eq 1 ]; then
  echo "[5/8] 准备离线镜像..."
  IMAGES_TO_LOAD=()
  for image in "omniview-backend:${VERSION}" "omniview-frontend:${VERSION}" "omniview-worker:${VERSION}"; do
    if ! docker image inspect "$image" >/dev/null 2>&1; then
      echo "本机缺少镜像 $image。请先构建后再使用 --offline。" >&2
      exit 1
    fi
    IMAGES_TO_LOAD+=("$image")
  done
  for image in mysql:8.0.40 redis:alpine; do
    if remote "docker image inspect '$image' >/dev/null 2>&1"; then
      echo "  远程已有基础镜像 $image，跳过上传"
    else
      if ! docker image inspect "$image" >/dev/null 2>&1; then
        echo "本机缺少镜像 $image，且远程也没有。" >&2
        exit 1
      fi
      IMAGES_TO_LOAD+=("$image")
    fi
  done
  echo "  保存并上传镜像：${IMAGES_TO_LOAD[*]}"
  docker save "${IMAGES_TO_LOAD[@]}" | gzip > "$TMP_DIR/images.tar.gz"
  upload "$TMP_DIR/images.tar.gz" "$REMOTE_PATH/images.tar.gz"
  remote "cd '$REMOTE_PATH' && gzip -dc images.tar.gz | docker load >/dev/null && rm -f images.tar.gz"
else
  echo "[5/8] 在线模式：由远程 docker compose 构建应用镜像"
fi

echo "[6/8] 启动 OmniView 全部服务（MySQL + Redis + backend + frontend + 14 个 Worker）..."
if [ "$OFFLINE" -eq 1 ]; then
  UP_ARGS="up -d --no-build --remove-orphans"
else
  UP_ARGS="up -d --build --remove-orphans"
fi
remote "cd '$REMOTE_PATH' && docker compose -f '$COMPOSE_FILE' $UP_ARGS >/dev/null && echo '  容器已启动'"

echo "[7/8] 等待前端与后端健康..."
HEALTHY=0
for _ in $(seq 1 90); do
  if remote "curl -fsS 'http://127.0.0.1:${APP_PORT}/health' >/dev/null 2>&1"; then
    HEALTHY=1
    break
  fi
  sleep 2
done
if [ "$HEALTHY" -ne 1 ]; then
  echo "服务未在预期时间内健康，请检查：" >&2
  echo "  ssh ${REMOTE} 'cd ${REMOTE_PATH} && docker compose -f ${COMPOSE_FILE} ps && docker compose -f ${COMPOSE_FILE} logs --tail=120 backend frontend'" >&2
  exit 1
fi

echo "[8/8] 防火墙与状态..."
if [ "$OPEN_FIREWALL" -eq 1 ]; then
  FIREWALL_DONE=0
  if remote "systemctl is-active --quiet firewalld"; then
    if remote "firewall-cmd --query-port=${APP_PORT}/tcp >/dev/null 2>&1"; then
      echo "  端口 ${APP_PORT}/tcp 已放行"
      FIREWALL_DONE=1
    elif remote "[ \"\$(id -u)\" -eq 0 ] && firewall-cmd --permanent --add-port=${APP_PORT}/tcp >/dev/null && firewall-cmd --reload >/dev/null"; then
      echo "  已放行 ${APP_PORT}/tcp"
      FIREWALL_DONE=1
    fi
  else
    echo "  firewalld 未运行，跳过"
    FIREWALL_DONE=1
  fi
  if [ "$FIREWALL_DONE" -ne 1 ]; then
    echo "  警告：当前 SSH 用户 ${REMOTE_USER} 无权限修改 firewalld；请以 root 执行：firewall-cmd --permanent --add-port=${APP_PORT}/tcp && firewall-cmd --reload" >&2
  fi
else
  echo "  未自动修改防火墙；如需外部访问，请放行 ${APP_PORT}/tcp"
fi

echo ""
echo "部署完成。"
echo "访问地址：http://${REMOTE_HOST}:${APP_PORT}"
echo "Compose 项目：omniview（${COMPOSE_FILE}）"
echo "镜像版本：${VERSION}"
remote "cd '$REMOTE_PATH' && docker compose -f '$COMPOSE_FILE' ps --format 'table {{.Name}}\t{{.Status}}\t{{.Ports}}'"
