"""待办任务 — 个人工作台 API（待认领统计、我的虚拟机/信息系统/域名关联与安全状态）"""
from collections import defaultdict
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import and_, case, func, or_, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.api.deps import get_current_user, require_admin
from app.models.user import User
from app.models.department import Department
from app.models.asset_inventory import AssetInventory
from app.models.vm_inventory import VMInventory
from app.models.domain_inventory import DomainInventory
from app.models.info_system import InfoSystem
from app.models.system_asset_link import SystemAssetLink
from app.models.system_setting import SystemSetting
from app.models.zdns import ZDNSDomainMap
from app.models.f5 import F5VirtualServer, F5PoolMember, F5ApplicationMap
from app.models.scan_result import ScanResult
from app.models.dingjia import DingJiaBackupRecord
from app.models.vm_backup_request import VMBackupRequest
from app.models.vm_backup_exemption import VMBackupExemption
from app.models.qax import QianXinServer, QianXinAlert, QianXinDevice, QianXinPort, QianXinProcess, QianXinSoftware
from app.services.remark_crypto import encrypt_remark, decrypt_remark
from app.services.rbac_service import get_scope_visible_dept_ids, get_dept_subtree_ids, get_unit_dept_ids, resolve_requested_scope, get_scope_options
from app.services.remark_clean import dedup_local_remark

router = APIRouter(prefix="/task-overview", tags=["待办任务-个人"])
my_assets_router = APIRouter(prefix="/my-assets", tags=["我的资产"])

LINK_KEYS = {
    "apply_vm_url": "https://my.nefu.edu.cn/default/index.html#/itemDetail?wid=1366715242959224832",
    "apply_domain_url": "https://my.nefu.edu.cn/default/index.html#/itemDetail?wid=1366715245832323072",
}


# ═══════════════════════ 通用工具 ═══════════════════════

def _is_admin(user) -> bool:
    from app.services.rbac_service import is_active_admin
    return is_active_admin(user)


def current_user_role(user) -> str:
    from app.services.rbac_service import get_active_role_context_code
    code = get_active_role_context_code()
    if code:
        return code
    r = getattr(user, "role", "")
    return r.value if hasattr(r, "value") else str(r)


def _split_tokens(value) -> list[str]:
    """拆分逗号/分号/空白分隔的字符串。"""
    if not value:
        return []
    s = str(value)
    for ch in (",", ";", "，", "；", "\n", "\t", "\r"):
        s = s.replace(ch, " ")
    return [x.strip() for x in s.split(" ") if x.strip()]


def _normalize_domains(values) -> list[str]:
    """从域名/URL 字段中提取规范化域名（去协议、路径、端口）。"""
    res = []
    for raw in values or []:
        for tok in _split_tokens(raw):
            t = tok.lower()
            for p in ("https://", "http://"):
                if t.startswith(p):
                    t = t[len(p):]
            t = t.split("/")[0].split(":")[0].strip(".")
            if t and "." in t and not t.replace(".", "").isdigit():
                if t not in res:
                    res.append(t)
    return res


def _get_top_dept(db: Session, user) -> dict | None:
    """获取用户所在二级单位（处级单位）。"""
    did = getattr(user, "department_id", None)
    if not did:
        return None
    dept = getattr(user, "department", None) or db.query(Department).get(did)
    if not dept:
        return None
    rows = db.execute(text("SELECT id, dwbm, lsdwh, dwmc FROM departments")).fetchall()
    by_dwbm = {r.dwbm: r for r in rows}
    cur = dept
    while getattr(cur, "lsdwh", None) and cur.lsdwh in by_dwbm:
        parent = by_dwbm[cur.lsdwh]
        if parent.lsdwh and len(parent.lsdwh) <= 2:
            break
        cur = parent
    return {"id": cur.id, "name": cur.dwmc}


def _get_links(db: Session) -> dict:
    rows = db.query(SystemSetting).filter(SystemSetting.key.in_(list(LINK_KEYS.keys()))).all()
    saved = {r.key: r.value for r in rows}
    return {k: (saved.get(k) or default) for k, default in LINK_KEYS.items()}


class LinkConfigBody(BaseModel):
    apply_vm_url: str = ""
    apply_domain_url: str = ""


# ═══════════════════════ 跨源关联索引 ═══════════════════════

class _LinkIndex:
    """一次性加载 VM / 交换机 / F5 / ZDNS / 椒图 数据，提供 IP→VM、域名→VM 解析。"""

    def __init__(self, db: Session):
        self.db = db

        # ── VM ──
        self.vms = []
        self.vm_by_name = {}
        self.vm_by_ip = defaultdict(list)
        self.vm_by_mac = defaultdict(list)
        for vm_name, ip_address, mac_address, power_state, os_name in db.query(
            VMInventory.vm_name, VMInventory.ip_address, VMInventory.mac_address,
            VMInventory.power_state, VMInventory.os_name,
        ).all():
            info = {
                "vm_name": vm_name,
                "ip_address": ip_address or "",
                "mac_address": mac_address or "",
                "power_state": power_state or "",
                "os_name": os_name or "",
                "ips": _split_tokens(ip_address),
                "macs": [m.lower() for m in _split_tokens(mac_address)],
            }
            self.vms.append(info)
            self.vm_by_name.setdefault(vm_name, info)
            for ip in info["ips"]:
                self.vm_by_ip[ip].append(info)
            for mac in info["macs"]:
                self.vm_by_mac[mac].append(info)

        # ── 交换机 IP→MAC ──
        # 仅取去重后的 IP↔MAC 对（避免加载全量扫描结果，显著提升速度）
        self.switch_ip_to_mac = defaultdict(list)
        sr_rows = db.execute(text(
            "SELECT DISTINCT ip_address, mac_address FROM scan_results "
            "WHERE ip_address != '' AND mac_address != ''"
        )).fetchall()
        for ip, mac in sr_rows:
            for m in _split_tokens(mac):
                ml = m.lower()
                if ml and ml not in self.switch_ip_to_mac[ip]:
                    self.switch_ip_to_mac[ip].append(ml)

        # ── ZDNS 域名→IP ──
        self.zdns_by_domain = defaultdict(set)
        for domain, ip in db.query(ZDNSDomainMap.domain_name, ZDNSDomainMap.ip_address).filter(
            ZDNSDomainMap.domain_name != "", ZDNSDomainMap.ip_address != "",
        ).all():
            self.zdns_by_domain[domain.lower()].add(ip.strip())

        # ── 域名物理表 ──
        self.domain_inv_by_domain = defaultdict(set)
        for domain, ip in db.query(DomainInventory.domain_name, DomainInventory.ip_address).filter(
            DomainInventory.domain_name != "",
        ).all():
            for tok in _split_tokens(ip):
                self.domain_inv_by_domain[domain.lower()].add(tok)

        # ── F5 ──
        self.f5app_by_domain = defaultdict(list)
        self.f5app_by_vsip = defaultdict(list)
        for f5_device_id, domain_name, vs_name, vs_ip, vs_port, pool_name, rule_name, member_ip, source in db.query(
            F5ApplicationMap.f5_device_id,
            F5ApplicationMap.domain_name, F5ApplicationMap.vs_name, F5ApplicationMap.vs_ip,
            F5ApplicationMap.vs_port, F5ApplicationMap.pool_name, F5ApplicationMap.rule_name,
            F5ApplicationMap.member_ip, F5ApplicationMap.source,
        ).all():
            item = {
                "f5_device_id": f5_device_id,
                "domain": (domain_name or "").lower(),
                "vs_name": vs_name or "",
                "vs_ip": vs_ip or "",
                "vs_port": vs_port,
                "pool_name": pool_name or "",
                "rule_name": rule_name or "",
                "member_ip": (member_ip or "").strip(),
                "source": source or "",
            }
            if domain_name:
                self.f5app_by_domain[domain_name.lower()].append(item)
            if vs_ip:
                self.f5app_by_vsip[vs_ip].append(item)

        self.vs_by_ip = defaultdict(list)
        for f5_device_id, name, vs_ip, vs_port, pool_name in db.query(
            F5VirtualServer.f5_device_id, F5VirtualServer.name,
            F5VirtualServer.vs_ip, F5VirtualServer.vs_port, F5VirtualServer.pool_name,
        ).all():
            if vs_ip:
                self.vs_by_ip[vs_ip].append({
                    "f5_device_id": f5_device_id,
                    "name": name or "",
                    "vs_ip": vs_ip,
                    "vs_port": vs_port,
                    "pool_name": pool_name or "",
                })

        self.pool_members = defaultdict(list)
        for f5_device_id, pool_name, member_ip in db.query(
            F5PoolMember.f5_device_id, F5PoolMember.pool_name, F5PoolMember.member_ip,
        ).filter(F5PoolMember.member_ip != "").all():
            key = (f5_device_id, pool_name or "")
            if member_ip not in self.pool_members[key]:
                self.pool_members[key].append(member_ip)

        # ── 椒图服务器：IP → 服务器 ──
        self.qax_by_ip = defaultdict(list)
        self.qax_by_id = {}
        self.qax_device_names = {d.id: d.name for d in db.query(QianXinDevice).all()}
        for srv in db.query(QianXinServer).all():
            self.qax_by_id[srv.id] = srv
            ips = _split_tokens(srv.ipv4) + _split_tokens(srv.intranet_ip)
            for ip in ips:
                lst = self.qax_by_ip[ip]
                if all(x.id != srv.id for x in lst):
                    lst.append(srv)

        # ── 虚拟机操作系统统一规则：椒图 OS 优先，无则回退虚拟化采集 OS ──
        for vm_info in self.vms:
            eff_os = vm_info.get("os_name") or ""
            found_os = ""
            for ip in vm_info.get("ips", []):
                for srv in self.qax_by_ip.get(ip, []):
                    if srv.operation_system and srv.operation_system.strip():
                        found_os = srv.operation_system.strip()
                        break
                if found_os:
                    break
            if found_os:
                eff_os = found_os
            vm_info["os_name"] = eff_os

        # ── 椒图资产详情实际计数（qax_servers 列表接口无计数，按详情表统计） ──
        self.server_counts = {}
        for model, key in ((QianXinPort, "ports"), (QianXinProcess, "processes"), (QianXinSoftware, "software")):
            for sid, cnt in db.query(model.server_id, func.count(model.id)).group_by(model.server_id).all():
                self.server_counts.setdefault(sid, {})[key] = int(cnt or 0)

        # ── 告警聚合：(device_id, machine_uuid) → 统计 ──
        self.alert_stats = {}
        stat_rows = db.query(
            QianXinAlert.device_id,
            QianXinAlert.machine_uuid,
            func.count(QianXinAlert.id),
            func.sum(case((or_(QianXinAlert.deal_status == 0, QianXinAlert.deal_status.is_(None)), 1), else_=0)),
            func.sum(case((QianXinAlert.level_desc.in_(["CRITICAL_RISK", "HIGH_RISK"]), 1), else_=0)),
            func.max(QianXinAlert.standard_timestamp),
        ).group_by(QianXinAlert.device_id, QianXinAlert.machine_uuid).all()
        for dev_id, muuid, cnt, unhandled, high, last_ts in stat_rows:
            self.alert_stats[(dev_id, muuid)] = {
                "total": int(cnt or 0),
                "unhandled": int(unhandled or 0),
                "high": int(high or 0),
                "last_time": int(last_ts) if last_ts else None,
            }



    def find_vms_by_ip(self, ip: str) -> list[dict]:
        """IP → VM 列表：优先 VM IP 直接匹配，否则交换机 MAC 兜底。"""
        if not ip:
            return []
        found = list(self.vm_by_ip.get(ip, []))
        if found:
            return found
        for mac in self.switch_ip_to_mac.get(ip, []):
            for vm in self.vm_by_mac.get(mac, []):
                if vm not in found:
                    found.append(vm)
        return found

    def find_vms_by_ips(self, ips) -> list[tuple[dict, str]]:
        result = []
        seen = set()
        for ip in ips:
            for vm in self.find_vms_by_ip(ip):
                if vm["vm_name"] not in seen:
                    seen.add(vm["vm_name"])
                    result.append((vm, ip))
        return result

    def find_qax_servers_by_ips(self, ips) -> list[dict]:
        servers = []
        seen = set()
        for ip in ips:
            for srv in self.qax_by_ip.get(ip, []):
                if srv.id not in seen:
                    seen.add(srv.id)
                    servers.append(srv)
        return servers

    def server_dict(self, srv: QianXinServer) -> dict:
        cnt = self.server_counts.get(srv.id, {})
        return {
            "server_id": srv.id,
            "device_id": srv.device_id,
            "device_name": self.qax_device_names.get(srv.device_id, ""),
            "machine_uuid": srv.machine_uuid,
            "machine_name": srv.machine_name or "",
            "ipv4": srv.ipv4 or "",
            "intranet_ip": srv.intranet_ip or "",
            "ipv6": srv.ipv6 or "",
            "operation_system": srv.operation_system or "",
            "kernel_version": srv.kernel_version or "",
            "cpu": srv.cpu or "",
            "memory": srv.memory or "",
            "disk_size_str": srv.disk_size_str or "",
            "online_status": srv.online_status or 0,
            "run_status": srv.run_status or 0,
            "machine_group": srv.machine_group or "",
            "port_count": cnt.get("ports", srv.port_count or 0),
            "process_count": cnt.get("processes", srv.process_count or 0),
            "software_count": cnt.get("software", srv.software_count or 0),
            "web_count": srv.web_count or 0,
            "web_server_count": srv.web_server_count or 0,
            "database_count": srv.database_count or 0,
        }

    def alerts_for_servers(self, servers: list) -> dict:
        total = unhandled = high = 0
        last_time = None
        for srv in servers:
            st = self.alert_stats.get((srv.device_id, srv.machine_uuid))
            if not st:
                continue
            total += st["total"]
            unhandled += st["unhandled"]
            high += st["high"]
            if st["last_time"] and (not last_time or st["last_time"] > last_time):
                last_time = st["last_time"]
        return {"total": total, "unhandled": unhandled, "high": high, "last_time": last_time}

    def resolve_domain(self, domain: str) -> dict:
        """按准确链路解析域名关联：
        域名 → ZDNS/物理表公网 IP → F5 VS → VS 上该域名的 iRules 规则(域名→Pool) → Pool 成员 IP → 虚拟机。
        若该域名在 VS 上无规则映射，则回退 VS 默认 Pool 成员；无 VS 时公网 IP 直接匹配虚拟机。
        """
        d = (domain or "").lower().strip()
        ips = set(self.zdns_by_domain.get(d, set())) | set(self.domain_inv_by_domain.get(d, set()))
        f5_members = set()
        f5_chain = []
        chain_seen = set()

        def _add_f5(vs_name, vs_ip, vs_port, pool_name, rule_name=""):
            key = (vs_name, vs_ip, str(vs_port), pool_name, rule_name)
            if key not in chain_seen:
                chain_seen.add(key)
                f5_chain.append({
                    "vs_name": vs_name or "", "vs_ip": vs_ip or "",
                    "vs_port": vs_port, "pool_name": pool_name or "",
                    "rule_name": rule_name or "",
                })

        # 公网 IP 匹配 F5 VS
        matched_vs = []
        for ip in ips:
            for vs in self.vs_by_ip.get(ip, []):
                if all(v["f5_device_id"] != vs["f5_device_id"] or v["name"] != vs["name"] for v in matched_vs):
                    matched_vs.append(vs)

        if matched_vs:
            for vs in matched_vs:
                # 仅取该域名在该 VS 上的 iRule 规则映射（不混入同 VIP 其他域名的 Pool）
                vs_app_rows = [
                    app for app in self.f5app_by_domain.get(d, [])
                    if app.get("source") == "irule"
                    and app.get("f5_device_id") == vs.get("f5_device_id")
                    and (
                        (app.get("vs_name") and app.get("vs_name") == vs.get("name"))
                        or (app.get("vs_ip") == vs.get("vs_ip") and app.get("vs_port") == vs.get("vs_port"))
                    )
                ]
                if vs_app_rows:
                    for app in vs_app_rows:
                        _add_f5(app["vs_name"], app["vs_ip"], app["vs_port"], app["pool_name"], app["rule_name"])
                        if app["member_ip"]:
                            f5_members.add(app["member_ip"])
                elif vs.get("pool_name"):
                    # 无该域名的规则映射：按 F5 语义回退 VS 直接绑定的默认 Pool
                    _add_f5(vs["name"], vs["vs_ip"], vs["vs_port"], vs["pool_name"])
                    for mip in self.pool_members.get((vs["f5_device_id"], vs["pool_name"]), []):
                        f5_members.add(mip)
                else:
                    _add_f5(vs["name"], vs["vs_ip"], vs["vs_port"], "")
        else:
            # 公网 IP 未匹配到 VS：按域名规则映射兜底，否则公网 IP 直接匹配虚拟机
            domain_app_rows = [
                app for app in self.f5app_by_domain.get(d, [])
                if app.get("source") == "irule"
            ]
            if domain_app_rows:
                for app in domain_app_rows:
                    _add_f5(app["vs_name"], app["vs_ip"], app["vs_port"], app["pool_name"], app["rule_name"])
                    if app["member_ip"]:
                        f5_members.add(app["member_ip"])

        vms = []
        seen_vm = set()

        def _add_vms(pairs, via: str):
            for vm, ip in pairs:
                if vm["vm_name"] in seen_vm:
                    continue
                seen_vm.add(vm["vm_name"])
                vms.append({
                    "vm_name": vm["vm_name"],
                    "ip_address": vm["ip_address"],
                    "match_ip": ip,
                    "power_state": vm["power_state"],
                    "os_name": vm["os_name"],
                    "via": via,
                })

        if not matched_vs and not f5_chain:
            # 无 F5 介入：域名公网 IP 直接指向虚拟机
            _add_vms(self.find_vms_by_ips(ips), "direct")
        # F5 规则/Pool 成员内网 IP → 虚拟机
        if f5_members:
            _add_vms(self.find_vms_by_ips(f5_members), "f5")

        return {
            "ips": sorted(ips),
            "f5_members": sorted(f5_members),
            "f5_chain": f5_chain,
            "vms": vms,
        }


# ═══════════════════════ 个人数据集 ═══════════════════════

def _get_backup_map(db: Session, vm_names) -> dict:
    """只查询指定虚拟机的鼎甲备份最新记录（避免全表加载）。"""
    names = [n for n in set(vm_names or []) if n]
    if not names:
        return {}
    result = {}
    for rec in db.query(DingJiaBackupRecord).filter(DingJiaBackupRecord.vm_name.in_(names)).all():
        cur = result.get(rec.vm_name)
        rt = rec.last_run_time
        if cur is None or (rt and (not cur["last_run_time"] or rt > cur["last_run_time"])):
            result[rec.vm_name] = {
                "last_run_time": rt,
                "state": rec.state or "",
                "last_run_result": rec.last_run_result or "",
                "versions": rec.backup_versions or 0,
            }
    return result


def _get_vm_link_info(db: Session, vm_names) -> dict:
    """从资产关联（SystemAssetLink）获取虚拟机所在的系统名称与角色。"""
    names = [n for n in set(vm_names or []) if n]
    if not names:
        return {}
    rows = db.query(
        SystemAssetLink.asset_key,
        SystemAssetLink.asset_label,
        InfoSystem.system_name,
    ).join(
        InfoSystem, InfoSystem.id == SystemAssetLink.info_system_id,
    ).filter(
        SystemAssetLink.asset_type == "vm",
        SystemAssetLink.asset_key.in_(names),
    ).all()
    collected = defaultdict(lambda: {"systems": [], "roles": []})
    for vm_name, asset_label, system_name in rows:
        bucket = collected[vm_name]
        if system_name and system_name not in bucket["systems"]:
            bucket["systems"].append(system_name)
        if asset_label and asset_label not in bucket["roles"]:
            bucket["roles"].append(asset_label)
    return {
        vm_name: {
            "system_names": "、".join(sorted(v["systems"])),
            "roles": "、".join(v["roles"]),
        }
        for vm_name, v in collected.items()
    }


def _fmt_contact(name, gh) -> str:
    name = (name or "").strip()
    gh = (gh or "").strip()
    if not name and not gh:
        return ""
    if name and gh and gh not in name:
        return f"{name}({gh})"
    return name or gh


def _get_vm_contact_info(db: Session, vm_names) -> dict:
    """从资产关联的信息系统获取虚拟机关联系统的管理员与负责人信息。"""
    names = [n for n in set(vm_names or []) if n]
    if not names:
        return {}
    rows = db.query(
        SystemAssetLink.asset_key,
        InfoSystem.manager_name, InfoSystem.manager_gh,
        InfoSystem.owner_name, InfoSystem.owner_gh,
    ).join(
        InfoSystem, InfoSystem.id == SystemAssetLink.info_system_id,
    ).filter(
        SystemAssetLink.asset_type == "vm",
        SystemAssetLink.asset_key.in_(names),
    ).all()
    collected = defaultdict(lambda: {"managers": [], "owners": []})
    for vm_name, m_name, m_gh, o_name, o_gh in rows:
        bucket = collected[vm_name]
        mgr = _fmt_contact(m_name, m_gh)
        if mgr and mgr not in bucket["managers"]:
            bucket["managers"].append(mgr)
        own = _fmt_contact(o_name, o_gh)
        if own and own not in bucket["owners"]:
            bucket["owners"].append(own)
    return {
        vm_name: {
            "managers": "、".join(v["managers"]),
            "owners": "、".join(v["owners"]),
        }
        for vm_name, v in collected.items()
    }


def _build_my_vms(db: Session, user: User, idx: _LinkIndex, scope: str = "self") -> list[dict]:
    gh_me = str(user.gh or user.id)
    if scope == "self":
        # 本人数据范围：仅本人认领（负责人为本人）的虚拟机，避免展示未认领/他人数据导致无权限查看
        rows = db.query(AssetInventory, VMInventory).join(
            VMInventory, VMInventory.vm_name == AssetInventory.vm_name,
        ).filter(
            AssetInventory.owner_user_id == user.id,
        ).all()
    elif scope == "all":
        rows = db.query(AssetInventory, VMInventory).join(
            VMInventory, VMInventory.vm_name == AssetInventory.vm_name,
        ).all()
    else:
        allowed_depts = get_scope_visible_dept_ids(db, user, scope) or set()
        if not allowed_depts:
            rows = []
        else:
            rows = db.query(AssetInventory, VMInventory).join(
                VMInventory, VMInventory.vm_name == AssetInventory.vm_name,
            ).outerjoin(User, User.id == AssetInventory.owner_user_id).filter(
                or_(AssetInventory.department_id.in_(list(allowed_depts)),
                    User.department_id.in_(list(allowed_depts)))
            ).all()

    dept_names = {d.id: d.dwmc for d in db.query(Department).all()}
    vm_names_all = [vm.vm_name for _, vm in rows]
    backup_map = _get_backup_map(db, vm_names_all)
    link_info_map = _get_vm_link_info(db, vm_names_all)
    pending_reqs = {}
    if vm_names_all:
        for req in db.query(VMBackupRequest).filter(
            VMBackupRequest.vm_name.in_(vm_names_all),
            VMBackupRequest.status == "pending",
        ).all():
            pending_reqs[req.vm_name] = req
    exemptions = {}
    if vm_names_all:
        for ex in db.query(VMBackupExemption).filter(
            VMBackupExemption.vm_name.in_(vm_names_all),
            VMBackupExemption.status.in_(["pending", "processed"]),
        ).all():
            exemptions[ex.vm_name] = ex
    items = []
    seen = set()
    for asset, vm in rows:
        if vm.vm_name in seen:
            continue
        seen.add(vm.vm_name)

        vm_ips = _split_tokens(vm.ip_address)
        query_ips = list(vm_ips)
        if not query_ips:
            for mac in _split_tokens(vm.mac_address):
                query_ips.extend(idx.switch_ip_to_mac.get(mac.lower(), []))

        servers = idx.find_qax_servers_by_ips(query_ips)
        alerts = idx.alerts_for_servers(servers)
        primary_srv = idx.server_dict(servers[0]) if servers else None
        # 操作系统优先椒图数据，无椒图数据时使用虚拟化采集数据
        effective_os = next(
            (s.operation_system.strip() for s in servers
             if s.operation_system and s.operation_system.strip()),
            vm.os_name or "",
        )

        bk = backup_map.get(vm.vm_name)
        last_backup = bk["last_run_time"] if bk else None
        backup_stale = False
        if last_backup:
            backup_stale = (datetime.now() - last_backup).days > 15

        items.append({
            "vm_id": vm.id,
            "vm_name": vm.vm_name,
            "system_names": link_info_map.get(vm.vm_name, {}).get("system_names", ""),
            "roles": link_info_map.get(vm.vm_name, {}).get("roles", ""),
            "ip_address": vm.ip_address or "",
            "primary_ip": vm_ips[0] if vm_ips else "",
            "mac_address": vm.mac_address or "",
            "power_state": vm.power_state or "",
            "os_name": effective_os,
            "cpu_count": vm.cpu_count,
            "memory_gb": vm.memory_gb,
            "provisioned_gb": vm.provisioned_gb,
            "used_gb": vm.used_gb,
            "resource_pool": vm.resource_pool or "",
            "vm_folder": vm.vm_folder or "",
            "remark": vm.remark or "",
            "local_remark": decrypt_remark(asset.local_remark),
            "department_id": asset.department_id,
            "department_name": dept_names.get(asset.department_id, ""),
            "claim_status": asset.claim_status or "unlinked",
            "claimed_at": asset.claimed_at.isoformat() if asset.claimed_at else None,
            "owner_user_id": asset.owner_user_id,
            "source_status": getattr(vm, "source_status", None) or "active",
            "deleted_in_vcenter_at": (
                vm.deleted_in_vcenter_at.isoformat()
                if getattr(vm, "deleted_in_vcenter_at", None) else None
            ),
            "backup_requested": vm.vm_name in pending_reqs,
            "backup_requested_at": (
                pending_reqs[vm.vm_name].requested_at.isoformat()
                if vm.vm_name in pending_reqs and pending_reqs[vm.vm_name].requested_at else None
            ),
            "backup_requested_by_name": (
                pending_reqs[vm.vm_name].requested_by_name if vm.vm_name in pending_reqs else ""
            ),
            "backup_exemption_status": exemptions[vm.vm_name].status if vm.vm_name in exemptions else "",
            "backup_exempted": vm.vm_name in exemptions,
            "backup_exemption_marked_at": (
                exemptions[vm.vm_name].marked_at.isoformat()
                if vm.vm_name in exemptions and exemptions[vm.vm_name].marked_at else None
            ),
            "backup_exemption_marked_by_name": (
                exemptions[vm.vm_name].marked_by_name if vm.vm_name in exemptions else ""
            ),
            "backup_exemption_processed_at": (
                exemptions[vm.vm_name].processed_at.isoformat()
                if vm.vm_name in exemptions and exemptions[vm.vm_name].processed_at else None
            ),
            "backup_exemption_processed_by_name": (
                exemptions[vm.vm_name].processed_by_name if vm.vm_name in exemptions else ""
            ),
            "backup": {
                "has_backup": bk is not None,
                "last_backup_time": last_backup.isoformat() if last_backup else None,
                "stale": backup_stale,
                "state": bk["state"] if bk else "",
                "last_run_result": bk["last_run_result"] if bk else "",
                "versions": bk["versions"] if bk else 0,
            },
            "qax": {
                "installed": bool(servers),
                **({"server": primary_srv} if primary_srv else {}),
            },
            "alerts": alerts,
        })
    items.sort(key=lambda x: (0 if x["power_state"] == "poweredOn" else 1, x["vm_name"].lower()))
    return items


def _summarize_vms(items: list[dict]) -> dict:
    return {
        "total": len(items),
        "backed_up": sum(1 for i in items if i["backup"]["has_backup"]),
        "not_backed_up": sum(1 for i in items if not i["backup"]["has_backup"]),
        "backup_stale": sum(1 for i in items if i["backup"]["has_backup"] and i["backup"]["stale"]),
        "qax_installed": sum(1 for i in items if i["qax"]["installed"]),
        "qax_missing": sum(1 for i in items if not i["qax"]["installed"]),
        "with_alerts": sum(1 for i in items if i["alerts"]["total"] > 0),
        "alerts_total": sum(i["alerts"]["total"] for i in items),
        "alerts_unhandled": sum(i["alerts"]["unhandled"] for i in items),
        "backup_requested": sum(1 for i in items if i.get("backup_requested")),
        "backup_exempted": sum(1 for i in items if i.get("backup_exempted")),
        "backup_exemption_pending": sum(1 for i in items if i.get("backup_exemption_status") == "pending"),
        "deleted_vm": sum(1 for i in items if (i.get("source_status") or "active") == "deleted_in_vcenter"),
    }


def _build_my_systems(db: Session, user: User, idx: _LinkIndex, scope: str = "self") -> list[dict]:
    gh = str(user.gh or user.id)
    q = db.query(InfoSystem).filter(
        InfoSystem.system_name.isnot(None),
        InfoSystem.system_name != "",
    )
    if scope == "self":
        # 本人数据范围：管理员工号为本人；或管理员尚未指定时由本人创建/认领的系统
        q = q.filter(or_(
            InfoSystem.manager_gh == gh,
            and_(
                or_(InfoSystem.manager_gh.is_(None), InfoSystem.manager_gh == ""),
                or_(InfoSystem.created_by == user.id, InfoSystem.claimed_by == user.id),
            ),
        ))
    elif scope != "all":
        allowed_depts = get_scope_visible_dept_ids(db, user, scope) or set()
        if not allowed_depts:
            return []
        urows = db.query(User.gh, User.id).filter(User.department_id.in_(list(allowed_depts))).all()
        ghs = [r[0] for r in urows if r[0]]
        uids = [r[1] for r in urows]
        conds = [InfoSystem.dept_id.in_(list(allowed_depts))]
        if ghs:
            conds.append(InfoSystem.manager_gh.in_(ghs))
        if uids:
            # 已指定管理员按管理员部门归属；管理员为空才按创建人/认领人归属
            conds.append(and_(
                or_(InfoSystem.manager_gh.is_(None), InfoSystem.manager_gh == ""),
                or_(InfoSystem.created_by.in_(uids), InfoSystem.claimed_by.in_(uids)),
            ))
        q = q.filter(or_(*conds))
    systems = q.order_by(InfoSystem.system_name).all()
    if not systems:
        return []

    dept_names = {d.id: d.dwmc for d in db.query(Department).all()}
    sys_ids = [s.id for s in systems]
    links = db.query(SystemAssetLink).filter(SystemAssetLink.info_system_id.in_(sys_ids)).all()
    links_by_sys = defaultdict(list)
    for l in links:
        links_by_sys[l.info_system_id].append(l)

    result = []
    for s in systems:
        domains = _normalize_domains([s.domain, s.entry_url])
        vms = []
        seen = set()
        linked_all = links_by_sys.get(s.id, [])
        linked_type_counts = defaultdict(int)

        # 以「资产关联」（system_asset_links）为准，不再使用域名/IP 推断
        for l in linked_all:
            linked_type_counts[l.asset_type] += 1
            if l.asset_type == "domain" and l.asset_key:
                for d in _normalize_domains([l.asset_key]):
                    if d not in domains:
                        domains.append(d)
            elif l.asset_type == "vm" and l.asset_key:
                if l.asset_key in seen:
                    continue
                seen.add(l.asset_key)
                vm = idx.vm_by_name.get(l.asset_key)
                vms.append({
                    "vm_name": l.asset_key,
                    "ip_address": vm["ip_address"] if vm else "",
                    "power_state": vm["power_state"] if vm else "",
                    "os_name": vm["os_name"] if vm else "",
                    "via": "linked",
                    "role": l.asset_label or "",
                    "notes": l.notes or "",
                    "link_id": l.id,
                })

        result.append({
            "id": s.id,
            "system_name": s.system_name or "",
            "system_type": s.system_type or "",
            "sub_type": s.sub_type or "",
            "domain": s.domain or "",
            "domains": domains,
            "ip_address": s.ip_address or "",
            "entry_url": s.entry_url or "",
            "manager_name": s.manager_name or "",
            "dept_id": s.dept_id,
            "dept_name": s.dept_name or dept_names.get(s.dept_id, ""),
            "vendor_name": s.vendor_name or "",
            "fill_type": s.fill_type or "",
            "vm_count": len(vms),
            "vms": vms,
            "linked": len(vms) > 0,
            "linked_asset_total": len(linked_all),
            "linked_types": dict(linked_type_counts),
        })
    return result


def _build_my_domains(db: Session, user: User, idx: _LinkIndex, scope: str = "self") -> list[dict]:
    gh_me = str(user.gh or user.id)
    if scope == "self":
        # 本人数据范围：仅本人认领（负责人为本人）的域名，避免展示关联但属于他人的域名
        domains = db.query(DomainInventory).filter(
            DomainInventory.domain_name != "",
            DomainInventory.owner_user_id == user.id,
        ).order_by(DomainInventory.domain_name).all()
    elif scope == "all":
        domains = db.query(DomainInventory).filter(
            DomainInventory.domain_name != "",
        ).order_by(DomainInventory.domain_name).all()
    else:
        allowed_depts = get_scope_visible_dept_ids(db, user, scope) or set()
        if not allowed_depts:
            domains = []
        else:
            urows = db.query(User.id).filter(User.department_id.in_(list(allowed_depts))).all()
            uids = [r[0] for r in urows] or [-1]
            conds = [DomainInventory.department_id.in_(list(allowed_depts)), DomainInventory.owner_user_id.in_(uids)]
            # 部门内信息系统的域名关联
            sys_rows = db.query(InfoSystem).filter(or_(
                InfoSystem.dept_id.in_(list(allowed_depts)),
                InfoSystem.created_by.in_(uids),
                InfoSystem.claimed_by.in_(uids),
            )).all()
            dep_domains = set()
            for sr in sys_rows:
                for d in _normalize_domains([sr.domain, sr.entry_url]):
                    dep_domains.add(d.lower())
            if dep_domains:
                conds.append(func.lower(DomainInventory.domain_name).in_(list(dep_domains)))
            domains = db.query(DomainInventory).filter(
                DomainInventory.domain_name != "",
                or_(*conds),
            ).order_by(DomainInventory.domain_name).all()
    if not domains:
        return []
    dept_names = {d.id: d.dwmc for d in db.query(Department).all()}
    result = []
    for d in domains:
        resolved = idx.resolve_domain(d.domain_name)
        ips = resolved["ips"] or _split_tokens(d.ip_address)
        result.append({
            "id": d.id,
            "domain_name": d.domain_name,
            "record_type": d.record_type or "",
            "ip_address": d.ip_address or "",
            "source": d.source or "",
            "source_type": d.source_type or "",
            "claim_status": d.claim_status or "",
            "dept_id": d.department_id,
            "dept_name": dept_names.get(d.department_id, ""),
            "resolved_ips": ips,
            "f5_members": resolved["f5_members"],
            "f5_chain": resolved["f5_chain"],
            "vm_count": len(resolved["vms"]),
            "vms": resolved["vms"],
            "linked": len(resolved["vms"]) > 0,
        })
    return result


def _todo_counts(db: Session, user: User, top_dept: dict | None, scope: str = "self") -> dict:
    """待认领数量 = 本单位未认领 ∪ 未关联部门（未关联资产）的未认领数据。

    与信息资产管理页面筛选口径一致，按标识去重。
    虚拟机待认领使用轻量 SQL 直接统计（不再加载并增强全量 VM 列表），域名/信息系统复用资产接口口径。
    """
    from app.api.assets import (
        get_dept_domains, get_dept_systems, _get_visible_dept_ids, _get_sub_dept_ids,
    )
    huge = 100000
    did = top_dept["id"] if top_dept else None
    role_val = current_user_role(user)
    is_normal = role_val not in ("admin", "dept_admin")
    # 待办数据范围按任务页所选范围：self/unit 使用本单位，dept 使用本部门子树，all 全校
    if scope == "all":
        visible = None
    elif scope == "dept":
        visible = get_dept_subtree_ids(db, user) or ({user.department_id} if getattr(user, "department_id", None) else set())
    else:
        visible = get_unit_dept_ids(db, user)

    def _vm_unclaimed_dept(dept_id) -> set:
        try:
            if scope == "all":
                where = "1=1"
            else:
                if not visible:
                    return set()
                ph = ",".join(str(int(x)) for x in visible)
                where = f"a.department_id IN ({ph})"
            rows = db.execute(text(
                f"SELECT DISTINCT v.vm_name FROM vm_inventory v "
                f"LEFT JOIN asset_inventory a ON v.vm_name = a.vm_name "
                f"LEFT JOIN users u ON a.owner_user_id = u.id "
                f"WHERE {where} AND v.vm_name IS NOT NULL AND v.vm_name != '' "
                f"AND (COALESCE(u.name, u.username) IS NULL OR COALESCE(u.name, u.username) = '')"
            )).fetchall()
            return {r[0] for r in rows if r[0]}
        except Exception:
            return set()

    def _vm_unclaimed_unlinked() -> set:
        try:
            sql = (
                "SELECT DISTINCT v.vm_name FROM vm_inventory v "
                "LEFT JOIN asset_inventory a ON v.vm_name = a.vm_name "
                "LEFT JOIN users u ON a.owner_user_id = u.id "
                "WHERE (a.id IS NULL OR a.claim_status = 'unlinked') "
                "AND v.vm_name IS NOT NULL AND v.vm_name != '' "
                "AND (COALESCE(u.name, u.username) IS NULL OR COALESCE(u.name, u.username) = '')"
            )
            params = {}
            if is_normal:
                sql += " AND (a.owner_user_id IS NULL OR a.owner_user_id = :uid)"
                params["uid"] = user.id
            if visible is not None:
                if visible:
                    ph = ",".join(str(int(x)) for x in visible)
                    sql += f" AND (a.department_id IS NULL OR a.department_id IN ({ph}))"
                else:
                    sql += " AND a.department_id IS NULL"
            rows = db.execute(text(sql), params).fetchall()
            return {r[0] for r in rows if r[0]}
        except Exception:
            return set()

    def _domain_items(dept_id):
        try:
            r = get_dept_domains(
                dept_id=dept_id, page=1, size=huge, search="", record_type="",
                claimed="no", status="", db=db, current_user=user,
            )
            return r.get("items", [])
        except Exception:
            return []

    def _is_items(dept_id):
        try:
            r = get_dept_systems(
                dept_id=dept_id, page=1, size=huge, search="", fill_type="",
                claimed="no", db=db, current_user=user,
            )
            return r.get("items", [])
        except Exception:
            return []

    # 虚拟机：所选范围未认领 ∪ 未关联部门
    vm_dept_set = _vm_unclaimed_dept(did)
    vm_unlinked_set = _vm_unclaimed_unlinked()
    vm_all_set = vm_dept_set | vm_unlinked_set

    # 域名 / 信息系统（all 使用 -2 全部；dept 使用本人部门子树；self/unit 使用二级单位）
    if scope == "all":
        api_dept_id = -2
    elif scope == "dept":
        api_dept_id = getattr(user, "department_id", None) or did
    else:
        api_dept_id = did
    dom_dept = _domain_items(api_dept_id) if api_dept_id is not None else []
    is_dept = _is_items(api_dept_id) if api_dept_id is not None else []
    dom_unlinked = _domain_items(0)
    is_unlinked = _is_items(0)

    dom_keys = {(it.get("domain_name") or "").lower() for it in dom_dept}
    dom_keys |= {(it.get("domain_name") or "").lower() for it in dom_unlinked}
    dom_keys.discard("")
    is_keys = {it.get("id") for it in is_dept}
    is_keys |= {it.get("id") for it in is_unlinked}
    is_keys.discard(None)

    vm_dept_count = len(vm_dept_set)
    dom_dept_count = len({(it.get("domain_name") or "").lower() for it in dom_dept} - {""})
    is_dept_count = len({it.get("id") for it in is_dept} - {None})

    return {
        "dept_id": did,
        "dept_name": top_dept.get("name", "") if top_dept else "",
        "vm_unclaimed": len(vm_all_set),
        "vm_unclaimed_dept": vm_dept_count,
        "vm_unclaimed_unassigned": len(vm_all_set) - vm_dept_count,
        "domain_unclaimed": len(dom_keys),
        "domain_unclaimed_dept": dom_dept_count,
        "domain_unclaimed_unassigned": len(dom_keys) - dom_dept_count,
        "is_unclaimed": len(is_keys),
        "is_unclaimed_dept": is_dept_count,
        "is_unclaimed_unassigned": len(is_keys) - is_dept_count,
    }


# ═══════════════════════ API 端点 ═══════════════════════

@router.get("/links")
def get_links(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """获取待办任务快捷链接配置（所有登录用户可读）。"""
    return _get_links(db)


@router.put("/links")
def save_links(body: LinkConfigBody, db: Session = Depends(get_db), _=Depends(require_admin)):
    """保存待办任务快捷链接配置（仅管理员）。"""
    for k, v in (("apply_vm_url", body.apply_vm_url), ("apply_domain_url", body.apply_domain_url)):
        val = (v or "").strip()
        row = db.query(SystemSetting).filter(SystemSetting.key == k).first()
        if row:
            row.value = val
        else:
            db.add(SystemSetting(key=k, value=val))
    db.commit()
    return _get_links(db)


@router.get("/personal")
def personal_overview(
    scope: str = Query("", max_length=16),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """个人待办工作台数据（按所选数据范围统计）。"""
    top_dept = _get_top_dept(db, current_user)
    idx = _LinkIndex(db)
    eff_scope = resolve_requested_scope(db, current_user, "task_overview", scope or None)

    my_vms = _build_my_vms(db, current_user, idx, eff_scope)
    my_systems = _build_my_systems(db, current_user, idx, eff_scope)
    my_domains = _build_my_domains(db, current_user, idx, eff_scope)

    return {
        "data_scope": eff_scope,
        "scope_options": get_scope_options(db, current_user, "task_overview"),
        "user": {
            "id": current_user.id,
            "name": current_user.name or current_user.username,
            "gh": current_user.gh or "",
            "role": current_user_role(current_user),
        },
        "dept": top_dept or {"id": None, "name": ""},
        "todo": _todo_counts(db, current_user, top_dept, eff_scope),
        "links": _get_links(db),
        "my_vms": {
            "summary": _summarize_vms(my_vms),
            "items": my_vms[:10],
        },
        "my_systems": {
            "summary": {
                "total": len(my_systems),
                "linked": sum(1 for s in my_systems if s["linked"]),
                "unlinked": sum(1 for s in my_systems if not s["linked"]),
            },
            "items": my_systems,
        },
        "my_domains": {
            "summary": {
                "total": len(my_domains),
                "linked": sum(1 for d in my_domains if d["linked"]),
                "unlinked": sum(1 for d in my_domains if not d["linked"]),
            },
            "items": my_domains,
        },
    }


def _list_my_vms_impl(db: Session, current_user: User, search: str, filter: str,
                      vm_folder: str, page: int, size: int, scope: str, permission_key: str):
    idx = _LinkIndex(db)
    eff_scope = resolve_requested_scope(db, current_user, permission_key, scope or None)
    base_items = _build_my_vms(db, current_user, idx, eff_scope)
    summary = _summarize_vms(base_items)

    # 构建虚拟机文件夹分组（按路径逐级累计数量）
    folder_counts = defaultdict(int)
    for it in base_items:
        path = (it.get("vm_folder") or "").strip()
        if not path:
            continue
        parts = [p.strip() for p in path.split("/") if p.strip()]
        acc = ""
        for seg in parts:
            acc = f"{acc}/{seg}" if acc else seg
            folder_counts[acc] += 1
    folders = [{"path": p, "count": c} for p, c in sorted(folder_counts.items())]

    all_items = base_items
    if search:
        kw = search.lower()
        all_items = [it for it in all_items if (
            kw in it["vm_name"].lower() or kw in (it["ip_address"] or "").lower()
            or kw in (it["os_name"] or "").lower() or kw in (it.get("vm_folder") or "").lower()
        )]
    if vm_folder:
        kw_folder = vm_folder.lower()
        all_items = [it for it in all_items if kw_folder in (it.get("vm_folder") or "").lower()]
    if filter == "backup":
        all_items = [it for it in all_items if it["backup"]["has_backup"]]
    elif filter == "no_backup":
        all_items = [it for it in all_items if not it["backup"]["has_backup"]]
    elif filter == "qax":
        all_items = [it for it in all_items if it["qax"]["installed"]]
    elif filter == "no_qax":
        all_items = [it for it in all_items if not it["qax"]["installed"]]
    elif filter == "alerts":
        all_items = [it for it in all_items if it["alerts"]["total"] > 0]
    elif filter == "no_alerts":
        all_items = [it for it in all_items if it["alerts"]["total"] == 0]
    elif filter == "backup_requested":
        all_items = [it for it in all_items if it.get("backup_requested")]
    elif filter == "backup_exempted":
        all_items = [it for it in all_items if it.get("backup_exempted")]
    total = len(all_items)
    start = (page - 1) * size
    return {
        "items": all_items[start:start + size],
        "total": total,
        "page": page,
        "size": size,
        "summary": summary,
        "folders": folders,
    }



@router.get("/my-vms")
def list_my_vms(
    search: str = Query("", max_length=128),
    filter: str = Query("", max_length=32, description="backup/no_backup/qax/no_qax/alerts/no_alerts/backup_requested"),
    vm_folder: str = Query("", max_length=512),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    scope: str = Query("", max_length=16),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """待办任务内我的虚拟机清单（按待办任务数据范围）。"""
    return _list_my_vms_impl(db, current_user, search, filter, vm_folder, page, size, scope, "task_overview")


@my_assets_router.get("/vms")
def my_assets_vms(
    search: str = Query("", max_length=128),
    filter: str = Query("", max_length=32, description="backup/no_backup/qax/no_qax/alerts/no_alerts/backup_requested"),
    vm_folder: str = Query("", max_length=512),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    scope: str = Query("", max_length=16),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """我的资产 · 我的虚拟机清单（按 my_vms 数据范围）。"""
    return _list_my_vms_impl(db, current_user, search, filter, vm_folder, page, size, scope, "my_vms")


def _serialize_alert(a: QianXinAlert) -> dict:
    return {
        "id": a.id,
        "device_id": a.device_id,
        "alert_uuid": a.alert_uuid or "",
        "event_uuid": a.event_uuid or "",
        "machine_uuid": a.machine_uuid or "",
        "machine_name": a.machine_name or "",
        "inner_ip": a.inner_ip or "",
        "attack_ip": a.attack_ip or "",
        "type_name": a.type_name or "",
        "threat_type": a.threat_type or "",
        "threat_source": a.threat_source or "",
        "group_name": a.group_name or "",
        "level_desc": a.level_desc or "",
        "score": a.score,
        "text": a.text or "",
        "description": a.description or "",
        "rule_name": a.rule_name or "",
        "result": a.result,
        "accuracy": a.accuracy,
        "deal_status": a.deal_status,
        "deal_time": a.deal_time,
        "standard_timestamp": a.standard_timestamp,
        "first_happen_time": a.first_happen_time,
        "last_happen_time": a.last_happen_time,
        "raw_json": a.raw_json,
    }


def _vm_visible_in_scope(db: Session, user: User, asset: AssetInventory, scope: str) -> bool:
    """校验虚拟机在当前数据范围内是否可查看（与待办任务列表口径保持一致）。"""
    if not asset:
        return False
    if _is_admin(user) or asset.owner_user_id == user.id:
        return True
    if scope == "all":
        return True
    if scope == "self":
        return False
    allowed_depts = get_scope_visible_dept_ids(db, user, scope) or set()
    owner_dept = None
    if asset.owner_user_id:
        _u = db.query(User).get(asset.owner_user_id)
        owner_dept = _u.department_id if _u else None
    return (asset.department_id in allowed_depts) or (owner_dept in allowed_depts)


def _my_vm_detail_impl(db: Session, current_user: User, vm_name: str, page: int, size: int,
                       search: str, level: str, deal_status, scope: str, permission_key: str):
    eff_scope = resolve_requested_scope(db, current_user, permission_key, scope or None)
    asset = db.query(AssetInventory).filter(AssetInventory.vm_name == vm_name).first()
    if not asset:
        raise HTTPException(status_code=404, detail="未找到该虚拟机或无权查看")
    if not _vm_visible_in_scope(db, current_user, asset, eff_scope):
        raise HTTPException(status_code=404, detail="未找到该虚拟机或无权查看")
    vm_row = db.query(VMInventory).filter(VMInventory.vm_name == vm_name).first()
    if not vm_row:
        raise HTTPException(status_code=404, detail="虚拟机不存在")

    idx = _LinkIndex(db)
    vm_items = _build_my_vms(db, current_user, idx, eff_scope)
    vm_item = next((x for x in vm_items if x["vm_name"] == vm_name), None)
    if vm_item is None:
        # 管理员查看他人虚拟机时，构造基础信息
        vm_ips = _split_tokens(vm_row.ip_address)
        query_ips = list(vm_ips)
        if not query_ips:
            for mac in _split_tokens(vm_row.mac_address):
                query_ips.extend(idx.switch_ip_to_mac.get(mac.lower(), []))
        servers = idx.find_qax_servers_by_ips(query_ips)
        effective_os = next(
            (s.operation_system.strip() for s in servers
             if s.operation_system and s.operation_system.strip()),
            vm_row.os_name or "",
        )
        bk = _get_backup_map(db, [vm_name]).get(vm_name)
        last_backup = bk["last_run_time"] if bk else None
        dept = db.query(Department).get(asset.department_id) if asset.department_id else None
        _li = _get_vm_link_info(db, [vm_name]).get(vm_name, {})
        vm_item = {
            "vm_id": vm_row.id,
            "vm_name": vm_row.vm_name,
            "system_names": _li.get("system_names", ""),
            "roles": _li.get("roles", ""),
            "ip_address": vm_row.ip_address or "",
            "primary_ip": vm_ips[0] if vm_ips else "",
            "mac_address": vm_row.mac_address or "",
            "power_state": vm_row.power_state or "",
            "os_name": effective_os,
            "cpu_count": vm_row.cpu_count,
            "memory_gb": vm_row.memory_gb,
            "provisioned_gb": vm_row.provisioned_gb,
            "used_gb": vm_row.used_gb,
            "resource_pool": vm_row.resource_pool or "",
            "vm_folder": vm_row.vm_folder or "",
            "remark": vm_row.remark or "",
            "local_remark": decrypt_remark(asset.local_remark),
            "department_id": asset.department_id,
            "department_name": dept.dwmc if dept else "",
            "backup": {
                "has_backup": bk is not None,
                "last_backup_time": last_backup.isoformat() if last_backup else None,
                "stale": bool(last_backup and (datetime.now() - last_backup).days > 15),
                "state": bk["state"] if bk else "",
                "last_run_result": bk["last_run_result"] if bk else "",
                "versions": bk["versions"] if bk else 0,
            },
            "qax": {"installed": bool(servers), **({"server": idx.server_dict(servers[0])} if servers else {})},
            "alerts": idx.alerts_for_servers(servers),
        }
    else:
        query_ips = _split_tokens(vm_row.ip_address)
        if not query_ips:
            for mac in _split_tokens(vm_row.mac_address):
                query_ips.extend(idx.switch_ip_to_mac.get(mac.lower(), []))

    servers = idx.find_qax_servers_by_ips(query_ips)

    # 告警查询
    pairs = [and_(QianXinAlert.device_id == s.device_id, QianXinAlert.machine_uuid == s.machine_uuid) for s in servers]
    alert_payload = {"items": [], "total": 0, "page": page, "size": size}
    alert_stats = {"total": 0, "unhandled": 0, "high": 0, "last_time": None, "levels": []}
    if pairs:
        q = db.query(QianXinAlert).filter(or_(*pairs))
        # 统计
        alert_stats = idx.alerts_for_servers(servers)
        level_rows = db.query(QianXinAlert.level_desc, func.count(QianXinAlert.id)).filter(
            or_(*pairs)
        ).group_by(QianXinAlert.level_desc).all()
        alert_stats["levels"] = [{"level": lv or "", "count": int(c)} for lv, c in level_rows]
        if search:
            q = q.filter(
                QianXinAlert.machine_name.contains(search) |
                QianXinAlert.inner_ip.contains(search) |
                QianXinAlert.attack_ip.contains(search) |
                QianXinAlert.type_name.contains(search) |
                QianXinAlert.threat_type.contains(search) |
                QianXinAlert.threat_source.contains(search) |
                QianXinAlert.text.contains(search) |
                QianXinAlert.event_uuid.contains(search)
            )
        if level:
            q = q.filter(QianXinAlert.level_desc == level)
        if deal_status is not None:
            q = q.filter(QianXinAlert.deal_status == deal_status)
        total = q.count()
        items = q.order_by(
            QianXinAlert.standard_timestamp.desc(),
            QianXinAlert.id.desc(),
        ).offset((page - 1) * size).limit(size).all()
        alert_payload = {
            "items": [_serialize_alert(a) for a in items],
            "total": total, "page": page, "size": size,
        }

    # 当前管理员（虚拟机认领人）与负责人（关联信息系统的管理员/负责人）信息
    owner = db.query(User).get(asset.owner_user_id) if asset.owner_user_id else None
    contacts = _get_vm_contact_info(db, [vm_name]).get(vm_name, {})
    vm_item["owner_user_id"] = asset.owner_user_id
    vm_item["owner_name"] = (owner.name or owner.username) if owner else ""
    vm_item["owner_gh"] = (owner.gh or "") if owner else ""
    vm_item["owner_phone"] = ((owner.phone or owner.mobile or "") if owner else "")
    vm_item["system_managers"] = contacts.get("managers", "")
    vm_item["system_owners"] = contacts.get("owners", "")
    vm_item["can_edit_local_remark"] = bool(
        _is_admin(current_user) or (asset.owner_user_id == current_user.id)
    )
    return {
        "vm": vm_item,
        "qax_servers": [idx.server_dict(s) for s in servers],
        "alerts": alert_payload,
        "alert_stats": alert_stats,
    }



@router.get("/vm-detail")
def my_vm_detail(
    vm_name: str = Query(..., min_length=1, max_length=255),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    level: str = Query("", max_length=32),
    deal_status: int = Query(None),
    scope: str = Query("", max_length=16),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """待办任务内虚拟机详情（按 task_overview 数据范围校验）。"""
    return _my_vm_detail_impl(db, current_user, vm_name, page, size, search, level, deal_status, scope, "task_overview")


@my_assets_router.get("/vm-detail")
def my_assets_vm_detail(
    vm_name: str = Query(..., min_length=1, max_length=255),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    level: str = Query("", max_length=32),
    deal_status: int = Query(None),
    scope: str = Query("", max_length=16),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """我的资产 · 虚拟机详情（按 my_vms 数据范围校验）。"""
    return _my_vm_detail_impl(db, current_user, vm_name, page, size, search, level, deal_status, scope, "my_vms")


class VMLocalRemarkBody(BaseModel):
    vm_name: str
    local_remark: str = ""


def _update_vm_local_remark_impl(body: VMLocalRemarkBody, db: Session, current_user: User):
    """虚拟机管理员（认领人）和系统管理员维护本地备注（Fernet 加密后存入 asset_inventory.local_remark）。"""
    vm_name = (body.vm_name or "").strip()
    if not vm_name:
        raise HTTPException(status_code=400, detail="虚拟机名称不能为空")
    vm_row = db.query(VMInventory).filter(VMInventory.vm_name == vm_name).first()
    if not vm_row:
        raise HTTPException(status_code=404, detail="虚拟机不存在")
    asset = db.query(AssetInventory).filter(AssetInventory.vm_name == vm_name).first()
    is_admin = _is_admin(current_user)
    is_owner = bool(asset and asset.owner_user_id == current_user.id)
    if not is_admin and not is_owner:
        raise HTTPException(status_code=403, detail="仅虚拟机管理员或系统管理员可维护本地备注")
    raw_plain = body.local_remark if body.local_remark is not None else ""
    # 清理多余空格/换行，并剔除与虚拟机「备注」字段重复的内容
    plain = dedup_local_remark(raw_plain, vm_row.remark or "")
    try:
        cipher = encrypt_remark(plain)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"本地备注加密失败：{e}")
    if not asset:
        asset = AssetInventory(vm_name=vm_name, claim_status="unlinked")
        db.add(asset)
    asset.local_remark = cipher
    db.commit()
    return {
        "message": "本地备注已保存（已自动清理空格/换行并去除与备注重复内容，加密存储）",
        "vm_name": vm_name,
        "local_remark": plain,
    }



@router.put("/vm-local-remark")
def update_vm_local_remark(
    body: VMLocalRemarkBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _update_vm_local_remark_impl(body, db, current_user)


@my_assets_router.put("/vm-local-remark")
def my_assets_update_vm_local_remark(
    body: VMLocalRemarkBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _update_vm_local_remark_impl(body, db, current_user)


def _my_vm_assets_impl(db: Session, current_user: User, vm_name: str, kind: str,
                       page: int, size: int, search: str, permission_key: str):
    """我的虚拟机椒图资产详情：端口 / 进程 / 软件列表（按数据范围校验）。"""
    eff_scope = resolve_requested_scope(db, current_user, permission_key, None)
    asset = db.query(AssetInventory).filter(AssetInventory.vm_name == vm_name).first()
    if not _vm_visible_in_scope(db, current_user, asset, eff_scope):
        raise HTTPException(status_code=404, detail="未找到该虚拟机或无权查看")
    vm_row = db.query(VMInventory).filter(VMInventory.vm_name == vm_name).first()
    if not vm_row:
        raise HTTPException(status_code=404, detail="虚拟机不存在")

    idx = _LinkIndex(db)
    vm_ips = _split_tokens(vm_row.ip_address)
    query_ips = list(vm_ips)
    if not query_ips:
        for mac in _split_tokens(vm_row.mac_address):
            query_ips.extend(idx.switch_ip_to_mac.get(mac.lower(), []))
    servers = idx.find_qax_servers_by_ips(query_ips)
    sids = [s.id for s in servers]
    if not sids:
        return {"items": [], "total": 0, "page": page, "size": size}

    if kind == "ports":
        model = QianXinPort
        q = db.query(model).filter(model.server_id.in_(sids))
        if search:
            q = q.filter(or_(
                model.port.contains(search),
                model.protocol.contains(search),
                model.process_name.contains(search),
                model.start_user.contains(search),
                model.process_version.contains(search),
            ))
        total = q.count()
        rows = q.order_by(model.id).offset((page - 1) * size).limit(size).all()
        items = [{
            "port": p.port or "", "protocol": p.protocol or "",
            "process_name": p.process_name or "", "start_user": p.start_user or "",
            "process_version": p.process_version or "",
        } for p in rows]
    elif kind == "processes":
        model = QianXinProcess
        q = db.query(model).filter(model.server_id.in_(sids))
        if search:
            q = q.filter(or_(
                model.process_name.contains(search),
                model.pid.contains(search),
                model.start_user.contains(search),
            ))
        total = q.count()
        rows = q.order_by(model.id).offset((page - 1) * size).limit(size).all()
        items = [{
            "process_name": p.process_name or "", "pid": p.pid or "",
            "start_user": p.start_user or "", "cpu_percent": p.cpu_percent or "",
            "mem_percent": p.mem_percent or "",
        } for p in rows]
    else:
        model = QianXinSoftware
        q = db.query(model).filter(model.server_id.in_(sids))
        if search:
            q = q.filter(or_(
                model.software_name.contains(search),
                model.version.contains(search),
                model.install_path.contains(search),
            ))
        total = q.count()
        rows = q.order_by(model.id).offset((page - 1) * size).limit(size).all()
        items = [{
            "software_name": s.software_name or "", "version": s.version or "",
            "install_path": s.install_path or "",
        } for s in rows]

    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/vm-assets")
def my_vm_assets(
    vm_name: str = Query(..., min_length=1, max_length=255),
    kind: str = Query(..., pattern="^(ports|processes|software)$"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _my_vm_assets_impl(db, current_user, vm_name, kind, page, size, search, "task_overview")


@my_assets_router.get("/vm-assets")
def my_assets_vm_assets(
    vm_name: str = Query(..., min_length=1, max_length=255),
    kind: str = Query(..., pattern="^(ports|processes|software)$"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _my_vm_assets_impl(db, current_user, vm_name, kind, page, size, search, "my_vms")


@my_assets_router.get("/systems")
def my_assets_systems(
    scope: str = Query("", max_length=16),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """我的资产 · 我的信息系统（按 my_info_systems 数据范围统计）。"""
    idx = _LinkIndex(db)
    eff_scope = resolve_requested_scope(db, current_user, "my_info_systems", scope or None)
    systems = _build_my_systems(db, current_user, idx, eff_scope)
    return {
        "data_scope": eff_scope,
        "scope_options": get_scope_options(db, current_user, "my_info_systems"),
        "my_systems": {
            "summary": {
                "total": len(systems),
                "linked": sum(1 for s in systems if s["linked"]),
                "unlinked": sum(1 for s in systems if not s["linked"]),
            },
            "items": systems,
        },
    }


@my_assets_router.get("/domains")
def my_assets_domains(
    scope: str = Query("", max_length=16),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """我的资产 · 我的域名（按 my_domains 数据范围统计）。"""
    idx = _LinkIndex(db)
    eff_scope = resolve_requested_scope(db, current_user, "my_domains", scope or None)
    domains = _build_my_domains(db, current_user, idx, eff_scope)
    return {
        "data_scope": eff_scope,
        "scope_options": get_scope_options(db, current_user, "my_domains"),
        "my_domains": {
            "summary": {
                "total": len(domains),
                "linked": sum(1 for d in domains if d["linked"]),
                "unlinked": sum(1 for d in domains if not d["linked"]),
            },
            "items": domains,
        },
    }
