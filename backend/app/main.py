import os
import time
import logging.config
from contextlib import asynccontextmanager

# 配置 uvicorn 日志格式（仅在 worker 子进程生效，避免 reloader 父进程重复输出）
logging.config.dictConfig({
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {"format": "%(asctime)s %(levelname)s: %(message)s", "datefmt": "%Y-%m-%d %H:%M:%S"}
    },
    "handlers": {
        "default": {"class": "logging.StreamHandler", "formatter": "default", "stream": "ext://sys.stdout"}
    },
    "loggers": {
        "uvicorn.access": {"level": "INFO", "handlers": ["default"], "propagate": False},
        "uvicorn.error": {"level": "INFO", "handlers": ["default"], "propagate": False},
    }
})
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import Response
from sqlalchemy import inspect, text

from app.database import engine, Base, SessionLocal
from app.models import User, Switch, ScanResult, RouteTable, ScanLog, Subnet, History, VCenter, VMInventory, EsxiHost, Datastore, Department, StaffInfo, ApiConfig, AssetInventory, SharedLink, OperationLog, BackupJob, BackupHistory
from app.models.subnet_subscription import SubnetSubscription
from app.models.subnet_hidden import SubnetHidden
from app.api.router import api_router
from app.services.scheduler_service import start_scheduler, shutdown_scheduler
from app.version import get_version
from app.config import settings


def _drop_created_by_fk():
    """移除设备表中 created_by 外键约束，允许自由删除用户。"""
    tables = ["switches", "vcenters", "f5_devices", "zdns_devices", "qax_devices"]
    try:
        inspector = inspect(engine)
        with engine.connect() as conn:
            for table in tables:
                for fk in inspector.get_foreign_keys(table):
                    if fk.get("constrained_columns") == ["created_by"]:
                        fk_name = fk["name"]
                        conn.execute(text(f"ALTER TABLE {table} DROP FOREIGN KEY {fk_name}"))
                        conn.commit()
    except Exception:
        pass


def _migrate_columns(table_name: str, columns: list[tuple[str, str]]):
    """通用列迁移：检测缺失列并 ALTER TABLE ADD COLUMN。"""
    try:
        inspector = inspect(engine)
        existing = {c["name"] for c in inspector.get_columns(table_name)}
        with engine.connect() as conn:
            for col_name, col_type in columns:
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}"))
                    conn.commit()
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    _drop_created_by_fk()
    # 迁移 vm_inventory 管理字段到 asset_inventory
    try:
        with engine.connect() as conn:
            cnt = conn.execute(text("SELECT COUNT(*) FROM asset_inventory")).scalar()
            if cnt == 0:
                conn.execute(text(
                    "INSERT IGNORE INTO asset_inventory (vm_name, department_id, owner_user_id, claim_status, claimed_by, claimed_at) "
                    "SELECT vm_name, department_id, owner_user_id, COALESCE(claim_status,'unlinked'), claimed_by, claimed_at "
                    "FROM vm_inventory WHERE vm_name IS NOT NULL AND vm_name != ''"
                ))
                conn.commit()
    except Exception:
        pass
    _migrate_columns("vm_inventory", [("provisioned_gb", "FLOAT"), ("used_gb", "FLOAT")])
    _migrate_columns("vm_inventory", [
        ("source_status", "VARCHAR(24) DEFAULT 'active'"),
        ("deleted_in_vcenter_at", "DATETIME"),
        ("last_seen_at", "DATETIME"),
    ])
    # 存量 VM 回填生命周期字段：默认视为正常存在，避免升级后误显示为已删除
    try:
        with engine.connect() as conn:
            conn.execute(text(
                "UPDATE vm_inventory SET source_status = 'active' "
                "WHERE source_status IS NULL OR source_status = ''"
            ))
            conn.execute(text(
                "UPDATE vm_inventory SET last_seen_at = updated_at "
                "WHERE last_seen_at IS NULL"
            ))
            conn.commit()
    except Exception:
        pass
    _migrate_columns("qax_devices", [("last_alert_count", "INTEGER DEFAULT 0")])
    # 虚拟机备份申请表与无需备份标记表
    try:
        from app.models.vm_backup_request import VMBackupRequest
        from app.models.vm_backup_exemption import VMBackupExemption
        Base.metadata.create_all(bind=engine, tables=[VMBackupRequest.__table__, VMBackupExemption.__table__])
    except Exception:
        pass
    # 虚拟机申请流程相关表（供应链联系人、申请单、流程日志）
    try:
        from app.models.vm_application import SupplyChainContact, VMApplication, VMApplicationLog
        Base.metadata.create_all(bind=engine, tables=[
            SupplyChainContact.__table__, VMApplication.__table__, VMApplicationLog.__table__,
        ])
    except Exception:
        pass
    # 告警短信发送事件/记录表
    try:
        from app.models.alert_sms import AlertSmsEvent, AlertSmsEventAlert, AlertSmsRecord
        Base.metadata.create_all(bind=engine, tables=[
            AlertSmsEvent.__table__, AlertSmsEventAlert.__table__, AlertSmsRecord.__table__,
        ])
    except Exception:
        pass
    _migrate_columns("asset_inventory", [("local_remark", "TEXT")])
    # 资产关联唯一索引：防止同一系统重复关联同一资产（先清理历史重复）
    try:
        _idx_names = {i.get("name") for i in inspect(engine).get_indexes("system_asset_links")}
        if "uq_system_asset_link" not in _idx_names:
            with engine.connect() as _conn:
                try:
                    _conn.execute(text(
                        "DELETE a FROM system_asset_links a "
                        "JOIN system_asset_links b ON a.info_system_id=b.info_system_id "
                        "AND a.asset_type=b.asset_type AND a.asset_key=b.asset_key AND a.id>b.id"
                    ))
                    _conn.commit()
                except Exception:
                    _conn.rollback()
                _conn.execute(text(
                    "CREATE UNIQUE INDEX uq_system_asset_link "
                    "ON system_asset_links (info_system_id, asset_type, asset_key)"
                ))
                _conn.commit()
    except Exception:
        pass
    _migrate_columns("datastores", [("mounted_host_count", "INTEGER DEFAULT 0"), ("storage_type", "VARCHAR(16) DEFAULT ''")])
    _migrate_columns("switches", [
        ("last_scan_status", "VARCHAR(16)"),
        ("last_scan_time", "DATETIME"),
        ("last_scan_duration", "FLOAT"),
        ("last_hosts_found", "INTEGER DEFAULT 0"),
        ("last_routes_found", "INTEGER DEFAULT 0"),
        ("last_scan_error", "TEXT"),
    ])
    _migrate_columns("scan_workers", [
        ("capabilities", "JSON"),
        ("current_tasks", "INTEGER DEFAULT 0"),
        ("max_tasks", "INTEGER DEFAULT 4"),
        ("version", "VARCHAR(32) DEFAULT ''"),
    ])
    _migrate_columns("vm_inventory", [
        ("department_id", "INTEGER"),
        ("owner_user_id", "INTEGER"),
        ("claim_status", "VARCHAR(16) DEFAULT 'unlinked'"),
        ("claimed_by", "INTEGER"),
        ("claimed_at", "DATETIME"),
    ])
    _migrate_columns("users", [
        ("gh", "VARCHAR(32)"),
        ("department_id", "INTEGER"),
        ("phone", "VARCHAR(32)"),
        ("mobile", "VARCHAR(32)"),
        ("name", "VARCHAR(128)"),
        ("user_type", "VARCHAR(8) DEFAULT 'internal'"),
        ("company", "VARCHAR(256)"),
        ("contact_person", "VARCHAR(64)"),
        ("notes", "VARCHAR(512)"),
        ("gender", "VARCHAR(4)"),
    ])
    _migrate_columns("info_systems", [
        ("vendor_name", "VARCHAR(256)"),
        ("product_name", "VARCHAR(256)"),
        ("product_version", "VARCHAR(128)"),
        ("source_type", "VARCHAR(32)"),
        ("vendor_contact", "VARCHAR(64)"),
        ("vendor_phone", "VARCHAR(32)"),
        ("ops_contact", "VARCHAR(64)"),
        ("ops_phone", "VARCHAR(32)"),
    ])
    _migrate_columns("djdj_records", [
        ("image_path", "VARCHAR(512)"),
    ])
    _migrate_columns("dingjia_backup_records", [
        ("vm_uuid", "VARCHAR(128)"),
        ("backup_versions", "INTEGER DEFAULT 1"),
        ("backup_versions_detail", "TEXT"),
        ("vm_size_gb", "FLOAT"),
        ("duration_seconds", "INTEGER"),
    ])
    # 外链填报
    try:
        Base.metadata.create_all(bind=engine, tables=[SharedLink.__table__])
    except Exception:
        pass
    # 操作日志
    try:
        Base.metadata.create_all(bind=engine, tables=[OperationLog.__table__])
    except Exception:
        pass
    _migrate_columns("operation_logs", [("function_name", "VARCHAR(256)")])
    _migrate_columns("subnets", [("created_by", "INTEGER")])
    _migrate_columns("zdns_domain_map", [
        ("owner_user_id", "INTEGER"), ("department_id", "INTEGER"), ("owner_name", "VARCHAR(128)")
    ])
    try:
        Base.metadata.create_all(bind=engine, tables=[DomainInventory.__table__])
    except Exception:
        pass
    _migrate_columns("domain_inventory", [("claim_status", "VARCHAR(16) DEFAULT ''")])
    # 地址段订阅表
    try:
        Base.metadata.create_all(bind=engine, tables=[SubnetSubscription.__table__])
    except Exception:
        pass
    try:
        Base.metadata.create_all(bind=engine, tables=[SubnetHidden.__table__])
    except Exception:
        pass
    _migrate_columns("subnet_subscriptions", [("show_in_dashboard", "BOOLEAN DEFAULT TRUE")])
    # 备份任务表
    try:
        Base.metadata.create_all(bind=engine, tables=[BackupJob.__table__])
    except Exception:
        pass
    try:
        Base.metadata.create_all(bind=engine, tables=[BackupHistory.__table__])
    except Exception:
        pass
    _migrate_columns("backup_history", [("log_output", "TEXT"), ("verify_log", "TEXT")])
    # users 表 role 列扩展 dept_admin
    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE users MODIFY COLUMN role ENUM('admin','dept_admin','user') NOT NULL DEFAULT 'user'"))
            conn.commit()
    except Exception:
        pass
    # 去掉 subnet_cidr 全局唯一约束，改为 (cidr+created_by) 组合
    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE subnets DROP INDEX subnet_cidr"))
            conn.commit()
    except Exception:
        pass
    # 信息系统新增归属字段
    _migrate_columns("info_systems", [
        ("dept_id", "INTEGER"),
        ("manager_name", "VARCHAR(64)"),
        ("manager_gh", "VARCHAR(32)"),
        ("owner_name", "VARCHAR(64)"),
        ("owner_gh", "VARCHAR(32)"),
    ])
    # 信息系统入口地址 + URL验证状态
    _migrate_columns("info_systems", [
        ("entry_url", "VARCHAR(512)"),
        ("url_status", "VARCHAR(16)"),
        ("created_by", "INTEGER"),
        ("claimed_by", "INTEGER"),
        ("claimed_at", "DATETIME"),
    ])
    _migrate_columns("supply_chains", [("created_by", "INTEGER"), ("claimed_by", "INTEGER"), ("claimed_at", "DATETIME")])
    _migrate_columns("djdj_records", [("created_by", "INTEGER"), ("claimed_by", "INTEGER"), ("claimed_at", "DATETIME")])
    _migrate_columns("icp_records", [("created_by", "INTEGER"), ("claimed_by", "INTEGER"), ("claimed_at", "DATETIME")])
    # 更新 scan_logs 表 status 列支持 queued
    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE scan_logs MODIFY COLUMN status VARCHAR(16) NOT NULL DEFAULT 'running'"))
            conn.commit()
    except Exception:
        pass
    # 初始化 RBAC 默认角色与权限（幂等）
    try:
        from app.services.rbac_service import seed_rbac
        _rbac_db = SessionLocal()
        try:
            seed_rbac(_rbac_db)
        finally:
            _rbac_db.close()
    except Exception:
        pass
    start_scheduler()
    yield
    shutdown_scheduler()


app = FastAPI(title="OmniView API", version=get_version(), lifespan=lifespan)

# 安全：默认不开启跨域（前端与 /api 同源经 nginx 代理）；如需跨域通过 CORS_ORIGINS 显式配置白名单
_cors_origins = [o.strip() for o in (settings.cors_origins or "").split(",") if o.strip()]
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Active-Role"],
    )

# ── RBAC 权限中间件：按菜单/页面权限（查看/编辑/删除）统一拦截 API ──

def _resolve_permission_key(method: str, path: str):
    """将 API 路径映射到权限目录中的统一权限 key；返回 None 表示不在此中间件拦截范围。"""
    if not path.startswith("/api"):
        return None
    p = path[4:] or "/"
    # 公共/认证/内部接口
    if p.startswith("/auth") or p.startswith("/version") or p.startswith("/health"):
        return None
    if p.startswith("/shared-links/shared"):
        return None
    if p.startswith("/preferences") or p.startswith("/rbac"):
        return None
    if p.startswith("/sys/staff"):
        return None
    if p.startswith("/sys/departments"):
        # 部门树/部门人员查询供各表单下拉使用，登录即可；增删改由 departments 权限控制
        if method.upper() in ("GET", "HEAD", "OPTIONS"):
            return None
        return "departments"
    if p.startswith("/workers"):
        import re as _re
        if p == "/workers/register" or _re.match(r"^/workers/\d+/(heartbeat|deregister)$", p):
            return None
        return "workers"
    if p.startswith("/dashboard"):
        return "dashboard"
    if p.startswith("/task-overview"):
        if p == "/task-overview/links" and method.upper() not in ("GET", "HEAD", "OPTIONS"):
            return "system_settings"
        return "task_overview"
    if p.startswith("/asset-profile") or p.startswith("/search"):
        return "asset_profile"
    if p.startswith("/monitor"):
        if p.startswith("/monitor/overview"):
            return "monitor_overview"
        return "monitor_link"
    if p.startswith("/assets"):
        return "assets"
    # 供应链信息维护、等保信息维护使用各自独立的权限（先于 info-systems 通用权限匹配）
    if p.startswith("/info-systems/supply-chain"):
        return "supply_chain"
    if p == "/info-systems/djdj" or p.startswith("/info-systems/djdj/"):
        return "djdj"
    # 批量认领/撤销/注销按 model 在接口内部校验对应菜单权限
    if p.rstrip("/") in ("/info-systems/batch-claim", "/info-systems/batch-revoke", "/info-systems/batch-cancel"):
        return None
    if p.startswith("/info-systems"):
        return "info_systems"
    if p.startswith("/results"):
        return "network_results"
    if p.startswith("/routes"):
        return "network_routes"
    if p.startswith("/subnets"):
        return "network_subnets"
    if p.startswith("/ops/security"):
        return "security_ops"
    if p.startswith("/ops/alert-sms"):
        return "alert_sms"
    if p.startswith("/ops/backup"):
        return "backup_ops"
    if p.startswith("/ops/vm-apply-config"):
        return "vm_apply_config"
    if p.startswith("/ops/vm"):
        return "vm_ops"
    if p.startswith("/my-applications"):
        return "my_applications"
    if p.startswith("/my-assets/systems"):
        return "my_info_systems"
    if p.startswith("/my-assets/domains"):
        return "my_domains"
    if p.startswith("/my-assets/vm"):
        return "my_vms"
    if p.startswith("/ops/dns"):
        return "dns_ops"
    if p.startswith("/ops/f5"):
        return "f5_ops"
    if p.startswith("/switches"):
        return "switches"
    if p.startswith("/vcenters"):
        return "vcenters"
    if p.startswith("/f5"):
        return "f5"
    if p.startswith("/zdns"):
        return "zdns"
    if p.startswith("/qax"):
        return "qax"
    if p.startswith("/dingjia"):
        return "dingjia"
    if p.startswith("/scan-logs"):
        return "scan_logs"
    if p.startswith("/history"):
        return "history"
    if p.startswith("/operation-logs"):
        return "operation_logs"
    if p.startswith("/backup"):
        return "system_backup"
    if p.startswith("/sys/api-config"):
        return "api_config"
    # 外链接口在 shared_links.py 内按目标类型权限（供应链/信息系统）与共享外链权限分别校验
    if p.startswith("/shared-links"):
        return None
    if p.startswith("/users"):
        return "accounts"
    if p.startswith("/system"):
        if "scheduler" in p:
            return "scheduler"
        return "system_settings"
    return None


@app.middleware("http")
async def rbac_permission_middleware(request: Request, call_next):
    """统一鉴权中间件：
    1. 解析请求头 X-Active-Role（前端账号菜单切换的角色），在当前请求上下文设置生效角色；
    2. 按生效角色的权限目录校验 API 的查看/编辑/删除权限。
    """
    path = request.url.path
    method = request.method.upper()
    key = _resolve_permission_key(method, path)
    auth = request.headers.get("authorization", "")
    from fastapi.responses import JSONResponse
    from app.utils.security import decode_access_token
    from app.services.rbac_service import (
        get_effective_permissions, resolve_active_role,
        set_active_role_context, reset_active_role_context,
    )
    ctx_tokens = None
    db = None
    try:
        payload = None
        if auth.lower().startswith("bearer "):
            payload = decode_access_token(auth.split(" ", 1)[1].strip())

        if key:
            # 受权限目录保护的接口：必须有效登录
            if not payload or payload.get("sub") is None:
                return JSONResponse(status_code=401, content={"detail": "未登录或登录已过期"})
        user = None
        if payload and payload.get("sub") is not None:
            db = SessionLocal()
            try:
                user = db.query(User).filter(User.id == int(payload["sub"])).first()
            except Exception:
                user = None
            if user and user.is_active:
                requested_role = request.headers.get("x-active-role")
                if requested_role:
                    role = resolve_active_role(db, user, requested_role)
                    if role is not None:
                        ctx_tokens = set_active_role_context(role.id, role.code)
                        request.state.active_role_id = role.id
                        request.state.active_role_code = role.code
                if key:
                    perms = get_effective_permissions(db, user)
                    # 扫描 / IP扫描 / 取消扫描等扫描类操作：具备查看权限即可发起
                    _scan_suffixes = ("/scan", "/scan-all", "/ip-scan", "/cancel-scan", "/cancel-ip-scan")
                    if method in ("GET", "HEAD", "OPTIONS"):
                        action = "view"
                    elif method == "POST" and path.rstrip("/").endswith(_scan_suffixes):
                        action = "view"
                    elif method == "DELETE" and "/delete-image/" in path:
                        # 删除记录图片属于编辑操作，使用编辑权限
                        action = "edit"
                    elif method in ("POST", "PUT", "DELETE") and (
                        path.startswith("/api/subnets/hidden/") or path.startswith("/api/subnets/subscribe/")
                    ):
                        # 地址段个人订阅、仪表盘隐藏/展示属于个人视图设置，查看权限即可操作
                        action = "view"
                    elif method == "DELETE" or (
                        method == "POST" and any(seg in path for seg in ("/batch-delete", "/delete", "/reset-all", "/clear-all"))
                    ):
                        action = "delete"
                    else:
                        action = "edit"
                    p = perms.get(key)
                    # 扫描监控/任务日志查看：具备扫描日志、扫描监控任一查看权限，或任一功能模块查看权限即可
                    if key == "scan_logs" and action == "view":
                        _scan_view_keys = (
                            "scan_logs", "scan_monitor", "switches", "vcenters", "f5",
                            "zdns", "qax", "dingjia",
                        )
                        allowed = any(bool((perms.get(_k) or {}).get("view")) for _k in _scan_view_keys)
                    else:
                        # 查看 / 编辑 / 删除三项权限相互独立，按对应权限校验
                        allowed = bool(p and p.get(action))
                    # 虚拟机申请流程中可复用供应链维护功能（新增/补充单位与联系人），
                    # 具备我的申请权限的用户也可访问供应链维护接口（数据归属规则仍由接口内部校验）。
                    _sc_blocked = (
                        path.startswith("/api/info-systems/supply-chain/import")
                        or path.startswith("/api/info-systems/supply-chain/export")
                        or path.startswith("/api/info-systems/supply-chain/batch-delete")
                        or path.startswith("/api/info-systems/supply-chain/names")
                        or path.startswith("/api/info-systems/supply-chain-refs")
                    )
                    if (not allowed and key == "supply_chain" and action in ("view", "edit")
                            and method in ("GET", "POST", "PUT")
                            and path.startswith("/api/info-systems/supply-chain")
                            and not _sc_blocked):
                        p2 = perms.get("my_applications")
                        allowed = bool(p2 and p2.get(action))
                    # 「我的虚拟机」页面复用资产操作接口：具备 my_vms 对应权限（编辑/删除）也可执行
                    if not allowed and key == "assets" and action in ("edit", "delete") and method in ("POST", "PUT", "DELETE"):
                        _my_vm_asset_paths = (
                            "/api/assets/revoke", "/api/assets/batch-cancel", "/api/assets/batch-uncancel",
                            "/api/assets/assign", "/api/assets/batch-delete",
                            "/api/assets/backup-request", "/api/assets/backup-exemption",
                        )
                        if any(path == x or path.startswith(x + "/") for x in _my_vm_asset_paths):
                            p2 = perms.get("my_vms")
                            allowed = bool(p2 and p2.get(action))
                        elif path == "/api/assets/domain-revoke":
                            p2 = perms.get("my_domains")
                            allowed = bool(p2 and p2.get("edit"))
                    # 「我的信息系统」页面撤销认领复用信息系统批量撤销接口
                    if (not allowed and key == "info_systems" and action == "edit"
                            and path == "/api/info-systems/batch-revoke"):
                        p2 = perms.get("my_info_systems")
                        allowed = bool(p2 and p2.get("edit"))
                    request.state.rbac_allowed = allowed
                    request.state.rbac_key = key
                    request.state.rbac_action = action
                    if not allowed:
                        role_name = getattr(request.state, "active_role_code", "") or ""
                        extra = f"，当前角色：{role_name}" if role_name else ""
                        return JSONResponse(status_code=403, content={
                            "detail": f"当前角色无权执行该操作（{key}:{action}）{extra}，请联系管理员授权"
                        })
            elif key:
                return JSONResponse(status_code=401, content={"detail": "用户不存在或已禁用"})
        return await call_next(request)
    finally:
        if ctx_tokens is not None:
            reset_active_role_context(ctx_tokens)
        if db is not None:
            db.close()


# 操作日志中间件 — 记录所有 API 调用
@app.middleware("http")
async def operation_log_middleware(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    duration = int((time.time() - start) * 1000)

    # 仅读取已在内存中的响应体（JSONResponse 等），绝不消费 StreamingResponse/FileResponse 的流，
    # 避免大文件下载或导出被整体读入内存导致内存耗尽。
    response_body = b""
    try:
        if hasattr(response, "body") and isinstance(response.body, (bytes, bytearray)):
            response_body = bytes(response.body)
    except Exception:
        pass

    try:
        _log_operation(request, response, duration, response_body)
    except Exception as e:
        import logging
        logging.getLogger("operation_log").warning(f"操作日志写入失败: {e}")
    return response


def _log_operation(request: Request, response: Response, duration_ms: int, response_body: bytes = b""):
    """记录 API 操作日志到数据库。"""
    path = request.url.path
    # 跳过静态文件、健康检查、心跳等无意义路径
    if path in ("/health", "/uploads") or path.startswith("/uploads/"):
        return
    if "/workers/" in path and ("/heartbeat" in path or "/register" in path or "/unregister" in path):
        return
    if path in ("/api/version", "/api/system/scheduler-status", "/api/system/scheduler-interval"):
        return

    try:
        from app.database import SessionLocal
        db = SessionLocal()
        try:
            # 从 JWT token 提取用户信息
            user_id = None
            username = ""
            auth = request.headers.get("Authorization", "")
            if auth.startswith("Bearer "):
                try:
                    from app.utils.security import decode_access_token
                    payload = decode_access_token(auth[7:])
                    if payload:
                        uid = payload.get("sub", "")
                        user_id = int(uid) if uid.isdigit() else None
                        if user_id:
                            u = db.query(User).get(user_id)
                            username = u.name or u.username if u else uid
                        else:
                            username = uid
                except Exception:
                    pass

            status = response.status_code
            action_label = _path_label(request.method, path)
            detail = ""

            # 从捕获的响应体读取 message
            if response_body:
                try:
                    import json
                    data = json.loads(response_body)
                    if isinstance(data, dict):
                        detail = str(data.get("message", data.get("detail", "")))
                except Exception:
                    pass
            if not detail:
                if status >= 500:
                    detail = "服务器错误"
                elif status >= 400:
                    detail = "请求失败"
                else:
                    detail = "完成"
            if len(detail) > 500:
                detail = detail[:500]

            log = OperationLog(
                user_id=user_id,
                username=username or "",
                ip_address=request.client.host if request.client else "",
                method=request.method,
                api_path=path[:256],              # 实际 API 路径
                function_name=action_label[:256],  # 中文功能描述
                status_code=status,
                duration_ms=duration_ms,
                detail=detail,
                user_agent=(request.headers.get("User-Agent", "") or "")[:512],
            )
            db.add(log)
            db.commit()
        finally:
            db.close()
    except Exception as e:
        import logging
        logging.getLogger("operation_log").warning(f"操作日志DB写入失败: {e}")


# API路径 → 功能模块映射
_PATH_MAP = {
    # 信息资产管理
    "/api/assets/sync": "信息资产管理-信息资产总览-同步资产",
    "/api/assets/tree": "信息资产管理-信息资产总览-加载部门树",
    "/api/assets/vm-filters": "信息资产管理-信息资产总览-加载筛选选项",
    "/api/assets/auto-match/preview": "信息资产管理-信息资产总览-分组预览",
    "/api/assets/auto-match/execute": "信息资产管理-信息资产总览-自动分组",
    "/api/assets/match-owner/start": "信息资产管理-信息资产总览-匹配负责人",
    "/api/assets/match-owner/status": "信息资产管理-信息资产总览-查询匹配进度",
    "/api/assets/claim": "信息资产管理-信息资产总览-认领资产",
    "/api/assets/assign": "信息资产管理-信息资产总览-指派选中",
    "/api/assets/revoke": "信息资产管理-信息资产总览-撤销认领",
    "/api/assets/search": "信息资产管理-信息资产总览-搜索资产",
    "/api/assets/departments": "信息资产管理-信息资产总览-部门资产查询",
    # 信息系统管理
    "/api/info-systems": "信息资产管理-信息系统维护-查询",
    "/api/info-systems/import": "信息资产管理-信息系统维护-导入Excel",
    "/api/info-systems/export": "信息资产管理-信息系统维护-导出Excel",
    "/api/info-systems/sync-from-platform": "信息资产管理-信息系统维护-数据同步",
    "/api/info-systems/staff-search": "信息资产管理-信息系统维护-搜索人员",
    "/api/info-systems/staff-lookup": "信息资产管理-信息系统维护-查询教职工",
    "/api/info-systems/staff-register": "信息资产管理-信息系统维护-注册人员",
    "/api/info-systems/djdj": "信息资产管理-等保信息维护",
    "/api/info-systems/icp": "信息资产管理-ICP备案维护",
    "/api/info-systems/supply-chain": "信息资产管理-供应链信息维护",
    "/api/info-systems/batch-claim": "信息资产管理-批量认领",
    "/api/info-systems/batch-revoke": "信息资产管理-批量撤销认领",
    # 系统备份
    "/api/backup/": "系统管理-系统备份",
    # 待办任务
    "/api/task-overview": "待办任务-概览",
    # 外链
    "/api/shared-links": "系统管理-外链管理",
    "/api/shared-links/shared": "外链填报-保存",
    # 设备管理
    "/api/switches": "集成管理-交换机管理",
    "/api/vcenters": "集成管理-vCenter管理",
    "/api/f5": "集成管理-F5管理",
    "/api/zdns": "集成管理-ZDNS管理",
    "/api/qax": "集成管理-椒图管理",
    "/api/dingjia": "集成管理-鼎甲备份管理",
    # 日志/监控
    "/api/scan-logs": "日志信息-任务日志",
    "/api/operation-logs": "日志信息-操作日志",
    # 用户/系统
    "/api/users": "系统管理-用户管理",
    "/api/auth": "用户认证-登录",
    "/api/system": "系统管理-系统管理",
    "/api/departments": "系统管理-组织机构",
    "/api/workers": "系统管理-Worker管理",
    "/api/history": "日志信息-历史记录",
    "/api/dashboard": "仪表盘-仪表盘",
}

_ACTION_MAP = {"POST": "创建", "PUT": "更新", "DELETE": "删除", "GET": "查询", "PATCH": "修改"}


def _path_label(method: str, path: str) -> str:
    """根据 API 路径和请求方法生成可读的操作描述。"""
    # 先精确匹配
    api_path = path
    if not api_path.startswith("/api/"):
        api_path = "/api" + api_path
    # 去掉尾部数字ID
    import re
    clean = re.sub(r'/\d+$', '', api_path)
    clean = re.sub(r'/\d+/', '/id/', clean)

    # 查找最匹配的路径
    best = ""
    for k, v in _PATH_MAP.items():
        if clean.startswith(k) and len(k) > len(best):
            best = k
    if best:
        label = _PATH_MAP[best]
        action = _ACTION_MAP.get(method, method)
        return f"{label}-{action}"
    # 回退：从路径提取资源名
    parts = [p for p in clean.strip("/").split("/") if p and p != "api"]
    resource = ""
    for p in reversed(parts):
        if p.isdigit() or p == "id" or len(p) == 36:
            continue
        resource = p
        break
    action = _ACTION_MAP.get(method, method)
    return f"{resource}-{action}" if resource else f"{method} {clean}"


app.include_router(api_router)

# WebSocket 端点 — 扫描进度实时推送
from app.api.ws import ws_scan_progress
app.add_websocket_route("/ws/scan-progress", ws_scan_progress)


@app.get("/health")
def health_check():
    return {"status": "ok"}

# 静态文件服务（上传文件）
os.makedirs("uploads/djdj", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")
