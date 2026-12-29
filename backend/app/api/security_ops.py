"""安全运维 — 椒图主机安全信息（告警、进程、系统用户、端口、软件）与虚拟机/负责人关联。"""
from __future__ import annotations

import re
from math import ceil

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, case, func, or_, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.api.deps import get_current_user
from app.models.qax import (
    QianXinDevice, QianXinServer, QianXinAlert,
    QianXinProcess, QianXinPort, QianXinSoftware,
)
from app.models.vm_inventory import VMInventory
from app.models.asset_inventory import AssetInventory
from app.models.user import User
from app.models.department import Department
from app.models.info_system import InfoSystem
from app.models.system_asset_link import SystemAssetLink
from app.models.scan_result import ScanResult
from app.services.rbac_service import get_data_scope, get_scope_visible_dept_ids

router = APIRouter(prefix="/ops/security", tags=["安全运维"])

_LEVEL_LABELS = {
    "CRITICAL_RISK": "严重",
    "HIGH_RISK": "高危",
    "MIDDLE_RISK": "中危",
    "LOW_RISK": "低危",
    "INFO": "提示",
}
_LEVEL_PRIORITY = ["CRITICAL_RISK", "HIGH_RISK", "MIDDLE_RISK", "LOW_RISK"]
_SOURCE_TYPE_LABEL = {"process": "进程", "port": "端口"}


def _split_tokens(value) -> list[str]:
    if not value:
        return []
    out = []
    for tok in str(value).replace(";", ",").replace("，", ",").split(","):
        tok = tok.strip()
        if tok and tok not in out:
            out.append(tok)
    return out


def _level_priority_case():
    return case(
        (QianXinAlert.level_desc == "CRITICAL_RISK", 0),
        (QianXinAlert.level_desc == "HIGH_RISK", 1),
        (QianXinAlert.level_desc == "MIDDLE_RISK", 2),
        (QianXinAlert.level_desc == "LOW_RISK", 3),
        else_=4,
    )


class _SecurityContext:
    """一次性加载虚拟机、资产负责人、部门、信息系统关联等映射，用于丰富椒图服务器信息。"""

    def __init__(self, db: Session):
        self.db = db
        self.users = {}
        for u in db.query(User.id, User.name, User.username, User.gh, User.phone, User.mobile, User.department_id).all():
            self.users[u.id] = {
                "id": u.id,
                "name": u.name or u.username or "",
                "gh": u.gh or "",
                "phone": u.phone or u.mobile or "",
                "department_id": u.department_id,
            }
        self.depts = {r[0]: r[1] for r in db.query(Department.id, Department.dwmc).all()}
        self.assets = {}
        for a in db.query(
            AssetInventory.vm_name, AssetInventory.owner_user_id, AssetInventory.department_id, AssetInventory.claim_status
        ).all():
            self.assets[a.vm_name] = {
                "owner_user_id": a.owner_user_id,
                "department_id": a.department_id,
                "claim_status": a.claim_status or "",
            }
        self.vm_by_name = {}
        self.ip_to_vm = {}
        ip_vm_names = {}
        mac_to_vms = {}
        for v in db.query(
            VMInventory.id, VMInventory.vm_name, VMInventory.ip_address, VMInventory.mac_address,
            VMInventory.power_state, VMInventory.os_name, VMInventory.vm_folder, VMInventory.remark,
        ).all():
            asset = self.assets.get(v.vm_name, {})
            owner = self.users.get(asset.get("owner_user_id"))
            dept_id = asset.get("department_id")
            vm = {
                "vm_id": v.id,
                "vm_name": v.vm_name,
                "ip_address": v.ip_address or "",
                "power_state": v.power_state or "",
                "os_name": v.os_name or "",
                "vm_folder": v.vm_folder or "",
                "remark": v.remark or "",
                "owner_user_id": asset.get("owner_user_id"),
                "owner_name": owner["name"] if owner else "",
                "owner_gh": owner["gh"] if owner else "",
                "owner_phone": owner["phone"] if owner else "",
                "department_id": dept_id,
                "department_name": self.depts.get(dept_id, ""),
                "claim_status": asset.get("claim_status") or "",
            }
            self.vm_by_name[v.vm_name] = vm
            for ip in _split_tokens(v.ip_address):
                ip_vm_names.setdefault(ip, set()).add(v.vm_name)
            for mac in _split_tokens(v.mac_address):
                mac_to_vms.setdefault(mac.lower(), set()).add(v.vm_name)

        # 兜底1：扫描结果 IP → MAC → 虚拟机（部分虚拟机清单 IP 为空，但交换机扫描有 IP/MAC）
        try:
            scan_rows = db.query(ScanResult.ip_address, ScanResult.mac_address).filter(
                ScanResult.ip_address.isnot(None), ScanResult.ip_address != "",
                ScanResult.mac_address.isnot(None), ScanResult.mac_address != "",
            ).all()
            for ip_raw, mac_raw in scan_rows:
                for ip in _split_tokens(ip_raw):
                    if ip in ip_vm_names:
                        continue
                    for mac in _split_tokens(mac_raw):
                        vms = mac_to_vms.get(mac.lower(), set())
                        if len(vms) == 1:
                            ip_vm_names.setdefault(ip, set()).add(next(iter(vms)))
                            break
        except Exception:
            pass

        # 兜底2：虚拟机备注中明确写出的 IP（仅在无清单/扫描映射时使用）
        ipv4_re = re.compile(r"(?<![\d.])((?:\d{1,3}\.){3}\d{1,3})(?![\d.])")
        for vm_name, vm in self.vm_by_name.items():
            for ip in ipv4_re.findall(vm.get("remark") or ""):
                if ip not in ip_vm_names:
                    ip_vm_names[ip] = {vm_name}

        # 仅唯一匹配的 IP 生效，避免共享管理 IP / IPv6 链路本地地址导致误关联
        for ip, names in ip_vm_names.items():
            if len(names) == 1:
                vm = self.vm_by_name.get(next(iter(names)))
                if vm:
                    self.ip_to_vm[ip] = vm
        # 虚拟机 → 关联信息系统联系人
        self.vm_systems = {}
        rows = db.query(
            SystemAssetLink.asset_key, InfoSystem.id, InfoSystem.system_name,
            InfoSystem.manager_name, InfoSystem.manager_gh, InfoSystem.owner_name, InfoSystem.owner_gh,
        ).join(InfoSystem, InfoSystem.id == SystemAssetLink.info_system_id).filter(
            SystemAssetLink.asset_type == "vm"
        ).all()
        for r in rows:
            self.vm_systems.setdefault(r.asset_key, []).append({
                "id": r.id, "system_name": r.system_name or "",
                "manager_name": r.manager_name or "", "manager_gh": r.manager_gh or "",
                "owner_name": r.owner_name or "", "owner_gh": r.owner_gh or "",
            })
        self.devices = {d.id: d.name for d in db.query(QianXinDevice).all()}
        self.servers = {s.id: s for s in db.query(QianXinServer).all()}

    def match_vm(self, srv: QianXinServer):
        for ip in _split_tokens(srv.ipv4) + _split_tokens(srv.intranet_ip):
            vm = self.ip_to_vm.get(ip)
            if vm:
                return vm
        return self.vm_by_name.get(srv.machine_name)

    def fmt_contacts(self, vm_name: str):
        systems = self.vm_systems.get(vm_name, [])
        managers, owners = [], []
        for s in systems:
            m = s["manager_name"]
            if m and m not in managers:
                managers.append(m)
            o = s["owner_name"]
            if o and o not in owners:
                owners.append(o)
        return {
            "system_names": "、".join(dict.fromkeys(s["system_name"] for s in systems if s["system_name"])),
            "system_managers": "、".join(managers),
            "system_owners": "、".join(owners),
        }


def _scope_servers(db: Session, current_user: User, ctx: _SecurityContext):
    """返回 (允许访问的服务器ID集合或None, 数据范围)。None 表示全校不限。"""
    scope = get_data_scope(db, current_user, "security_ops") or "self"
    if scope == "all":
        return None, scope
    servers = db.query(
        QianXinServer.id, QianXinServer.machine_name, QianXinServer.ipv4, QianXinServer.intranet_ip
    ).all()
    allowed = set()
    if scope == "self":
        uid = current_user.id
        gh = str(current_user.gh or uid)
        managed_vm_names = {
            r[0] for r in db.query(SystemAssetLink.asset_key).join(
                InfoSystem, InfoSystem.id == SystemAssetLink.info_system_id
            ).filter(
                SystemAssetLink.asset_type == "vm",
                or_(InfoSystem.manager_gh == gh, InfoSystem.created_by == uid, InfoSystem.claimed_by == uid),
            ).all() if r[0]
        }
        for s in servers:
            srv_obj = ctx.servers.get(s.id)
            vm = ctx.match_vm(srv_obj) if srv_obj else None
            if vm and (vm.get("owner_user_id") == uid or vm.get("vm_name") in managed_vm_names):
                allowed.add(s.id)
        return allowed, scope
    dept_ids = get_scope_visible_dept_ids(db, current_user, scope) or set()
    if not dept_ids:
        return set(), scope
    dept_users = {u["id"] for u in ctx.users.values() if u.get("department_id") in dept_ids}
    for s in servers:
        srv_obj = ctx.servers.get(s.id)
        vm = ctx.match_vm(srv_obj) if srv_obj else None
        if not vm:
            continue
        if vm.get("department_id") in dept_ids or vm.get("owner_user_id") in dept_users:
            allowed.add(s.id)
    return allowed, scope


def _server_alert_stats(db: Session):
    """按服务器（device_id + machine_uuid）统计告警数量、未处置高危等级与最近告警时间。"""
    rows = db.query(
        QianXinAlert.device_id, QianXinAlert.machine_uuid, QianXinAlert.deal_status,
        QianXinAlert.level_desc, func.count(QianXinAlert.id), func.max(QianXinAlert.standard_timestamp),
    ).group_by(
        QianXinAlert.device_id, QianXinAlert.machine_uuid, QianXinAlert.deal_status, QianXinAlert.level_desc
    ).all()
    stats = {}

    def bucket(dev_id, muuid):
        return stats.setdefault((dev_id, muuid), {
            "alert_total": 0, "alert_unhandled": 0,
            "critical_unhandled": 0, "high_unhandled": 0,
            "middle_unhandled": 0, "low_unhandled": 0,
            "latest_alert_ts": None,
        })

    for dev_id, muuid, deal, level, cnt, max_ts in rows:
        b = bucket(dev_id, muuid)
        cnt = int(cnt or 0)
        b["alert_total"] += cnt
        unhandled = deal == 0 or deal is None
        if unhandled:
            b["alert_unhandled"] += cnt
            if level == "CRITICAL_RISK":
                b["critical_unhandled"] += cnt
            elif level == "HIGH_RISK":
                b["high_unhandled"] += cnt
            elif level == "MIDDLE_RISK":
                b["middle_unhandled"] += cnt
            elif level == "LOW_RISK":
                b["low_unhandled"] += cnt
        if max_ts and (b["latest_alert_ts"] is None or max_ts > b["latest_alert_ts"]):
            b["latest_alert_ts"] = int(max_ts)
    return stats


def _server_asset_counts(db: Session):
    proc = {r[0]: int(r[1] or 0) for r in db.query(
        QianXinProcess.server_id, func.count(QianXinProcess.id)
    ).group_by(QianXinProcess.server_id).all()}
    port = {r[0]: int(r[1] or 0) for r in db.query(
        QianXinPort.server_id, func.count(QianXinPort.id)
    ).group_by(QianXinPort.server_id).all()}
    soft = {r[0]: int(r[1] or 0) for r in db.query(
        QianXinSoftware.server_id, func.count(QianXinSoftware.id)
    ).group_by(QianXinSoftware.server_id).all()}
    user_rows = db.execute(text(
        "SELECT server_id, COUNT(DISTINCT start_user) FROM ("
        " SELECT server_id, start_user FROM qax_processes WHERE start_user IS NOT NULL AND start_user != ''"
        " UNION"
        " SELECT server_id, start_user FROM qax_ports WHERE start_user IS NOT NULL AND start_user != ''"
        ") t GROUP BY server_id"
    )).fetchall()
    users = {r[0]: int(r[1] or 0) for r in user_rows}
    return proc, port, soft, users


def _risk_level(critical_u, high_u, mid_u, low_u):
    if critical_u > 0:
        return "critical"
    if high_u > 0:
        return "high"
    if mid_u > 0:
        return "medium"
    if low_u > 0:
        return "low"
    return "normal"


def _build_server_item(srv: QianXinServer, ctx: _SecurityContext, alert_stats: dict,
                       proc_counts, port_counts, soft_counts, user_counts):
    vm = ctx.match_vm(srv)
    vm_name = vm["vm_name"] if vm else ""
    contacts = ctx.fmt_contacts(vm_name) if vm_name else {"system_names": "", "system_managers": "", "system_owners": ""}
    st = alert_stats.get((srv.device_id, srv.machine_uuid), {})
    alert_total = st.get("alert_total", 0)
    alert_unhandled = st.get("alert_unhandled", 0)
    crit_u = st.get("critical_unhandled", 0)
    high_u = st.get("high_unhandled", 0)
    mid_u = st.get("middle_unhandled", 0)
    low_u = st.get("low_unhandled", 0)
    risk = _risk_level(crit_u, high_u, mid_u, low_u)
    issue_parts = []
    if crit_u:
        issue_parts.append(f"严重 {crit_u}")
    if high_u:
        issue_parts.append(f"高危 {high_u}")
    if mid_u:
        issue_parts.append(f"中危 {mid_u}")
    if low_u:
        issue_parts.append(f"低危 {low_u}")
    issue_text = "未处置告警：" + " / ".join(issue_parts) if issue_parts else ("已处置告警" if alert_total > 0 else "无告警")
    return {
        "id": srv.id,
        "device_id": srv.device_id,
        "device_name": ctx.devices.get(srv.device_id, ""),
        "machine_uuid": srv.machine_uuid or "",
        "machine_name": srv.machine_name or "",
        "ipv4": srv.ipv4 or "",
        "intranet_ip": srv.intranet_ip or "",
        "ipv6": srv.ipv6 or "",
        "operation_system": srv.operation_system or "",
        "kernel_version": srv.kernel_version or "",
        "cpu": srv.cpu or "",
        "memory": srv.memory or "",
        "disk_size_str": srv.disk_size_str or "",
        "machine_group": srv.machine_group or "",
        "online_status": srv.online_status,
        "run_status": srv.run_status,
        "vm_id": vm["vm_id"] if vm else None,
        "vm_name": vm_name,
        "vm_ip": vm["ip_address"] if vm else "",
        "vm_power_state": vm["power_state"] if vm else "",
        "vm_os_name": vm["os_name"] if vm else "",
        "vm_folder": vm["vm_folder"] if vm else "",
        "vm_remark": vm["remark"] if vm else "",
        "owner_user_id": vm["owner_user_id"] if vm else None,
        "owner_name": vm["owner_name"] if vm else "",
        "owner_gh": vm["owner_gh"] if vm else "",
        "owner_phone": vm["owner_phone"] if vm else "",
        "department_id": vm["department_id"] if vm else None,
        "department_name": vm["department_name"] if vm else "",
        "system_names": contacts["system_names"],
        "system_managers": contacts["system_managers"],
        "system_owners": contacts["system_owners"],
        "alert_total": alert_total,
        "alert_unhandled": alert_unhandled,
        "alert_critical_unhandled": crit_u,
        "alert_high_unhandled": high_u,
        "alert_middle_unhandled": mid_u,
        "alert_low_unhandled": low_u,
        "latest_alert_ts": st.get("latest_alert_ts"),
        "risk_level": risk,
        "security_issue": issue_text,
        "port_count": port_counts.get(srv.id, 0),
        "process_count": proc_counts.get(srv.id, 0),
        "software_count": soft_counts.get(srv.id, 0),
        "system_user_count": user_counts.get(srv.id, 0),
        "created_at": srv.created_at.isoformat() if srv.created_at else None,
    }


def _server_allowed_ids_pairs(db: Session, allowed_ids):
    """将允许的服务器ID集合转成告警过滤条件需要的 (device_id, machine_uuid) 分组。"""
    if allowed_ids is None:
        return None
    if not allowed_ids:
        return {}
    rows = db.query(QianXinServer.device_id, QianXinServer.machine_uuid).filter(
        QianXinServer.id.in_(list(allowed_ids))
    ).all()
    grouped = {}
    for dev_id, muuid in rows:
        if muuid:
            grouped.setdefault(dev_id, []).append(muuid)
    return grouped


def _apply_alert_scope(q, grouped):
    if grouped is None:
        return q
    if not grouped:
        return q.filter(QianXinAlert.id < 0)
    conds = []
    for dev_id, uuids in grouped.items():
        conds.append(and_(QianXinAlert.device_id == dev_id, QianXinAlert.machine_uuid.in_(list(set(uuids)))))
    return q.filter(or_(*conds))


def _apply_server_scope_ids(q, allowed_ids, column):
    if allowed_ids is None:
        return q
    if not allowed_ids:
        return q.filter(column < 0)
    return q.filter(column.in_(list(allowed_ids)))


def _server_ids_matching(ctx: _SecurityContext, allowed_ids, kw: str) -> set:
    """按服务器 / 虚拟机 / 负责人 / 部门关键字匹配服务器 ID（用于跨实体搜索）。"""
    out = set()
    for sid, s in ctx.servers.items():
        if allowed_ids is not None and sid not in allowed_ids:
            continue
        vm = ctx.match_vm(s)
        texts = [
            s.machine_name, s.ipv4, s.intranet_ip, s.intranet_ip, s.machine_group,
            vm["vm_name"] if vm else "", vm["owner_name"] if vm else "",
            vm["owner_gh"] if vm else "", vm["department_name"] if vm else "",
        ]
        if any(kw in str(x or "").lower() for x in texts):
            out.add(sid)
    return out


def _serialize_alert(a: QianXinAlert, server=None, ctx: _SecurityContext | None = None, include_raw: bool = False):
    vm = None
    if ctx is not None and server is not None:
        vm = ctx.match_vm(server)
    lv = a.level_desc or ""
    data = {
        "id": a.id,
        "device_id": a.device_id,
        "server_id": server.id if server else None,
        "machine_uuid": a.machine_uuid or "",
        "machine_name": a.machine_name or (server.machine_name if server else ""),
        "vm_name": vm["vm_name"] if vm else "",
        "owner_name": vm["owner_name"] if vm else "",
        "owner_gh": vm["owner_gh"] if vm else "",
        "department_name": vm["department_name"] if vm else "",
        "inner_ip": a.inner_ip or "",
        "attack_ip": a.attack_ip or "",
        "type_name": a.type_name or "",
        "threat_type": a.threat_type or "",
        "threat_source": a.threat_source or "",
        "level_desc": lv,
        "level_label": _LEVEL_LABELS.get(lv, lv),
        "deal_status": a.deal_status,
        "text": a.text or "",
        "description": a.description or "",
        "rule_name": a.rule_name or "",
        "group_name": a.group_name or "",
        "result": a.result,
        "accuracy": a.accuracy,
        "score": a.score,
        "deal_time": a.deal_time,
        "standard_timestamp": a.standard_timestamp,
        "first_happen_time": a.first_happen_time,
        "last_happen_time": a.last_happen_time,
        "event_uuid": a.event_uuid or "",
        "alert_uuid": a.alert_uuid or "",
        "director": a.director or "",
    }
    if include_raw:
        data["raw_json"] = a.raw_json
    return data


def _server_map_by_key(db: Session):
    """(device_id, machine_uuid) 和 inner_ip 到 QianXinServer 的映射。"""
    by_key = {}
    by_ip = {}
    for s in db.query(QianXinServer).all():
        by_key[(s.device_id, s.machine_uuid or "")] = s
        for ip in _split_tokens(s.ipv4) + _split_tokens(s.intranet_ip):
            by_ip[(s.device_id, ip)] = s
    return by_key, by_ip


def _alert_server(a: QianXinAlert, by_key, by_ip):
    s = by_key.get((a.device_id, a.machine_uuid or ""))
    if s:
        return s
    for ip in _split_tokens(a.inner_ip):
        s = by_ip.get((a.device_id, ip))
        if s:
            return s
    return None


@router.get("/servers")
def list_security_servers(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    risk: str = Query("", max_length=16, description="unhandled/high/critical/normal"),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    ctx = _SecurityContext(db)
    allowed_ids, scope = _scope_servers(db, current_user, ctx)
    alert_stats = _server_alert_stats(db)
    proc_counts, port_counts, soft_counts, user_counts = _server_asset_counts(db)

    q = db.query(QianXinServer)
    if allowed_ids is not None:
        if not allowed_ids:
            servers = []
        else:
            servers = q.filter(QianXinServer.id.in_(list(allowed_ids))).all()
    else:
        servers = q.all()
    all_items = [
        _build_server_item(s, ctx, alert_stats, proc_counts, port_counts, soft_counts, user_counts)
        for s in servers
    ]
    # 汇总指标（基于当前数据范围全部服务器，不受搜索/风险筛选影响）
    summary = {
        "server_total": len(all_items),
        "servers_with_alerts": sum(1 for x in all_items if x["alert_total"] > 0),
        "servers_with_unhandled": sum(1 for x in all_items if x["alert_unhandled"] > 0),
        "servers_high_risk": sum(1 for x in all_items if (x["alert_critical_unhandled"] + x["alert_high_unhandled"]) > 0),
        "alert_total": sum(x["alert_total"] for x in all_items),
        "alert_unhandled": sum(x["alert_unhandled"] for x in all_items),
        "alert_critical_unhandled": sum(x["alert_critical_unhandled"] for x in all_items),
        "alert_high_unhandled": sum(x["alert_high_unhandled"] for x in all_items),
        "alert_middle_unhandled": sum(x["alert_middle_unhandled"] for x in all_items),
        "alert_low_unhandled": sum(x["alert_low_unhandled"] for x in all_items),
        "data_scope": scope,
    }

    items = all_items
    if search:
        kw = search.strip().lower()
        items = [x for x in items if any(kw in str(x.get(k) or "").lower() for k in (
            "machine_name", "ipv4", "intranet_ip", "vm_name", "owner_name", "owner_gh",
            "department_name", "machine_group", "operation_system", "system_names",
        ))]
    if risk == "unhandled":
        items = [x for x in items if x["alert_unhandled"] > 0]
    elif risk == "high":
        items = [x for x in items if (x["alert_critical_unhandled"] + x["alert_high_unhandled"]) > 0]
    elif risk == "critical":
        items = [x for x in items if x["alert_critical_unhandled"] > 0]
    elif risk == "normal":
        items = [x for x in items if x["alert_unhandled"] == 0]

    # 待处理优先：严重未处置 > 高危未处置 > 未处置总数 > 告警总数
    items.sort(key=lambda x: (
        -x["alert_critical_unhandled"],
        -x["alert_high_unhandled"],
        -x["alert_unhandled"],
        -x["alert_total"],
        (x.get("machine_name") or "").lower(),
    ))
    total = len(items)
    start = (page - 1) * size
    return {
        "items": items[start:start + size],
        "total": total, "page": page, "size": size,
        "pages": ceil(total / size) if total > 0 else 0,
        "summary": summary,
    }


@router.get("/servers/{server_id}")
def get_security_server(
    server_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    ctx = _SecurityContext(db)
    allowed_ids, _ = _scope_servers(db, current_user, ctx)
    if allowed_ids is not None and server_id not in allowed_ids:
        raise HTTPException(404, "服务器不存在或无权查看")
    srv = db.query(QianXinServer).get(server_id)
    if not srv:
        raise HTTPException(404, "服务器不存在")
    alert_stats = _server_alert_stats(db)
    proc_counts, port_counts, soft_counts, user_counts = _server_asset_counts(db)
    item = _build_server_item(srv, ctx, alert_stats, proc_counts, port_counts, soft_counts, user_counts)
    vm_name = item["vm_name"]
    return {
        "server": item,
        "linked_systems": ctx.vm_systems.get(vm_name, []) if vm_name else [],
        "vm": ctx.vm_by_name.get(vm_name) if vm_name else None,
    }


@router.get("/alerts")
def list_security_alerts(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    level: str = Query("", max_length=32),
    deal_status: int = Query(None),
    server_id: int = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    ctx = _SecurityContext(db)
    allowed_ids, scope = _scope_servers(db, current_user, ctx)
    grouped = _server_allowed_ids_pairs(db, allowed_ids)
    q = _apply_alert_scope(db.query(QianXinAlert), grouped)
    if server_id is not None:
        srv = db.query(QianXinServer).get(server_id)
        if not srv or (allowed_ids is not None and server_id not in allowed_ids):
            return {"items": [], "total": 0, "page": page, "size": size, "pages": 0, "data_scope": scope}
        q = q.filter(
            QianXinAlert.device_id == srv.device_id,
            QianXinAlert.machine_uuid == srv.machine_uuid,
        )
    if search:
        s_kw = search.strip()
        like_kw = f"%{s_kw}%"
        text_cond = or_(
            QianXinAlert.machine_name.like(like_kw),
            QianXinAlert.inner_ip.like(like_kw),
            QianXinAlert.attack_ip.like(like_kw),
            QianXinAlert.type_name.like(like_kw),
            QianXinAlert.threat_type.like(like_kw),
            QianXinAlert.threat_source.like(like_kw),
            QianXinAlert.event_uuid.like(like_kw),
            QianXinAlert.alert_uuid.like(like_kw),
            QianXinAlert.text.like(like_kw),
            QianXinAlert.description.like(like_kw),
        )
        matched_sids = _server_ids_matching(ctx, allowed_ids, s_kw.lower())
        if matched_sids:
            s_conds = [
                and_(QianXinAlert.device_id == ctx.servers[sid].device_id,
                     QianXinAlert.machine_uuid == ctx.servers[sid].machine_uuid)
                for sid in matched_sids
            ]
            q = q.filter(or_(text_cond, *s_conds))
        else:
            q = q.filter(text_cond)
    if level:
        q = q.filter(QianXinAlert.level_desc == level)
    if deal_status is not None:
        q = q.filter(QianXinAlert.deal_status == deal_status)
    total = q.count()
    pages = ceil(total / size) if total > 0 else 0
    pending_first = case((or_(QianXinAlert.deal_status == 0, QianXinAlert.deal_status.is_(None)), 0), else_=1)
    rows = q.order_by(
        pending_first.asc(),
        _level_priority_case().asc(),
        QianXinAlert.standard_timestamp.desc(),
        QianXinAlert.id.desc(),
    ).offset((page - 1) * size).limit(size).all()
    by_key, by_ip = _server_map_by_key(db)
    items = []
    for a in rows:
        srv = _alert_server(a, by_key, by_ip)
        items.append(_serialize_alert(a, srv, ctx))
    return {"items": items, "total": total, "page": page, "size": size, "pages": pages, "data_scope": scope}


@router.get("/alerts/{alert_id}")
def get_security_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """告警完整详情（包含原始 JSON）。"""
    ctx = _SecurityContext(db)
    allowed_ids, _ = _scope_servers(db, current_user, ctx)
    a = db.query(QianXinAlert).get(alert_id)
    if not a:
        raise HTTPException(404, "告警不存在")
    by_key, by_ip = _server_map_by_key(db)
    srv = _alert_server(a, by_key, by_ip)
    if allowed_ids is not None:
        if not srv or srv.id not in allowed_ids:
            raise HTTPException(404, "告警不存在或无权查看")
    return _serialize_alert(a, srv, ctx, include_raw=True)


@router.get("/processes")
def list_security_processes(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    server_id: int = Query(None),
    start_user: str = Query("", max_length=128),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    ctx = _SecurityContext(db)
    allowed_ids, scope = _scope_servers(db, current_user, ctx)
    q = _apply_server_scope_ids(db.query(QianXinProcess), allowed_ids, QianXinProcess.server_id)
    if server_id is not None:
        if allowed_ids is not None and server_id not in allowed_ids:
            return {"items": [], "total": 0, "page": page, "size": size, "pages": 0, "data_scope": scope}
        q = q.filter(QianXinProcess.server_id == server_id)
    if start_user:
        q = q.filter(QianXinProcess.start_user == start_user)
    if search:
        s_kw = search.strip()
        kw = f"%{s_kw}%"
        proc_cond = or_(
            QianXinProcess.process_name.like(kw),
            QianXinProcess.pid.like(kw),
            QianXinProcess.start_user.like(kw),
        )
        matched_sids = _server_ids_matching(ctx, allowed_ids, s_kw.lower())
        if matched_sids:
            q = q.filter(or_(proc_cond, QianXinProcess.server_id.in_(list(matched_sids))))
        else:
            q = q.filter(proc_cond)
    total = q.count()
    pages = ceil(total / size) if total > 0 else 0
    rows = q.order_by(QianXinProcess.server_id.asc(), QianXinProcess.id.asc()).offset(
        (page - 1) * size
    ).limit(size).all()
    servers = {s.id: s for s in db.query(QianXinServer).all()}
    items = []
    for p in rows:
        srv = servers.get(p.server_id)
        vm = ctx.match_vm(srv) if srv else None
        items.append({
            "id": p.id,
            "device_id": p.device_id,
            "server_id": p.server_id,
            "server_name": srv.machine_name if srv else "",
            "server_ip": (srv.ipv4 if srv else "") or "",
            "vm_name": vm["vm_name"] if vm else "",
            "owner_name": vm["owner_name"] if vm else "",
            "owner_gh": vm["owner_gh"] if vm else "",
            "department_name": vm["department_name"] if vm else "",
            "process_name": p.process_name or "",
            "pid": p.pid or "",
            "start_user": p.start_user or "",
            "cpu_percent": p.cpu_percent or "",
            "mem_percent": p.mem_percent or "",
        })
    return {"items": items, "total": total, "page": page, "size": size, "pages": pages, "data_scope": scope}


@router.get("/system-users")
def list_security_system_users(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    server_id: int = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """按服务器聚合系统用户（来自椒图进程和端口的启动用户）。"""
    ctx = _SecurityContext(db)
    allowed_ids, scope = _scope_servers(db, current_user, ctx)
    if server_id is not None:
        if allowed_ids is not None and server_id not in allowed_ids:
            return {"items": [], "total": 0, "page": page, "size": size, "pages": 0, "data_scope": scope}
        target_ids = {server_id}
    else:
        target_ids = allowed_ids
    if target_ids is not None and not target_ids:
        return {"items": [], "total": 0, "page": page, "size": size, "pages": 0, "data_scope": scope}
    where = "start_user IS NOT NULL AND start_user != ''"
    if target_ids is not None:
        ids_sql = ",".join(str(int(i)) for i in sorted(target_ids))
        where += f" AND server_id IN ({ids_sql})"
    rows = db.execute(text(
        "SELECT server_id, start_user, SUM(proc_count), SUM(port_count), SUM(proc_count + port_count) AS total_count FROM ("
        f" SELECT server_id, start_user, COUNT(*) AS proc_count, 0 AS port_count FROM qax_processes WHERE {where} GROUP BY server_id, start_user"
        " UNION ALL"
        f" SELECT server_id, start_user, 0 AS proc_count, COUNT(*) AS port_count FROM qax_ports WHERE {where} GROUP BY server_id, start_user"
        ") t GROUP BY server_id, start_user"
    )).fetchall()
    servers = {s.id: s for s in db.query(QianXinServer).all()}
    items = []
    for r in rows:
        srv = servers.get(r.server_id)
        vm = ctx.match_vm(srv) if srv else None
        items.append({
            "server_id": r.server_id,
            "server_name": srv.machine_name if srv else "",
            "server_ip": (srv.ipv4 if srv else "") or "",
            "vm_name": vm["vm_name"] if vm else "",
            "owner_name": vm["owner_name"] if vm else "",
            "owner_gh": vm["owner_gh"] if vm else "",
            "department_name": vm["department_name"] if vm else "",
            "start_user": r.start_user,
            "process_count": int(r[2] or 0),
            "port_count": int(r[3] or 0),
            "total_count": int(r[4] or 0),
        })
    if search:
        kw = search.strip().lower()
        items = [x for x in items if any(kw in str(x.get(k) or "").lower() for k in (
            "start_user", "server_name", "server_ip", "vm_name", "owner_name", "owner_gh", "department_name",
        ))]
    items.sort(key=lambda x: (-x["total_count"], x["server_id"], x["start_user"].lower()))
    total = len(items)
    start = (page - 1) * size
    return {
        "items": items[start:start + size],
        "total": total, "page": page, "size": size,
        "pages": ceil(total / size) if total > 0 else 0,
        "data_scope": scope,
    }


@router.get("/ports")
def list_security_ports(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    server_id: int = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    ctx = _SecurityContext(db)
    allowed_ids, scope = _scope_servers(db, current_user, ctx)
    q = _apply_server_scope_ids(db.query(QianXinPort), allowed_ids, QianXinPort.server_id)
    if server_id is not None:
        if allowed_ids is not None and server_id not in allowed_ids:
            return {"items": [], "total": 0, "page": page, "size": size, "pages": 0, "data_scope": scope}
        q = q.filter(QianXinPort.server_id == server_id)
    if search:
        kw = f"%{search.strip()}%"
        q = q.filter(or_(
            QianXinPort.port.like(kw),
            QianXinPort.process_name.like(kw),
            QianXinPort.start_user.like(kw),
            QianXinPort.protocol.like(kw),
        ))
    total = q.count()
    pages = ceil(total / size) if total > 0 else 0
    rows = q.order_by(QianXinPort.server_id.asc(), QianXinPort.id.asc()).offset(
        (page - 1) * size
    ).limit(size).all()
    servers = {s.id: s for s in db.query(QianXinServer).all()}
    items = []
    for p in rows:
        srv = servers.get(p.server_id)
        vm = ctx.match_vm(srv) if srv else None
        items.append({
            "id": p.id,
            "server_id": p.server_id,
            "server_name": srv.machine_name if srv else "",
            "server_ip": (srv.ipv4 if srv else "") or "",
            "vm_name": vm["vm_name"] if vm else "",
            "owner_name": vm["owner_name"] if vm else "",
            "port": p.port or "",
            "protocol": p.protocol or "",
            "process_name": p.process_name or "",
            "start_user": p.start_user or "",
            "process_version": p.process_version or "",
        })
    return {"items": items, "total": total, "page": page, "size": size, "pages": pages, "data_scope": scope}


@router.get("/software")
def list_security_software(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    server_id: int = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    ctx = _SecurityContext(db)
    allowed_ids, scope = _scope_servers(db, current_user, ctx)
    q = _apply_server_scope_ids(db.query(QianXinSoftware), allowed_ids, QianXinSoftware.server_id)
    if server_id is not None:
        if allowed_ids is not None and server_id not in allowed_ids:
            return {"items": [], "total": 0, "page": page, "size": size, "pages": 0, "data_scope": scope}
        q = q.filter(QianXinSoftware.server_id == server_id)
    if search:
        kw = f"%{search.strip()}%"
        q = q.filter(or_(
            QianXinSoftware.software_name.like(kw),
            QianXinSoftware.version.like(kw),
            QianXinSoftware.install_path.like(kw),
        ))
    total = q.count()
    pages = ceil(total / size) if total > 0 else 0
    rows = q.order_by(QianXinSoftware.server_id.asc(), QianXinSoftware.id.asc()).offset(
        (page - 1) * size
    ).limit(size).all()
    servers = {s.id: s for s in db.query(QianXinServer).all()}
    items = []
    for p in rows:
        srv = servers.get(p.server_id)
        vm = ctx.match_vm(srv) if srv else None
        items.append({
            "id": p.id,
            "server_id": p.server_id,
            "server_name": srv.machine_name if srv else "",
            "server_ip": (srv.ipv4 if srv else "") or "",
            "vm_name": vm["vm_name"] if vm else "",
            "owner_name": vm["owner_name"] if vm else "",
            "software_name": p.software_name or "",
            "version": p.version or "",
            "install_path": p.install_path or "",
        })
    return {"items": items, "total": total, "page": page, "size": size, "pages": pages, "data_scope": scope}
