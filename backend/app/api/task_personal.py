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
from app.models.qax import QianXinServer, QianXinAlert, QianXinDevice

router = APIRouter(prefix="/task-overview", tags=["待办任务-个人"])

LINK_KEYS = {
    "apply_vm_url": "https://my.nefu.edu.cn/default/index.html#/itemDetail?wid=1366715242959224832",
    "apply_domain_url": "https://my.nefu.edu.cn/default/index.html#/itemDetail?wid=1366715245832323072",
}


# ═══════════════════════ 通用工具 ═══════════════════════

def _is_admin(user) -> bool:
    r = getattr(user, "role", "")
    v = r.value if hasattr(r, "value") else r
    return v == "admin"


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
        for vm in db.query(VMInventory).all():
            info = {
                "vm_name": vm.vm_name,
                "ip_address": vm.ip_address or "",
                "mac_address": vm.mac_address or "",
                "power_state": vm.power_state or "",
                "os_name": vm.os_name or "",
                "ips": _split_tokens(vm.ip_address),
                "macs": [m.lower() for m in _split_tokens(vm.mac_address)],
            }
            self.vms.append(info)
            self.vm_by_name.setdefault(vm.vm_name, info)
            for ip in info["ips"]:
                self.vm_by_ip[ip].append(info)
            for mac in info["macs"]:
                self.vm_by_mac[mac].append(info)

        # ── 交换机 IP→MAC ──
        self.switch_ip_to_mac = defaultdict(list)
        for ip, mac in db.query(ScanResult.ip_address, ScanResult.mac_address).filter(
            ScanResult.ip_address != "", ScanResult.mac_address != "",
        ).all():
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
        for am in db.query(F5ApplicationMap).all():
            item = {
                "domain": (am.domain_name or "").lower(),
                "vs_name": am.vs_name or "",
                "vs_ip": am.vs_ip or "",
                "vs_port": am.vs_port,
                "pool_name": am.pool_name or "",
                "rule_name": am.rule_name or "",
                "member_ip": (am.member_ip or "").strip(),
                "source": am.source or "",
            }
            if am.domain_name:
                self.f5app_by_domain[am.domain_name.lower()].append(item)
            if am.vs_ip:
                self.f5app_by_vsip[am.vs_ip].append(item)

        self.vs_by_ip = defaultdict(list)
        for vs in db.query(F5VirtualServer).all():
            if vs.vs_ip:
                self.vs_by_ip[vs.vs_ip].append({
                    "f5_device_id": vs.f5_device_id,
                    "name": vs.name,
                    "vs_ip": vs.vs_ip,
                    "vs_port": vs.vs_port,
                    "pool_name": vs.pool_name or "",
                })

        self.pool_members = defaultdict(list)
        for pm in db.query(F5PoolMember).filter(F5PoolMember.member_ip != "").all():
            key = (pm.f5_device_id, pm.pool_name or "")
            if pm.member_ip not in self.pool_members[key]:
                self.pool_members[key].append(pm.member_ip)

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

        # ── 鼎甲备份 ──
        self.backup_by_vm = {}
        for rec in db.query(DingJiaBackupRecord).filter(
            DingJiaBackupRecord.vm_name.isnot(None), DingJiaBackupRecord.vm_name != "",
        ).all():
            cur = self.backup_by_vm.get(rec.vm_name)
            rt = rec.last_run_time
            if cur is None or (rt and (not cur["last_run_time"] or rt > cur["last_run_time"])):
                self.backup_by_vm[rec.vm_name] = {
                    "last_run_time": rt,
                    "state": rec.state or "",
                    "last_run_result": rec.last_run_result or "",
                    "versions": rec.backup_versions or 0,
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
            "port_count": srv.port_count or 0,
            "process_count": srv.process_count or 0,
            "software_count": srv.software_count or 0,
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
        """解析域名关联的 IP、F5 链路与虚拟机。"""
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

        # ApplicationMap 中按域名直接命中的规则映射
        for app in self.f5app_by_domain.get(d, []):
            _add_f5(app["vs_name"], app["vs_ip"], app["vs_port"], app["pool_name"], app["rule_name"])
            if app["member_ip"]:
                f5_members.add(app["member_ip"])

        # 域名解析 IP → F5 VS → Pool 成员 / ApplicationMap
        for ip in ips:
            for vs in self.vs_by_ip.get(ip, []):
                _add_f5(vs["name"], vs["vs_ip"], vs["vs_port"], vs["pool_name"])
                for mip in self.pool_members.get((vs["f5_device_id"], vs["pool_name"]), []):
                    f5_members.add(mip)
            for app in self.f5app_by_vsip.get(ip, []):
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

        # 域名解析 IP 直接指向 VM
        _add_vms(self.find_vms_by_ips(ips), "direct")
        # F5 成员 IP → VM
        _add_vms(self.find_vms_by_ips(f5_members), "f5")

        return {
            "ips": sorted(ips),
            "f5_members": sorted(f5_members),
            "f5_chain": f5_chain,
            "vms": vms,
        }


# ═══════════════════════ 个人数据集 ═══════════════════════

def _build_my_vms(db: Session, user: User, idx: _LinkIndex) -> list[dict]:
    rows = db.query(AssetInventory, VMInventory).join(
        VMInventory, VMInventory.vm_name == AssetInventory.vm_name,
    ).filter(AssetInventory.owner_user_id == user.id).all()

    dept_names = {d.id: d.dwmc for d in db.query(Department).all()}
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

        bk = idx.backup_by_vm.get(vm.vm_name)
        last_backup = bk["last_run_time"] if bk else None
        backup_stale = False
        if last_backup:
            backup_stale = (datetime.now() - last_backup).days > 15

        items.append({
            "vm_name": vm.vm_name,
            "ip_address": vm.ip_address or "",
            "primary_ip": vm_ips[0] if vm_ips else "",
            "mac_address": vm.mac_address or "",
            "power_state": vm.power_state or "",
            "os_name": vm.os_name or "",
            "cpu_count": vm.cpu_count,
            "memory_gb": vm.memory_gb,
            "provisioned_gb": vm.provisioned_gb,
            "used_gb": vm.used_gb,
            "resource_pool": vm.resource_pool or "",
            "vm_folder": vm.vm_folder or "",
            "remark": vm.remark or "",
            "department_id": asset.department_id,
            "department_name": dept_names.get(asset.department_id, ""),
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
    }


def _build_my_systems(db: Session, user: User, idx: _LinkIndex) -> list[dict]:
    gh = str(user.gh or user.id)
    systems = db.query(InfoSystem).filter(
        InfoSystem.manager_gh == gh,
        InfoSystem.system_name.isnot(None),
        InfoSystem.system_name != "",
    ).order_by(InfoSystem.system_name).all()
    if not systems:
        return []

    dept_names = {d.id: d.dwmc for d in db.query(Department).all()}
    sys_ids = [s.id for s in systems]
    links = db.query(SystemAssetLink).filter(SystemAssetLink.info_system_id.in_(sys_ids)).all()
    links_by_sys = defaultdict(list)
    for l in links:
        links_by_sys[l.info_system_id].append(l)

    domain_cache = {}
    result = []
    from urllib.parse import urlparse
    for s in systems:
        domains = _normalize_domains([s.domain, s.entry_url])
        ip_tokens = _split_tokens(s.ip_address)
        if s.entry_url:
            try:
                host = urlparse(s.entry_url if "://" in s.entry_url else "http://" + s.entry_url).hostname or ""
                if host and all(ch.isdigit() or ch == "." for ch in host):
                    ip_tokens.append(host)
            except Exception:
                pass
        linked_vm_names = []
        for l in links_by_sys.get(s.id, []):
            if l.asset_type == "vm" and l.asset_key:
                linked_vm_names.append(l.asset_key)
            elif l.asset_type == "domain" and l.asset_key:
                nd = _normalize_domains([l.asset_key])
                for d in nd:
                    if d not in domains:
                        domains.append(d)

        vms = []
        seen = set()

        def _add_vm(vm_name, ip="", via="manual"):
            if vm_name in seen:
                return
            vm = idx.vm_by_name.get(vm_name)
            seen.add(vm_name)
            vms.append({
                "vm_name": vm_name,
                "ip_address": vm["ip_address"] if vm else ip,
                "match_ip": ip,
                "power_state": vm["power_state"] if vm else "",
                "os_name": vm["os_name"] if vm else "",
                "via": via,
            })

        for vn in linked_vm_names:
            _add_vm(vn, "", "manual")
        for vm, ip in idx.find_vms_by_ips(ip_tokens):
            _add_vm(vm["vm_name"], ip, "direct")
        for d in domains:
            if d not in domain_cache:
                domain_cache[d] = idx.resolve_domain(d)
            for vm in domain_cache[d]["vms"]:
                _add_vm(vm["vm_name"], vm.get("match_ip", ""), "domain")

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
            "fill_type": s.fill_type or "",
            "vm_count": len(vms),
            "vms": vms,
            "linked": len(vms) > 0,
        })
    return result


def _build_my_domains(db: Session, user: User, idx: _LinkIndex) -> list[dict]:
    domains = db.query(DomainInventory).filter(
        DomainInventory.owner_user_id == user.id,
        DomainInventory.domain_name != "",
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


def _todo_counts(db: Session, user: User, top_dept: dict | None) -> dict:
    """待认领数量 = 本单位未认领 ∪ 未关联部门（未关联资产）的未认领数据。

    与信息资产管理页面筛选口径一致，按标识去重。
    """
    from app.api.assets import get_dept_vms, get_dept_domains, get_dept_systems
    huge = 100000
    did = top_dept["id"] if top_dept else None

    def _vm_items(dept_id):
        if dept_id is None:
            return []
        try:
            r = get_dept_vms(
                dept_id=dept_id, page=1, size=huge, search="", claim_status="",
                claimed="no", has_qax="", has_backup="", power_state="",
                os_name="", network_name="", vm_folder="", source_status="",
                db=db, current_user=user,
            )
            return r.get("items", [])
        except Exception:
            return []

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

    # 本单位未认领
    vm_dept = _vm_items(did)
    dom_dept = _domain_items(did) if did is not None else []
    is_dept = _is_items(did) if did is not None else []
    # 未关联部门（全量未关联资产视图）
    vm_unlinked = _vm_items(0)
    dom_unlinked = _domain_items(0)
    is_unlinked = _is_items(0)

    vm_keys = {it.get("vm_name") or it.get("id") for it in vm_dept}
    vm_keys |= {it.get("vm_name") or it.get("id") for it in vm_unlinked}
    dom_keys = {(it.get("domain_name") or "").lower() for it in dom_dept}
    dom_keys |= {(it.get("domain_name") or "").lower() for it in dom_unlinked}
    dom_keys.discard("")
    is_keys = {it.get("id") for it in is_dept}
    is_keys |= {it.get("id") for it in is_unlinked}
    is_keys.discard(None)

    vm_dept_count = len({it.get("vm_name") or it.get("id") for it in vm_dept})
    dom_dept_count = len({(it.get("domain_name") or "").lower() for it in dom_dept} - {""})
    is_dept_count = len({it.get("id") for it in is_dept} - {None})

    return {
        "dept_id": did,
        "dept_name": top_dept.get("name", "") if top_dept else "",
        "vm_unclaimed": len(vm_keys),
        "vm_unclaimed_dept": vm_dept_count,
        "vm_unclaimed_unassigned": len(vm_keys) - vm_dept_count,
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
def personal_overview(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """个人待办工作台数据。"""
    top_dept = _get_top_dept(db, current_user)
    idx = _LinkIndex(db)

    my_vms = _build_my_vms(db, current_user, idx)
    my_systems = _build_my_systems(db, current_user, idx)
    my_domains = _build_my_domains(db, current_user, idx)

    return {
        "user": {
            "id": current_user.id,
            "name": current_user.name or current_user.username,
            "gh": current_user.gh or "",
            "role": current_user.role.value if hasattr(current_user.role, "value") else str(current_user.role),
        },
        "dept": top_dept or {"id": None, "name": ""},
        "todo": _todo_counts(db, current_user, top_dept),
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


@router.get("/my-vms")
def list_my_vms(
    search: str = Query("", max_length=128),
    filter: str = Query("", max_length=32, description="backup/no_backup/qax/no_qax/alerts/no_alerts"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """我的虚拟机安全状态清单（筛选/搜索/分页）。"""
    idx = _LinkIndex(db)
    all_items = _build_my_vms(db, current_user, idx)
    if search:
        kw = search.lower()
        all_items = [it for it in all_items if (
            kw in it["vm_name"].lower() or kw in (it["ip_address"] or "").lower()
            or kw in (it["os_name"] or "").lower() or kw in (it["os_name"] or "").lower()
        )]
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
    total = len(all_items)
    start = (page - 1) * size
    return {
        "items": all_items[start:start + size],
        "total": total,
        "page": page,
        "size": size,
        "summary": _summarize_vms(all_items),
    }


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


@router.get("/vm-detail")
def my_vm_detail(
    vm_name: str = Query(..., min_length=1, max_length=255),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    level: str = Query("", max_length=32),
    deal_status: int = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """我的虚拟机安全详情：VM 信息 + 备份 + 椒图服务器 + 告警列表。"""
    asset = db.query(AssetInventory).filter(AssetInventory.vm_name == vm_name).first()
    if not asset or (asset.owner_user_id != current_user.id and not _is_admin(current_user)):
        raise HTTPException(status_code=404, detail="未找到该虚拟机或无权查看")
    vm_row = db.query(VMInventory).filter(VMInventory.vm_name == vm_name).first()
    if not vm_row:
        raise HTTPException(status_code=404, detail="虚拟机不存在")

    idx = _LinkIndex(db)
    vm_items = _build_my_vms(db, current_user, idx)
    vm_item = next((x for x in vm_items if x["vm_name"] == vm_name), None)
    if vm_item is None:
        # 管理员查看他人虚拟机时，构造基础信息
        vm_ips = _split_tokens(vm_row.ip_address)
        query_ips = list(vm_ips)
        if not query_ips:
            for mac in _split_tokens(vm_row.mac_address):
                query_ips.extend(idx.switch_ip_to_mac.get(mac.lower(), []))
        servers = idx.find_qax_servers_by_ips(query_ips)
        bk = idx.backup_by_vm.get(vm_name)
        last_backup = bk["last_run_time"] if bk else None
        dept = db.query(Department).get(asset.department_id) if asset.department_id else None
        vm_item = {
            "vm_name": vm_row.vm_name,
            "ip_address": vm_row.ip_address or "",
            "primary_ip": vm_ips[0] if vm_ips else "",
            "mac_address": vm_row.mac_address or "",
            "power_state": vm_row.power_state or "",
            "os_name": vm_row.os_name or "",
            "cpu_count": vm_row.cpu_count,
            "memory_gb": vm_row.memory_gb,
            "provisioned_gb": vm_row.provisioned_gb,
            "used_gb": vm_row.used_gb,
            "resource_pool": vm_row.resource_pool or "",
            "vm_folder": vm_row.vm_folder or "",
            "remark": vm_row.remark or "",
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

    return {
        "vm": vm_item,
        "qax_servers": [idx.server_dict(s) for s in servers],
        "alerts": alert_payload,
        "alert_stats": alert_stats,
    }
