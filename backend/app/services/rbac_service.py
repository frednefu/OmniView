"""RBAC 权限服务：权限目录、默认角色、生效权限合并、数据范围解析、种子初始化。"""
from __future__ import annotations

import time
from contextvars import ContextVar
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.rbac import Role, RolePermission, UserRole
from app.models.user import User, UserRole as LegacyUserRole

# ── 统一菜单/页面权限目录 ──
PERMISSION_CATALOG = [
    {"key": "dashboard", "name": "仪表盘", "group": "工作台", "data_scoped": False},
    {"key": "task_overview", "name": "待办任务", "group": "工作台", "data_scoped": True},
    {"key": "my_applications", "name": "我的申请", "group": "工作台", "data_scoped": True},
    {"key": "my_info_systems", "name": "我的信息系统", "group": "我的资产", "data_scoped": True},
    {"key": "my_domains", "name": "我的域名", "group": "我的资产", "data_scoped": True},
    {"key": "my_vms", "name": "我的虚拟机", "group": "我的资产", "data_scoped": True},
    {"key": "asset_profile", "name": "资产画像", "group": "工作台", "data_scoped": False},
    {"key": "monitor_overview", "name": "监控总览", "group": "系统监控", "data_scoped": False},
    {"key": "monitor_link", "name": "资产关联", "group": "系统监控", "data_scoped": False},
    {"key": "assets", "name": "信息资产总览", "group": "信息资产管理", "data_scoped": True},
    {"key": "info_systems", "name": "信息系统维护", "group": "信息资产管理", "data_scoped": True},
    {"key": "djdj", "name": "等保信息维护", "group": "信息资产管理", "data_scoped": False},
    {"key": "icp", "name": "ICP备案维护", "group": "信息资产管理", "data_scoped": False},
    {"key": "supply_chain", "name": "供应链信息维护", "group": "信息资产管理", "data_scoped": False},
    {"key": "network_results", "name": "IP地址信息", "group": "网络资产信息", "data_scoped": False},
    {"key": "network_routes", "name": "路由信息", "group": "网络资产信息", "data_scoped": False},
    {"key": "network_subnets", "name": "地址段信息", "group": "网络资产信息", "data_scoped": True},
    {"key": "f5_ops", "name": "F5运维", "group": "系统运维"},
    {"key": "dns_ops", "name": "DNS运维", "group": "系统运维"},
    {"key": "security_ops", "name": "安全运维", "group": "系统运维"},
    {"key": "alert_sms", "name": "告警短信", "group": "系统运维", "data_scoped": False},
    {"key": "backup_ops", "name": "备份运维", "group": "系统运维", "data_scoped": False},
    {"key": "vm_ops", "name": "虚拟机运维", "group": "系统运维", "data_scoped": False},
    {"key": "vm_apply_config", "name": "虚拟机申请参数配置", "group": "系统运维", "data_scoped": False},
    {"key": "switches", "name": "交换机管理", "group": "集成管理", "data_scoped": False},
    {"key": "vcenters", "name": "vCenter管理", "group": "集成管理", "data_scoped": False},
    {"key": "f5", "name": "F5管理", "group": "集成管理"},
    {"key": "zdns", "name": "ZDNS管理", "group": "集成管理", "data_scoped": False},
    {"key": "qax", "name": "椒图管理", "group": "集成管理", "data_scoped": False},
    {"key": "dingjia", "name": "鼎甲备份管理", "group": "集成管理", "data_scoped": False},
    {"key": "scan_monitor", "name": "扫描监控", "group": "集成管理", "data_scoped": False},
    {"key": "operation_logs", "name": "操作日志", "group": "日志信息", "data_scoped": False},
    {"key": "scan_logs", "name": "任务日志", "group": "日志信息", "data_scoped": False},
    {"key": "history", "name": "历史记录", "group": "日志信息", "data_scoped": False},
    {"key": "system_settings", "name": "系统配置", "group": "系统管理", "data_scoped": False},
    {"key": "api_config", "name": "API配置", "group": "系统管理", "data_scoped": False},
    {"key": "shared_links", "name": "外链管理", "group": "系统管理", "data_scoped": False},
    {"key": "departments", "name": "组织机构管理", "group": "系统管理", "data_scoped": False},
    {"key": "accounts", "name": "账号管理", "group": "系统管理", "data_scoped": False},
    {"key": "workers", "name": "Worker管理", "group": "系统管理", "data_scoped": False},
    {"key": "system_backup", "name": "系统备份", "group": "系统管理", "data_scoped": False},
    {"key": "scheduler", "name": "定时任务监控", "group": "系统管理", "data_scoped": False},
    {"key": "role_manage", "name": "角色管理", "group": "权限管理", "data_scoped": False},
    {"key": "permission_manage", "name": "授权管理", "group": "权限管理", "data_scoped": False},
]
PERMISSION_KEYS = [p["key"] for p in PERMISSION_CATALOG]
SCOPES = ("self", "dept", "unit", "all")
_SCOPE_RANK = {"self": 1, "dept": 2, "unit": 3, "all": 4}


def _p(key, view=True, edit=False, delete=False, scope="self"):
    return {"permission_key": key, "can_view": view, "can_edit": edit, "can_delete": delete, "data_scope": scope}


def _all_perms():
    return [_p(k, True, True, True, "all") for k in PERMISSION_KEYS]


def _perms(keys, edit_keys=None, delete_keys=None, scope="all", scope_map=None):
    edit_keys = set(edit_keys if edit_keys is not None else keys)
    delete_keys = set(delete_keys or [])
    out = []
    for k in keys:
        sc = (scope_map or {}).get(k, scope)
        out.append(_p(k, True, k in edit_keys, k in delete_keys, sc))
    return out


DEFAULT_ROLES = [
    {
        "code": "admin", "name": "系统管理员", "description": "拥有全部菜单、数据与操作权限", "sort_order": 1, "builtin": True,
        "perms": _all_perms(),
    },
    {
        "code": "user", "name": "普通用户", "description": "默认角色：查看待办任务/资产/系统/域名，可认领与维护本人数据", "sort_order": 10, "builtin": True,
        "perms": _perms(
            ["dashboard", "task_overview", "asset_profile", "monitor_overview", "monitor_link",
             "assets", "info_systems", "djdj", "icp", "supply_chain",
             "network_results", "network_routes", "network_subnets"],
            edit_keys=["assets", "info_systems", "monitor_link", "network_subnets"],
            delete_keys=["network_subnets"],
            scope="self",
            scope_map={"assets": "self", "info_systems": "self", "network_subnets": "self"},
        ),
    },
    {
        "code": "dept_admin", "name": "部门管理员", "description": "管理本部门及下级部门资产、信息系统等", "sort_order": 12, "builtin": True,
        "perms": _perms(
            ["dashboard", "task_overview", "asset_profile", "monitor_overview", "monitor_link",
             "assets", "info_systems", "djdj", "icp", "supply_chain",
             "network_results", "network_routes", "network_subnets"],
            edit_keys=["assets", "info_systems", "monitor_link", "network_subnets"],
            delete_keys=["assets", "info_systems", "network_subnets"],
            scope="dept",
            scope_map={"assets": "dept", "info_systems": "dept", "network_subnets": "dept"},
        ),
    },
    {
        "code": "unit_admin", "name": "单位管理员", "description": "管理二级单位内资产与信息系统", "sort_order": 15, "builtin": True,
        "perms": _perms(
            ["dashboard", "task_overview", "asset_profile", "monitor_overview", "monitor_link",
             "assets", "info_systems", "djdj", "icp", "supply_chain",
             "network_results", "network_routes", "network_subnets"],
            edit_keys=["assets", "info_systems", "monitor_link", "network_subnets"],
            delete_keys=["assets", "info_systems", "network_subnets"],
            scope="unit",
            scope_map={"assets": "unit", "info_systems": "unit", "network_subnets": "unit"},
        ),
    },
    {
        "code": "network_admin", "name": "网络管理员", "description": "负责交换机与网络资产（IP/路由/地址段）", "sort_order": 20, "builtin": True,
        "perms": _perms(
            ["dashboard", "task_overview", "asset_profile", "monitor_overview", "monitor_link",
             "assets", "info_systems", "network_results", "network_routes", "network_subnets",
             "switches", "scan_monitor", "scan_logs", "history"],
            edit_keys=["network_results", "network_routes", "network_subnets", "switches"],
            delete_keys=["network_subnets", "switches"],
            scope="all",
        ),
    },
    {
        "code": "vm_admin", "name": "虚拟机系统管理员", "description": "管理虚拟化平台及虚拟机资产", "sort_order": 22, "builtin": True,
        "perms": _perms(
            ["dashboard", "task_overview", "my_applications", "asset_profile", "monitor_overview", "monitor_link",
             "assets", "info_systems", "vcenters", "qax", "vm_ops", "vm_apply_config", "scan_monitor", "scan_logs", "history"],
            edit_keys=["assets", "info_systems", "monitor_link", "vcenters", "vm_ops", "vm_apply_config"],
            delete_keys=["assets", "vcenters"],
            scope="all",
        ),
    },
    {
        "code": "lb_admin", "name": "负载均衡管理员", "description": "管理 F5 负载均衡设备与应用映射", "sort_order": 24, "builtin": True,
        "perms": _perms(
            ["dashboard", "task_overview", "asset_profile", "monitor_overview", "monitor_link",
             "assets", "info_systems", "f5", "f5_ops"],
            edit_keys=["monitor_link", "f5", "f5_ops"],
            delete_keys=["f5"],
            scope="all",
        ),
    },
    {
        "code": "domain_admin", "name": "域名系统管理员", "description": "管理 ZDNS 域名系统与域名资产", "sort_order": 26, "builtin": True,
        "perms": _perms(
            ["dashboard", "task_overview", "asset_profile", "monitor_overview", "monitor_link",
             "assets", "info_systems", "zdns", "dns_ops", "network_results", "network_routes"],
            edit_keys=["monitor_link", "zdns", "dns_ops", "assets", "info_systems"],
            delete_keys=["zdns"],
            scope="all",
        ),
    },
    {
        "code": "security_admin", "name": "安全管理员", "description": "管理椒图主机安全与扫描监控", "sort_order": 28, "builtin": True,
        "perms": _perms(
            ["dashboard", "task_overview", "asset_profile", "monitor_overview", "monitor_link",
             "assets", "info_systems", "qax", "security_ops", "alert_sms", "scan_monitor", "scan_logs", "history", "operation_logs"],
            edit_keys=["monitor_link", "qax", "security_ops", "alert_sms"],
            delete_keys=["qax"],
            scope="all",
        ),
    },
    {
        "code": "backup_admin", "name": "备份管理员", "description": "管理鼎甲备份与系统备份", "sort_order": 30, "builtin": True,
        "perms": _perms(
            ["dashboard", "task_overview", "asset_profile", "monitor_overview", "monitor_link",
             "assets", "info_systems", "dingjia", "backup_ops", "system_backup", "history"],
            edit_keys=["monitor_link", "dingjia", "backup_ops", "system_backup"],
            delete_keys=["dingjia", "system_backup"],
            scope="all",
        ),
    },
]
DEFAULT_ROLE_CODES = [r["code"] for r in DEFAULT_ROLES]


def seed_rbac(db: Session):
    """初始化默认角色/权限，并把存量用户按旧 role 字段分配角色（幂等）。"""
    try:
        for rd in DEFAULT_ROLES:
            role = db.query(Role).filter(Role.code == rd["code"]).first()
            if not role:
                role = Role(
                    code=rd["code"], name=rd["name"], description=rd["description"],
                    is_builtin=True, sort_order=rd["sort_order"],
                )
                db.add(role)
                db.flush()
                for perm in rd["perms"]:
                    db.add(RolePermission(role_id=role.id, **perm))
            else:
                # 补齐内置角色缺失的描述/内置标记
                if role.is_builtin is False:
                    role.is_builtin = True
        db.commit()
        # 存量用户角色同步（仅对没有任何角色的用户）
        role_by_code = {r.code: r for r in db.query(Role).all()}
        users = db.query(User).all()
        for u in users:
            has = db.query(UserRole.id).filter(UserRole.user_id == u.id).first()
            if has:
                continue
            legacy = u.role.value if hasattr(u.role, "value") else str(u.role or "user")
            code = legacy if legacy in ("admin", "dept_admin") else "user"
            role = role_by_code.get(code) or role_by_code.get("user")
            if role:
                db.add(UserRole(user_id=u.id, role_id=role.id))
        db.commit()
        # 一次性迁移：新增「DNS运维(dns_ops)」菜单权限，补齐到内置管理员/域名系统管理员角色；
        # 使用 system_settings 标记保证只执行一次，后续管理员调整不会被启动覆盖。
        try:
            from app.models.system_setting import SystemSetting
            flag_key = "rbac_migration_dns_ops_v1"
            if not db.query(SystemSetting).filter(SystemSetting.key == flag_key).first():
                roles_map = {r.code: r for r in db.query(Role).all()}
                for code, _pdef in (
                    ("admin", dict(can_view=True, can_edit=True, can_delete=True, data_scope="all")),
                    ("domain_admin", dict(can_view=True, can_edit=True, can_delete=False, data_scope="all")),
                ):
                    role = roles_map.get(code)
                    if not role:
                        continue
                    exists = db.query(RolePermission).filter(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_key == "dns_ops",
                    ).first()
                    if not exists:
                        db.add(RolePermission(role_id=role.id, permission_key="dns_ops", **_pdef))
                db.add(SystemSetting(key=flag_key, value="1"))
                db.commit()
        except Exception:
            db.rollback()
        # 一次性迁移：新增「安全运维(security_ops)」菜单权限，补齐到系统管理员/安全管理员角色
        try:
            from app.models.system_setting import SystemSetting
            flag_key = "rbac_migration_security_ops_v1"
            if not db.query(SystemSetting).filter(SystemSetting.key == flag_key).first():
                roles_map = {r.code: r for r in db.query(Role).all()}
                for code, _pdef in (
                    ("admin", dict(can_view=True, can_edit=True, can_delete=True, data_scope="all")),
                    ("security_admin", dict(can_view=True, can_edit=True, can_delete=False, data_scope="all")),
                ):
                    role = roles_map.get(code)
                    if not role:
                        continue
                    exists = db.query(RolePermission).filter(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_key == "security_ops",
                    ).first()
                    if not exists:
                        db.add(RolePermission(role_id=role.id, permission_key="security_ops", **_pdef))
                db.add(SystemSetting(key=flag_key, value="1"))
                db.commit()
        except Exception:
            db.rollback()
        # 一次性迁移：新增「告警短信(alert_sms)」菜单权限，补齐到系统管理员/安全管理员角色
        try:
            from app.models.system_setting import SystemSetting
            flag_key = "rbac_migration_alert_sms_v1"
            if not db.query(SystemSetting).filter(SystemSetting.key == flag_key).first():
                roles_map = {r.code: r for r in db.query(Role).all()}
                for code, _pdef in (
                    ("admin", dict(can_view=True, can_edit=True, can_delete=True, data_scope="all")),
                    ("security_admin", dict(can_view=True, can_edit=True, can_delete=False, data_scope="all")),
                ):
                    role = roles_map.get(code)
                    if not role:
                        continue
                    exists = db.query(RolePermission).filter(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_key == "alert_sms",
                    ).first()
                    if not exists:
                        db.add(RolePermission(role_id=role.id, permission_key="alert_sms", **_pdef))
                db.add(SystemSetting(key=flag_key, value="1"))
                db.commit()
        except Exception:
            db.rollback()
        # 一次性迁移：新增「备份运维(backup_ops)」菜单权限，补齐到系统管理员/备份管理员角色
        try:
            from app.models.system_setting import SystemSetting
            flag_key = "rbac_migration_backup_ops_v1"
            if not db.query(SystemSetting).filter(SystemSetting.key == flag_key).first():
                roles_map = {r.code: r for r in db.query(Role).all()}
                for code, _pdef in (
                    ("admin", dict(can_view=True, can_edit=True, can_delete=True, data_scope="all")),
                    ("backup_admin", dict(can_view=True, can_edit=True, can_delete=False, data_scope="all")),
                ):
                    role = roles_map.get(code)
                    if not role:
                        continue
                    exists = db.query(RolePermission).filter(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_key == "backup_ops",
                    ).first()
                    if not exists:
                        db.add(RolePermission(role_id=role.id, permission_key="backup_ops", **_pdef))
                db.add(SystemSetting(key=flag_key, value="1"))
                db.commit()
        except Exception:
            db.rollback()
        # 一次性迁移：新增我的申请(my_applications)、虚拟机运维(vm_ops)、虚拟机申请参数配置(vm_apply_config)
        try:
            from app.models.system_setting import SystemSetting
            flag_key = "rbac_migration_vm_apply_workflow_v1"
            if not db.query(SystemSetting).filter(SystemSetting.key == flag_key).first():
                roles_map = {r.code: r for r in db.query(Role).all()}
                # 所有角色均可使用「我的申请」（查看/发起申请）
                for role in roles_map.values():
                    exists = db.query(RolePermission).filter(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_key == "my_applications",
                    ).first()
                    if not exists:
                        db.add(RolePermission(
                            role_id=role.id, permission_key="my_applications",
                            can_view=True, can_edit=True, can_delete=False, data_scope="all",
                        ))
                # 管理员/虚拟机系统管理员可管理虚拟机运维与申请参数配置
                for code, perm_key, can_delete in (
                    ("admin", "vm_ops", True),
                    ("vm_admin", "vm_ops", False),
                    ("admin", "vm_apply_config", True),
                    ("vm_admin", "vm_apply_config", False),
                ):
                    role = roles_map.get(code)
                    if not role:
                        continue
                    exists = db.query(RolePermission).filter(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_key == perm_key,
                    ).first()
                    if not exists:
                        db.add(RolePermission(
                            role_id=role.id, permission_key=perm_key,
                            can_view=True, can_edit=True, can_delete=can_delete, data_scope="all",
                        ))
                db.add(SystemSetting(key=flag_key, value="1"))
                db.commit()
        except Exception:
            db.rollback()
        # 一次性迁移：我的资产页面独立授权（我的信息系统/我的域名/我的虚拟机），
        # 并按角色待办任务数据范围初始化「我的申请/我的资产」数据范围（本人/本部门/本单位/全校）。
        try:
            from app.models.system_setting import SystemSetting
            flag_key = "rbac_migration_my_assets_perms_v1"
            if not db.query(SystemSetting).filter(SystemSetting.key == flag_key).first():
                roles_map = {r.code: r for r in db.query(Role).all()}
                role_default = {
                    "admin": "all", "dept_admin": "dept", "unit_admin": "unit", "user": "self",
                }
                for role in roles_map.values():
                    to_row = db.query(RolePermission).filter(
                        RolePermission.role_id == role.id,
                        RolePermission.permission_key == "task_overview",
                    ).first()
                    scope = role_default.get(role.code) or ((to_row.data_scope if to_row else "") or "self")
                    if scope not in SCOPES:
                        scope = "self"
                    for key in ("my_applications", "my_info_systems", "my_domains", "my_vms"):
                        row = db.query(RolePermission).filter(
                            RolePermission.role_id == role.id,
                            RolePermission.permission_key == key,
                        ).first()
                        if row:
                            # 旧迁移曾把所有角色 my_applications 默认设为 all，这里按角色级别校正默认范围
                            if key == "my_applications" and role.code in role_default:
                                row.data_scope = scope
                            if not (row.can_view or row.can_edit or row.can_delete):
                                row.can_view = True
                                row.can_edit = True
                        else:
                            db.add(RolePermission(
                                role_id=role.id, permission_key=key,
                                can_view=True, can_edit=True, can_delete=False, data_scope=scope,
                            ))
                db.add(SystemSetting(key=flag_key, value="1"))
                db.commit()
        except Exception:
            db.rollback()
        # 注意：已存在的角色权限由管理员在「授权管理」中维护，
        # 每次启动只做幂等补齐（缺失角色/无角色用户），不得覆盖管理员已保存的权限与数据范围配置。
    except Exception:
        db.rollback()
        raise
    clear_permission_cache()


# ── 当前请求生效角色（账号菜单切换角色后由请求头 X-Active-Role 指定）──
_active_role_id: ContextVar[int | None] = ContextVar("omniview_active_role_id", default=None)
_active_role_code: ContextVar[str | None] = ContextVar("omniview_active_role_code", default=None)


def set_active_role_context(role_id: int, role_code: str):
    """在当前请求上下文中设置生效角色，返回用于重置的 token。"""
    t1 = _active_role_id.set(int(role_id))
    t2 = _active_role_code.set(role_code)
    return t1, t2


def reset_active_role_context(tokens):
    if not tokens:
        return
    try:
        _active_role_id.reset(tokens[0])
        _active_role_code.reset(tokens[1])
    except Exception:
        pass


def get_active_role_context_code() -> str | None:
    return _active_role_code.get()


def resolve_active_role(db: Session, user: User, requested=None) -> Role | None:
    """将请求头中的角色 ID/编码解析为当前用户已分配的角色；未指定或非法返回 None。"""
    rid = requested if requested is not None else _active_role_id.get()
    if rid is None or str(rid).strip() == "":
        return None
    req = str(rid).strip()
    for r in get_user_roles(db, user):
        if str(r.id) == req or r.code == req:
            return r
    return None


def is_active_admin(user) -> bool:
    """当前生效角色是否为系统管理员（无生效角色上下文时按旧 role 字段兜底）。"""
    code = _active_role_code.get()
    if code:
        return code == "admin"
    r = getattr(user, "role", "")
    v = r.value if hasattr(r, "value") else r
    return v == "admin"


def is_active_admin_or_dept(user) -> bool:
    """当前生效角色是否为管理员/部门级管理员（无上下文时按旧 role 字段兜底）。"""
    code = _active_role_code.get()
    if code:
        return code in ("admin", "dept_admin", "unit_admin")
    r = getattr(user, "role", "")
    v = r.value if hasattr(r, "value") else r
    return v in ("admin", "dept_admin")


# 多角色切换时默认激活的角色优先级（数值越大越优先）
_ROLE_PRIORITY = {
    "admin": 100, "dept_admin": 90, "unit_admin": 85,
    "vm_admin": 70, "network_admin": 68, "lb_admin": 66,
    "domain_admin": 64, "security_admin": 62, "backup_admin": 60,
    "user": 10,
}


# ── 权限缓存 ── 以 (用户ID, 生效角色ID) 为键，切换角色后互不影响
_cache: dict[tuple[int, int], tuple[float, dict, list]] = {}
_CACHE_TTL = 15.0


def clear_permission_cache():
    _cache.clear()


def get_user_roles(db: Session, user: User) -> list[Role]:
    rows = db.query(Role).join(UserRole, UserRole.role_id == Role.id).filter(
        UserRole.user_id == user.id
    ).order_by(Role.sort_order, Role.id).all()
    if rows:
        return rows
    # 兜底：未初始化时按旧 role 字段
    legacy = user.role.value if hasattr(user.role, "value") else str(user.role or "user")
    code = legacy if legacy in ("admin", "dept_admin") else "user"
    role = db.query(Role).filter(Role.code == code).first()
    return [role] if role else []


def _merge_role_permissions(roles: list[Role], db: Session) -> dict:
    perms: dict[str, dict] = {}
    if not roles:
        return perms
    role_ids = [r.id for r in roles]
    rows = db.query(RolePermission).filter(RolePermission.role_id.in_(role_ids)).all()
    for rp in rows:
        p = perms.setdefault(rp.permission_key, {
            "view": False, "edit": False, "delete": False, "data_scope": "self",
        })
        p["edit"] = p["edit"] or bool(rp.can_edit)
        p["delete"] = p["delete"] or bool(rp.can_delete)
        # 查看/编辑/删除相互独立：编辑或删除权限自动包含查看；删除不再自动附带编辑权限
        p["view"] = p["view"] or bool(rp.can_view) or p["edit"] or p["delete"]
        if _SCOPE_RANK.get(rp.data_scope or "self", 1) > _SCOPE_RANK.get(p["data_scope"], 1):
            p["data_scope"] = rp.data_scope or "self"
    # 仅保留至少有一项权限的条目
    return {k: v for k, v in perms.items() if v["view"] or v["edit"] or v["delete"]}


def get_effective_permissions(db: Session, user: User) -> dict:
    """返回 {permission_key: {view, edit, delete, data_scope}}。

    - 请求头指定了生效角色（X-Active-Role）时，严格只按该角色授权计算；
    - 未指定生效角色时（如登录接口/内部调用），沿用合并全部已分配角色的兼容逻辑。
    """
    uid = user.id
    active = resolve_active_role(db, user)
    cache_key = (uid, active.id if active else 0)
    cached = _cache.get(cache_key)
    if cached and time.time() - cached[0] < _CACHE_TTL:
        return cached[1]
    if active is not None:
        codes = [active.code]
        if active.code == "admin":
            perms = {k: {"view": True, "edit": True, "delete": True, "data_scope": "all"} for k in PERMISSION_KEYS}
        else:
            perms = _merge_role_permissions([active], db)
    else:
        roles = get_user_roles(db, user)
        codes = [r.code for r in roles]
        legacy_admin = (user.role.value if hasattr(user.role, "value") else str(user.role)) == "admin"
        if "admin" in codes or legacy_admin:
            perms = {k: {"view": True, "edit": True, "delete": True, "data_scope": "all"} for k in PERMISSION_KEYS}
        else:
            perms = _merge_role_permissions(roles, db)
    _cache[cache_key] = (time.time(), perms, codes)
    return perms


def get_data_scope(db: Session, user: User, permission_key: str) -> str | None:
    """返回用户在指定菜单/数据模块上的数据范围：self/dept/unit/all；无查看权限返回 None。"""
    perms = get_effective_permissions(db, user)
    p = perms.get(permission_key)
    if not p or not (p["view"] or p["edit"] or p["delete"]):
        return None
    return p.get("data_scope") or "self"


def has_permission(db: Session, user: User, permission_key: str, action: str = "view") -> bool:
    perms = get_effective_permissions(db, user)
    p = perms.get(permission_key)
    return bool(p and p.get(action))


SCOPE_ORDER = ["self", "dept", "unit", "all"]


def get_scope_options(db: Session, user: User, permission_key: str | None = None) -> list[str]:
    """返回用户可选数据范围：按最大授权范围向下包含的所有层级。"""
    if permission_key:
        max_scope = get_data_scope(db, user, permission_key)
        if not max_scope:
            return ["self"]
        max_rank = _SCOPE_RANK.get(max_scope, 1)
        return [s for s in SCOPE_ORDER if _SCOPE_RANK[s] <= max_rank]
    # 未指定权限项时取所有权限中的最大范围
    perms = get_effective_permissions(db, user)
    max_rank = 1
    for p in perms.values():
        max_rank = max(max_rank, _SCOPE_RANK.get(p.get("data_scope") or "self", 1))
    return [s for s in SCOPE_ORDER if _SCOPE_RANK[s] <= max_rank]


def resolve_requested_scope(db: Session, user: User, permission_key: str, requested: str | None) -> str:
    """校验请求的数据范围不得超过该用户权限最大范围，未指定或非法时取最大范围。"""
    max_scope = get_data_scope(db, user, permission_key) or "self"
    max_rank = _SCOPE_RANK.get(max_scope, 1)
    if requested in _SCOPE_RANK and _SCOPE_RANK[requested] <= max_rank:
        return requested
    return max_scope


def user_rbac_payload(db: Session, user: User) -> dict:
    roles = get_user_roles(db, user)
    active = resolve_active_role(db, user)
    perms = get_effective_permissions(db, user)
    opts = get_scope_options(db, user)
    default_role = None
    if roles:
        default_role = max(roles, key=lambda r: (_ROLE_PRIORITY.get(r.code, 50), -int(r.sort_order or 100), -int(r.id)))
    return {
        "roles": [{"id": r.id, "code": r.code, "name": r.name} for r in roles],
        "permissions": perms,
        "scope_options": opts,
        "default_scope": opts[-1] if opts else "self",
        "active_role_id": active.id if active else None,
        "active_role_code": active.code if active else None,
        "active_role_name": active.name if active else None,
        "default_role_id": default_role.id if default_role else None,
    }


def set_user_roles(db: Session, user: User, role_ids: list[int] | None = None, role_codes: list[str] | None = None):
    """设置用户角色（多角色）并同步旧 role 字段。"""
    roles = []
    if role_ids:
        roles = db.query(Role).filter(Role.id.in_([int(i) for i in role_ids])).all()
    elif role_codes:
        roles = db.query(Role).filter(Role.code.in_(role_codes)).all()
    if not roles:
        default_role = db.query(Role).filter(Role.code == "user").first()
        if default_role:
            roles = [default_role]
    # 防止把系统唯一管理员角色移除导致无管理员？保留给管理员自己控制
    db.query(UserRole).filter(UserRole.user_id == user.id).delete(synchronize_session=False)
    for r in roles:
        db.add(UserRole(user_id=user.id, role_id=r.id))
    codes = [r.code for r in roles]
    if "admin" in codes:
        user.role = LegacyUserRole.admin
    elif "dept_admin" in codes:
        user.role = LegacyUserRole.dept_admin
    else:
        user.role = LegacyUserRole.user
    db.commit()
    clear_permission_cache()


# ── 数据范围 → 部门/单位 ID ──
def get_unit_dept_ids(db: Session, user: User) -> set[int]:
    """获取用户所在二级单位（处级单位）及其下级部门 ID 集合（与原可见范围逻辑一致）。"""
    did = getattr(user, "department_id", None)
    if not did:
        return set()
    dept = getattr(user, "department", None)
    rows = db.execute(text("SELECT id, dwbm, lsdwh FROM departments")).fetchall()
    by_code = {r.dwbm: r for r in rows}
    by_id = {r.id: r for r in rows}
    cur = by_id.get(did)
    if not cur:
        return {did}
    # 向上追溯到处级单位（父级为根直属、lsdwh 长度<=2 时停止）
    guard = 0
    while cur and cur.lsdwh and cur.lsdwh in by_code and guard < 20:
        parent = by_code[cur.lsdwh]
        if parent.lsdwh and len(parent.lsdwh) <= 2:
            break
        cur = parent
        guard += 1
    children_map: dict[str, list[int]] = {}
    for r in rows:
        children_map.setdefault(r.lsdwh or "__root__", []).append(r.id)
    result = {cur.id}
    stack = [cur.dwbm]
    while stack:
        code = stack.pop()
        for cid in children_map.get(code, []):
            if cid not in result:
                result.add(cid)
                child = by_id.get(cid)
                if child:
                    stack.append(child.dwbm)
    return result


def get_dept_subtree_ids(db: Session, user: User) -> set[int]:
    """本部门（3 级及以下）子树：用户所在部门节点及其所有下级部门；若用户直属二级单位则包含该单位子树。"""
    did = getattr(user, "department_id", None)
    if not did:
        return set()
    rows = db.execute(text("SELECT id, dwbm, lsdwh FROM departments")).fetchall()
    children_map: dict[str, list[int]] = {}
    by_id = {r.id: r for r in rows}
    for r in rows:
        children_map.setdefault(r.lsdwh or "__root__", []).append(r.id)
    root_node = by_id.get(did)
    if not root_node:
        return {did}
    result = {did}
    stack = [root_node.dwbm]
    guard = 0
    while stack and guard < 5000:
        guard += 1
        code = stack.pop()
        for cid in children_map.get(code, []):
            if cid not in result:
                result.add(cid)
                child = by_id.get(cid)
                if child:
                    stack.append(child.dwbm)
    return result


def get_scope_visible_dept_ids(db: Session, user: User, scope: str | None) -> set[int] | None:
    """数据范围 → 允许访问的部门 ID 集合（严格按组织层级）：
    all 全校不限；
    unit 本单位：所在二级单位（2级）及全部下级部门；
    dept 本部门：所在部门（3级及以下）及其下级部门（二级单位直属用户为所在单位节点）；
    self 本人：返回所在二级单位范围供未认领数据展示，再叠加本人负责人过滤。
    """
    if scope == "all":
        return None
    if scope == "dept":
        return get_dept_subtree_ids(db, user)
    return get_unit_dept_ids(db, user)


def can_manage_scoped_asset(db: Session, user: User, department_id=None, owner_user_id=None,
                            permission_key: str = "assets", alt_permission_key: str | None = None) -> bool:
    """判断当前用户能否管理某条直接资产（虚拟机等）：本人、管理员或处于其数据范围部门内。"""
    if is_active_admin(user):
        return True
    if owner_user_id is not None and int(owner_user_id) == int(user.id):
        return True
    scopes = []
    for key in (permission_key, alt_permission_key):
        if not key:
            continue
        sc = get_data_scope(db, user, key)
        if sc:
            scopes.append(sc)
    scope = max(scopes, key=lambda s: _SCOPE_RANK.get(s, 1)) if scopes else "self"
    if scope == "self":
        return False
    if scope == "all":
        return True
    allowed = get_scope_visible_dept_ids(db, user, scope) or set()
    if department_id is not None and department_id in allowed:
        return True
    if owner_user_id is not None:
        row = db.query(User.department_id).filter(User.id == owner_user_id).first()
        if row and row[0] in allowed:
            return True
    return False


def get_scope_user_ids(db: Session, user: User, scope: str | None) -> set[int] | None:
    """数据范围 → 所覆盖的用户 ID 集合（用于按“管理员/负责人所属部门”统计数据）。"""
    if scope == "all":
        return None
    if scope == "self":
        return {user.id}
    dept_ids = get_scope_visible_dept_ids(db, user, scope) or set()
    if not dept_ids:
        return set()
    try:
        rows = db.query(User.id).filter(User.department_id.in_(list(dept_ids))).all()
        return {r[0] for r in rows}
    except Exception:
        return set()
