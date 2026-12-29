"""系统监控 — API 端点"""
from __future__ import annotations
import json
from datetime import datetime
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func as sa_func

from app.database import get_db
from app.api.deps import get_current_user
from app.models.info_system import InfoSystem
from app.models.system_asset_link import SystemAssetLink
from app.models.domain_inventory import DomainInventory
from app.models.vm_inventory import VMInventory
from app.models.f5 import F5VirtualServer, F5PoolMember, F5ApplicationMap
from app.models.qax import QianXinServer
from app.models.dingjia import DingJiaBackupRecord
from app.models.zdns import ZDNSDomainMap
from app.schemas.system_monitor import (
    AssetLinkCreate, AssetLinkBatch, AssetLinkOut, AssetWithStatus,
    SystemSummary, TopologyData, TopoNode, TopoLink, MonitorOverview,
    AssetSearchResult,
)

router = APIRouter(prefix="/monitor", tags=["系统监控"])


# ══════════════════════════════════════════════════════════════════
# 拓扑位置记忆
# ══════════════════════════════════════════════════════════════════

from app.models.topo_position import TopoPosition


@router.get("/systems/{system_id}/topo-positions")
def get_topo_positions(
    system_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取该系统拓扑图的节点位置"""
    rows = db.query(TopoPosition).filter(TopoPosition.system_id == system_id).all()
    return {"positions": {r.node_name: {"x": r.x, "y": r.y} for r in rows}}


@router.put("/systems/{system_id}/topo-positions")
def save_topo_positions(
    system_id: int,
    body: dict,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """保存该系统拓扑图的节点位置"""
    positions = body.get("positions", {})
    if not positions:
        return {"message": "无位置数据"}
    # 先删后插
    db.query(TopoPosition).filter(TopoPosition.system_id == system_id).delete()
    for name, pos in positions.items():
        x = pos.get("x")
        y = pos.get("y")
        if x is None or y is None or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            continue
        db.add(TopoPosition(
            system_id=system_id,
            node_name=name,
            x=x, y=y,
            created_by=current_user.id,
        ))
    db.commit()
    return {"message": f"已保存 {len(positions)} 个节点位置"}

_ASSET_LABELS = ["前端", "中间件", "数据库", "负载均衡", "存储", "安全", "备份", "监控", "其他"]

_ROLE_KEYWORDS = {
    "数据库": ["数据库", "db", "DB", "mysql", "MySQL", "oracle", "Oracle", "sql", "SQL", "mssql", "postgres", "redis", "Redis", "mongodb", "MongoDB"],
    "前端": ["前端", "web", "Web", "WEB", "nginx", "Nginx", "apache", "Apache", "tomcat", "Tomcat", "IIS", "iis", "node", "Node"],
    "中间件": ["中间件", "mq", "MQ", "kafka", "Kafka", "rabbit", "Rabbit", "elastic", "ES", "es", "etcd", "zookeeper"],
    "负载均衡": ["负载", "均衡", "haproxy", "HaProxy", "lvs", "LVS", "f5", "F5"],
    "存储": ["存储", "nas", "NAS", "san", "SAN", "oss", "OSS", "s3", "ceph", "nfs", "NFS", "gluster", "minio"],
    "安全": ["安全", "防火墙", "waf", "WAF", "ids", "ips", "审计", "堡垒", "vpn", "VPN"],
    "备份": ["备份", "backup", "容灾", "灾备"],
    "监控": ["监控", "zabbix", "Zabbix", "prometheus", "Prometheus", "grafana", "Grafana", "nagios", "Nagios", "cacti", "Cacti"],
}


def _guess_role(remark: str) -> str:
    """根据 VM 备注文本猜测组件角色"""
    if not remark:
        return ""
    for role, keywords in _ROLE_KEYWORDS.items():
        for kw in keywords:
            if kw in remark:
                return role
    return ""


def _get_user_dept_ids(user, db: Session) -> set[int] | None:
    """获取用户可见的部门ID集合。admin返回None表示全可见"""
    from app.api.assets import _get_visible_dept_ids
    return _get_visible_dept_ids(db, user)


def _filter_systems_by_user(query, user, db: Session):
    """按 RBAC 数据权限（info_systems）过滤信息系统查询。"""
    from app.services.rbac_service import get_data_scope
    from app.api.info_systems import _apply_system_scope
    scope = get_data_scope(db, user, "info_systems") or "self"
    if scope == "all":
        return query
    return _apply_system_scope(query, db, user, scope)


# ══════════════════════════════════════════════════════════════════
# 端点 1: 信息系统列表（含资产统计）
# ══════════════════════════════════════════════════════════════════

@router.get("/systems", response_model=dict)
def list_systems(
    search: str = Query("", max_length=255),
    manager: str = Query("", max_length=64, description="按管理员筛选"),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    base = db.query(InfoSystem).filter(
        InfoSystem.system_name != "",
        ~InfoSystem.fill_type.in_(["注销", "申请注销"])
    )
    base = _filter_systems_by_user(base, current_user, db)
    if search:
        base = base.filter(InfoSystem.system_name.contains(search))
    if manager:
        base = base.filter(InfoSystem.manager_name.contains(manager))

    # 按添加时间倒序排列（最新添加的在最前）
    systems = base.order_by(InfoSystem.created_at.desc(), InfoSystem.id.desc()).all()
    items = []
    for s in systems:
        asset_count = db.query(sa_func.count(SystemAssetLink.id)).filter(
            SystemAssetLink.info_system_id == s.id
        ).scalar() or 0
        items.append({
            "id": s.id,
            "system_name": s.system_name,
            "dept_name": s.dept_name or "",
            "manager_name": s.manager_name or "",
            "asset_count": asset_count,
            "abnormal_count": 0,
            "status": "normal",
        })
    return {"items": items, "total": len(items)}


# ══════════════════════════════════════════════════════════════════
# 端点 2: 系统关联的资产列表（含实时状态）
# ══════════════════════════════════════════════════════════════════

@router.get("/systems/{system_id}/assets", response_model=dict)
def list_system_assets(
    system_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    # 验证权限
    sys = db.query(InfoSystem).filter(InfoSystem.id == system_id).first()
    if not sys:
        raise HTTPException(404, "信息系统不存在")
    from app.services.rbac_service import get_data_scope
    from app.api.info_systems import _system_in_scope
    scope = get_data_scope(db, current_user, "info_systems") or "self"
    if scope != "all" and not _system_in_scope(db, current_user, sys, scope):
        raise HTTPException(403, "无权访问该系统")

    links = db.query(SystemAssetLink).filter(
        SystemAssetLink.info_system_id == system_id
    ).order_by(SystemAssetLink.asset_type, SystemAssetLink.asset_label).all()

    items = []
    for link in links:
        item = {
            "id": link.id,
            "info_system_id": link.info_system_id,
            "asset_type": link.asset_type,
            "asset_key": link.asset_key,
            "asset_label": link.asset_label or "",
            "notes": link.notes or "",
            "created_by": link.created_by,
            "created_at": link.created_at.isoformat() if link.created_at else None,
            "status": "unknown",
            "status_label": "",
            "status_detail": "",
        }
        # 查询实时状态
        _fill_status(item, db)
        items.append(item)

    return {"items": items, "asset_labels": _ASSET_LABELS}


def _fill_status(item: dict, db: Session):
    """根据资产类型和标识查询实时运行状态"""
    at = item["asset_type"]
    key = item["asset_key"]
    # 默认状态：避免关联的资产在源端已删除/不存在时缺少 status 字段
    item.setdefault("status", "unknown")
    item.setdefault("status_label", "未找到")
    item.setdefault("status_detail", "")

    if at == "domain":
        z = db.query(ZDNSDomainMap).filter(ZDNSDomainMap.domain_name == key).first()
        item["status"] = "up" if z else "unknown"
        item["status_label"] = "解析正常" if z else "未找到记录"
        item["asset_ip"] = z.ip_address if z else ""
        item["status_detail"] = ""

    elif at == "vm":
        vm = db.query(VMInventory).filter(VMInventory.vm_name == key).first()
        if vm:
            on = vm.power_state == "poweredOn"
            item["status"] = "up" if on else "down"
            item["status_label"] = "运行中" if on else "已关机"
            item["asset_ip"] = (vm.ip_address or "").split(",")[0]
            # 备份状态（所有VM都显示，按天数分级）
            rec = db.query(DingJiaBackupRecord).filter(
                DingJiaBackupRecord.vm_name == key
            ).order_by(DingJiaBackupRecord.last_run_time.desc()).first()
            if rec and rec.last_run_time:
                days = (datetime.now().date() - rec.last_run_time.date()).days
                ts = rec.last_run_time.strftime('%Y/%-m/%-d %H:%M')
                if days <= 7:
                    item["backup_status"] = "up"
                    item["backup_label"] = f"备份正常 {ts}"
                elif days <= 15:
                    item["backup_status"] = "warning"
                    item["backup_label"] = f"备份正常 {ts}"
                else:
                    item["backup_status"] = "remind"
                    item["backup_label"] = f"备份提醒 {ts}"
            elif rec:
                item["backup_status"] = "unknown"
                item["backup_label"] = "备份无时间"
            else:
                item["backup_status"] = "down"
                item["backup_label"] = "备份异常"
            # 椒图状态（所有VM都显示）
            qax_found = False
            if vm.ip_address:
                for ip in vm.ip_address.split(","):
                    ip = ip.strip()
                    if ip:
                        srv = db.query(QianXinServer).filter(
                            (QianXinServer.ipv4 == ip) | (QianXinServer.intranet_ip == ip)
                        ).first()
                        if srv:
                            online = srv.online_status == 1
                            item["qax_status"] = "up" if online else "down"
                            item["qax_label"] = "椒图在线" if online else "椒图离线"
                            item["qax_name"] = srv.machine_name or srv.ipv4 or ""
                            qax_found = True
                            break
            if not qax_found:
                item["qax_status"] = "unknown"
                item["qax_label"] = "无椒图"
            item["status_detail"] = f"{item.get('backup_label','')} | {item.get('qax_label','')}"
        else:
            item["status"] = "unknown"
            item["asset_ip"] = ""
            item["status_label"] = "未找到"
            item["backup_status"] = "unknown"
            item["backup_label"] = ""
            item["qax_status"] = "unknown"
            item["qax_label"] = ""

    elif at == "f5_vs":
        vs = db.query(F5VirtualServer).filter(F5VirtualServer.name == key).first()
        item["status"] = "up" if vs else "unknown"
        item["status_label"] = f"VS {vs.vs_ip}:{vs.vs_port}" if vs else "未找到"
        item["asset_ip"] = vs.vs_ip if vs else ""

    elif at == "f5_member":
        # key 格式: "pool_name:member_ip:member_port"
        parts = key.split(":", 2)
        member = None
        if len(parts) >= 2:
            member = db.query(F5PoolMember).filter(
                F5PoolMember.pool_name.contains(parts[0]),
                F5PoolMember.member_ip == parts[1],
            ).first()
        if member:
            up = "up" in (member.member_state or "").lower()
            item["status"] = "up" if up else "down"
            item["status_label"] = member.member_state
            item["asset_ip"] = member.member_ip or ""
        else:
            item["status"] = "unknown"
            item["status_label"] = "未找到"
            item["asset_ip"] = parts[1] if len(parts) >= 2 else ""

    elif at == "backup":
        item["asset_ip"] = ""
        rec = db.query(DingJiaBackupRecord).filter(
            DingJiaBackupRecord.vm_name == key
        ).order_by(DingJiaBackupRecord.last_run_time.desc()).first()
        if rec and rec.last_run_time:
            days = (datetime.now().date() - rec.last_run_time.date()).days
            ts = rec.last_run_time.strftime('%Y/%-m/%-d %H:%M')
            if days <= 7:
                item["status"] = "up"
                item["status_label"] = "正常"
            elif days <= 15:
                item["status"] = "warning"
                item["status_label"] = "正常"
            else:
                item["status"] = "remind"
                item["status_label"] = "提醒"
            item["status_detail"] = ts
        elif rec:
            item["status"] = "unknown"
            item["status_label"] = "无时间"
        else:
            item["status"] = "down"
            item["status_label"] = "异常"

    elif at == "qax":
        # key 格式: "machine_name@@ip" 或 "machine_name"
        qax_key = key.split("@@")[0]
        qax_ip = key.split("@@")[1] if "@@" in key else ""
        srv = db.query(QianXinServer).filter(
            (QianXinServer.machine_name == qax_key) | (QianXinServer.ipv4 == qax_key)
        ).first()
        if srv:
            online = srv.online_status == 1
            item["status"] = "up" if online else "down"
            item["status_label"] = "在线" if online else "离线"
            item["asset_ip"] = qax_ip or srv.ipv4 or ""
        else:
            item["status"] = "unknown"
            item["status_label"] = "未找到"
            item["asset_ip"] = ""


# ══════════════════════════════════════════════════════════════════
# 端点 3: 批量关联资产
# ══════════════════════════════════════════════════════════════════

def _norm_link_key(asset_type: str, key: str) -> str:
    """关联去重用的规范化标识：去除首尾空白；椒图忽略 @@IP 后缀。"""
    k = (key or "").strip()
    if asset_type == "qax" and "@@" in k:
        k = k.split("@@")[0].strip()
    return k


@router.post("/systems/{system_id}/assets")
def link_assets(
    system_id: int,
    body: AssetLinkBatch,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    added = 0
    skipped = 0
    vm_names = set()

    # 已有关联（按规范化资产标识去重，椒图忽略 @@IP 后缀）
    existing = db.query(SystemAssetLink).filter(
        SystemAssetLink.info_system_id == system_id
    ).all()
    seen = {(l.asset_type, _norm_link_key(l.asset_type, l.asset_key)) for l in existing}

    for a in body.assets:
        ak = (a.asset_key or "").strip()
        nk = _norm_link_key(a.asset_type, ak)
        if not nk:
            continue
        dedup_key = (a.asset_type, nk)
        if dedup_key in seen:
            skipped += 1
            continue
        seen.add(dedup_key)
        link = SystemAssetLink(
            info_system_id=system_id,
            asset_type=a.asset_type,
            asset_key=ak,
            asset_label=a.asset_label,
            notes=a.notes,
            created_by=current_user.id,
        )
        db.add(link)
        added += 1
        if a.asset_type == "vm":
            vm_names.add(ak)

    # VM 自动关联备份和椒图（已存在则跳过）
    for vm_name in vm_names:
        vm = db.query(VMInventory).filter(VMInventory.vm_name == vm_name).first()
        if not vm:
            continue
        # 备份
        if db.query(DingJiaBackupRecord).filter(DingJiaBackupRecord.vm_name == vm_name).first():
            bk = ("backup", _norm_link_key("backup", vm_name))
            if bk not in seen:
                seen.add(bk)
                db.add(SystemAssetLink(
                    info_system_id=system_id, asset_type="backup", asset_key=vm_name,
                    asset_label="备份", created_by=current_user.id,
                ))
                added += 1
        # 椒图
        if vm.ip_address:
            for ip in vm.ip_address.split(","):
                ip = ip.strip()
                if not ip:
                    continue
                for q in db.query(QianXinServer).filter(
                    (QianXinServer.ipv4 == ip) | (QianXinServer.intranet_ip == ip)
                ).all():
                    qk = (q.machine_name or q.ipv4 or "") + "@@" + ip
                    qn = ("qax", _norm_link_key("qax", qk))
                    if qn not in seen:
                        seen.add(qn)
                        db.add(SystemAssetLink(
                            info_system_id=system_id, asset_type="qax", asset_key=qk,
                            asset_label="安全", created_by=current_user.id,
                        ))
                        added += 1
                    break  # 一台VM只加一条椒图

    db.commit()
    msg = f"成功关联 {added} 个资产"
    if skipped:
        msg += f"，跳过 {skipped} 个已关联资产"
    return {"added": added, "skipped": skipped, "message": msg}


# ══════════════════════════════════════════════════════════════════
# 端点 4: 取消关联
# ══════════════════════════════════════════════════════════════════

@router.put("/assets/{link_id}")
def update_asset_link(
    link_id: int,
    body: dict,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    link = db.query(SystemAssetLink).filter(SystemAssetLink.id == link_id).first()
    if not link:
        raise HTTPException(404, "关联记录不存在")
    if "asset_label" in body:
        link.asset_label = body["asset_label"]
    if "notes" in body:
        link.notes = body["notes"]
    db.commit()
    return {"message": "已更新"}


@router.delete("/systems/{system_id}/assets")
def clear_all_assets(
    system_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    count = db.query(SystemAssetLink).filter(
        SystemAssetLink.info_system_id == system_id
    ).delete()
    db.commit()
    return {"message": f"已清除 {count} 个关联资产", "count": count}


@router.delete("/assets/{link_id}")
def unlink_asset(
    link_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    link = db.query(SystemAssetLink).filter(SystemAssetLink.id == link_id).first()
    if not link:
        raise HTTPException(404, "关联记录不存在")
    db.delete(link)
    db.commit()
    return {"message": "已取消关联"}


# ══════════════════════════════════════════════════════════════════
# 端点 5: 拓扑数据
# ══════════════════════════════════════════════════════════════════

@router.get("/systems/{system_id}/topology", response_model=TopologyData)
def get_topology(
    system_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """拓扑数据：按实际数据链路分层展示。
    链路：系统 → 域名 → IP → {F5 VS → 成员, VM} → {备份, 椒图}"""
    sys = db.query(InfoSystem).filter(InfoSystem.id == system_id).first()
    if not sys:
        raise HTTPException(404, "信息系统不存在")

    sys_name = sys.system_name

    nodes: list[TopoNode] = []
    edges: list[TopoLink] = []
    node_seen: set[str] = set()
    edge_seen: set[tuple] = set()

    def _add_node(name: str, cat: str, label: str, status="unknown", status_label=""):
        if name in node_seen:
            return
        node_seen.add(name)
        nodes.append(TopoNode(name=name, category=cat, label=label[:40], status=status, status_label=status_label))

    def _add_edge(src: str, tgt: str, lbl: str):
        key = (src, tgt, lbl)
        if key in edge_seen:
            return
        edge_seen.add(key)
        edges.append(TopoLink(source=src, target=tgt, label=lbl))

    # ── 中心节点 ──
    _add_node(sys_name, "system", sys_name, "normal", "")

    # ── 收集已关联资产（也包含通过 auto-link 逻辑发现的） ──
    links = db.query(SystemAssetLink).filter(
        SystemAssetLink.info_system_id == system_id
    ).all()

    linked_domains = set()
    linked_vs = {}
    linked_members = {}
    linked_vms = set()
    linked_backups = {}
    linked_qax = {}

    for l in links:
        if l.asset_type == "domain":
            linked_domains.add(l.asset_key)
        elif l.asset_type == "f5_vs":
            linked_vs[l.asset_key] = l.asset_label
        elif l.asset_type == "f5_member":
            # key format: pool:ip:port
            parts = l.asset_key.split(":", 2)
            if len(parts) >= 2:
                linked_members[parts[1]] = l.asset_key  # ip -> key
        elif l.asset_type == "vm":
            linked_vms.add(l.asset_key)
        elif l.asset_type == "backup":
            linked_backups[l.asset_key] = l.asset_label
        elif l.asset_type == "qax":
            linked_qax[l.asset_key] = l.asset_label

    # 系统域名（未显式关联但系统自带）
    if sys.domain:
        for d in sys.domain.replace(",", " ").replace(";", " ").split():
            d = d.strip()
            if d:
                linked_domains.add(d)

    # ── 第1层：域名 ──
    for domain in linked_domains:
        dn = f"domain:{domain}"
        item = {"asset_type": "domain", "asset_key": domain}
        _fill_status(item, db)
        _add_node(dn, "domain", domain, item["status"], item["status_label"])
        _add_edge(sys_name, dn, "域名")

        # ── 第2层：域名 → IP (ZDNS) ──
        zdns_ips = db.query(ZDNSDomainMap.ip_address).filter(
            ZDNSDomainMap.domain_name == domain,
            ZDNSDomainMap.ip_address != "",
        ).distinct().all()

        for (ip,) in zdns_ips:
            # ── 第3层A：IP → F5 VS → 成员 ──
            vs_list = db.query(F5VirtualServer).filter(F5VirtualServer.vs_ip == ip).all()
            for vs in vs_list:
                vsn = f"f5_vs:{vs.name}"
                item_vs = {"asset_type": "f5_vs", "asset_key": vs.name}
                _fill_status(item_vs, db)
                _add_node(vsn, "f5_vs", vs.name, item_vs["status"], item_vs["status_label"])
                _add_edge(dn, vsn, f"VS {ip}:{vs.vs_port or ''}")

                # 成员
                members = db.query(F5PoolMember).filter(
                    F5PoolMember.f5_device_id == vs.f5_device_id,
                    F5PoolMember.pool_name == vs.pool_name,
                    F5PoolMember.member_ip != "",
                ).all()
                for m in members:
                    mkey = f"f5_member:{vs.pool_name}:{m.member_ip}"
                    item_m = {"asset_type": "f5_member", "asset_key": f"{vs.pool_name}:{m.member_ip}:{m.member_port or ''}"}
                    _fill_status(item_m, db)
                    _add_node(mkey, "f5_member", f"{m.member_ip}:{m.member_port or ''}", item_m["status"], item_m["status_label"])
                    _add_edge(vsn, mkey, "成员")

                    # ── 第4层：成员IP → VM ──
                    if m.member_ip:
                        _link_ip_to_vm(m.member_ip, mkey, db, _add_node, _add_edge, linked_backups, linked_qax)

            # ── 第3层B：域名 → VM (直接匹配，非F5) ──
            _link_ip_to_vm(ip, dn, db, _add_node, _add_edge, linked_backups, linked_qax)

    # ── 独立关联的 F5 成员：未在链路中发现时挂到域名/IP下，优先匹配 VM ──
    for ip, mkey in list(linked_members.items()):
        mn = f"f5_member:{mkey}"
        if mn in node_seen:
            continue
        item_m = {"asset_type": "f5_member", "asset_key": mkey}
        _fill_status(item_m, db)
        parent_found = False
        for domain in linked_domains:
            dn = f"domain:{domain}"
            if dn in node_seen:
                zdns_ips = db.query(ZDNSDomainMap.ip_address).filter(
                    ZDNSDomainMap.domain_name == domain, ZDNSDomainMap.ip_address != "",
                ).distinct().all()
                for (dip,) in zdns_ips:
                    if dip == ip:
                        _add_node(mn, "f5_member", mkey[:40], item_m["status"], item_m["status_label"])
                        _add_edge(dn, mn, "成员")
                        parent_found = True
                        break
                if parent_found:
                    break
        if not parent_found:
            _add_node(mn, "f5_member", mkey[:40], item_m["status"], item_m["status_label"])
            _add_edge(sys_name, mn, "成员")
        # 成员下挂 VM（IP 匹配 + ScanResult MAC 兜底）
        from app.models.scan_result import ScanResult
        member_mac_set = set()
        for (mac,) in db.query(ScanResult.mac_address).filter(
            ScanResult.ip_address == ip, ScanResult.mac_address != "",
            ScanResult.mac_address.isnot(None),
        ).distinct().all():
            member_mac_set.add(mac)
        for vm_name in list(linked_vms):
            vmn = f"vm:{vm_name}"
            if vmn in node_seen:
                continue
            vm_row = db.query(VMInventory).filter(VMInventory.vm_name == vm_name).first()
            if not vm_row:
                continue
            vips = [x.strip() for x in (vm_row.ip_address or "").split(",")]
            if ip in vips:
                item_v2 = {"asset_type": "vm", "asset_key": vm_name}
                _fill_status(item_v2, db)
                _add_node(vmn, "vm", vm_name, item_v2["status"], item_v2["status_label"])
                _add_edge(mn, vmn, "VM")
            elif vm_row.mac_address and member_mac_set:
                for mac_short in vm_row.mac_address.split(",")[:1]:
                    if mac_short.strip() in member_mac_set:
                        item_v2 = {"asset_type": "vm", "asset_key": vm_name}
                        _fill_status(item_v2, db)
                        _add_node(vmn, "vm", vm_name, item_v2["status"], item_v2["status_label"])
                        _add_edge(mn, vmn, "VM")
                        break

    # ── 已绑定的 VM → 备份 + 椒图 ──
    for vm_name in linked_vms:
        vmn = f"vm:{vm_name}"
        if vmn not in node_seen:
            item_v = {"asset_type": "vm", "asset_key": vm_name}
            _fill_status(item_v, db)
            _add_node(vmn, "vm", vm_name, item_v["status"], item_v["status_label"])

        # 备份
        for b in db.query(DingJiaBackupRecord).filter(DingJiaBackupRecord.vm_name == vm_name).all():
            bn = f"backup:{vm_name}"
            item_b = {"asset_type": "backup", "asset_key": vm_name}
            _fill_status(item_b, db)
            _add_node(bn, "backup", vm_name, item_b["status"], item_b["status_label"])
            _add_edge(vmn, bn, "备份")

    # ── 独立关联的 QAX 节点：优先查找归属 VM ──
    for qkey in linked_qax:
        qax_name = qkey.split("@@")[0]
        qax_ip = qkey.split("@@")[1] if "@@" in qkey else ""
        qn = f"qax:{qkey}"
        if qn in node_seen:
            continue
        item_q = {"asset_type": "qax", "asset_key": qkey}
        _fill_status(item_q, db)
        # 尝试找到此 QAX 对应的 VM（通过匹配IP查ScanResult→MAC→VM）
        parent_found = False
        if qax_ip:
            from app.models.scan_result import ScanResult
            macs = db.query(ScanResult.mac_address).filter(
                ScanResult.ip_address == qax_ip, ScanResult.mac_address != "",
                ScanResult.mac_address.isnot(None),
            ).distinct().all()
            for (mac,) in macs:
                for vm in db.query(VMInventory).filter(VMInventory.mac_address.contains(mac)).all():
                    vmn = f"vm:{vm.vm_name}"
                    if vmn in node_seen:
                            _add_node(qn, "qax", qkey[:40], item_q["status"], item_q["status_label"])
                            _add_edge(vmn, qn, "椒图")
                            parent_found = True
                            break
                if parent_found:
                    break
        if not parent_found:
            _add_node(qn, "qax", qkey[:40], item_q["status"], item_q["status_label"])
            _add_edge(sys_name, qn, "椒图")

        # ── 独立关联的 F5 VS：未在链路中发现时挂到域名/IP下 ──
    for vs_name in linked_vs:
        vsn = f"f5_vs:{vs_name}"
        if vsn in node_seen:
            continue
        item_vs = {"asset_type": "f5_vs", "asset_key": vs_name}
        _fill_status(item_vs, db)
        # 查 VS 的 IP，尝试挂到相同 IP 的域名下
        vs_row = db.query(F5VirtualServer).filter(F5VirtualServer.name == vs_name).first()
        vs_ip = vs_row.vs_ip if vs_row else ""
        parent_found = False
        if vs_ip:
            for domain in linked_domains:
                dn = f"domain:{domain}"
                if dn in node_seen:
                    zdns_ips = db.query(ZDNSDomainMap.ip_address).filter(
                        ZDNSDomainMap.domain_name == domain, ZDNSDomainMap.ip_address != "",
                    ).distinct().all()
                    for (dip,) in zdns_ips:
                        if dip == vs_ip:
                            _add_node(vsn, "f5_vs", vs_name[:40], item_vs["status"], item_vs["status_label"])
                            _add_edge(dn, vsn, f"VS {vs_ip}")
                            parent_found = True
                            break
                    if parent_found:
                        break
        if not parent_found:
            _add_node(vsn, "f5_vs", vs_name[:40], item_vs["status"], item_vs["status_label"])
            _add_edge(sys_name, vsn, "F5 VS")

    # ── 独立关联的 VM：不在成员下的挂到系统 ──
    for vm_name in linked_vms:
        vmn = f"vm:{vm_name}"
        if vmn in node_seen:
            continue
        item_v = {"asset_type": "vm", "asset_key": vm_name}
        _fill_status(item_v, db)
        _add_node(vmn, "vm", vm_name, item_v["status"], item_v["status_label"])
        _add_edge(sys_name, vmn, "VM")

    # ── 兜底：孤立节点（无父连接的）统一挂到系统节点 ──
    all_linked_nodes = {e.target for e in edges}
    all_linked_nodes.add(sys_name)
    for node in nodes:
        if node.name not in all_linked_nodes and node.category != "system":
            _add_edge(sys_name, node.name, node.category)

    return TopologyData(nodes=nodes, links=edges)


def _link_ip_to_vm(ip: str, parent_node: str, db: Session,
                    _add_node, _add_edge, linked_backups=None, linked_qax=None):
    """辅助：IP → VM 匹配（VM清单IP + 交换机扫描结果MAC反查兜底）"""
    vm_found = set()
    # 方式1：直接IP匹配
    for vm in db.query(VMInventory).filter(VMInventory.ip_address.contains(ip)).all():
        ips = [x.strip() for x in (vm.ip_address or "").split(",")]
        if ip in ips and vm.vm_name not in vm_found:
            vm_found.add(vm.vm_name)
            _emit_vm_node(vm.vm_name, ip, parent_node, db, _add_node, _add_edge, linked_backups, linked_qax)

    # 方式2：交换机扫描结果 IP→MAC→VM 兜底（VM清单IP未补全时）
    if not vm_found:
        from app.models.scan_result import ScanResult
        macs = db.query(ScanResult.mac_address).filter(
            ScanResult.ip_address == ip,
            ScanResult.mac_address != "",
            ScanResult.mac_address.isnot(None),
        ).distinct().all()
        for (mac,) in macs:
            for vm in db.query(VMInventory).filter(VMInventory.mac_address.contains(mac)).all():
                if vm.vm_name not in vm_found:
                    vm_found.add(vm.vm_name)
                    _emit_vm_node(vm.vm_name, ip, parent_node, db, _add_node, _add_edge, linked_backups, linked_qax)


def _emit_vm_node(vm_name: str, ip: str, parent_node: str, db: Session,
                  _add_node, _add_edge, linked_backups=None, linked_qax=None):
    """辅助：生成 VM 节点及下属备份/椒图节点（仅已关联的）"""
    linked_backups = linked_backups or {}
    linked_qax = linked_qax or {}
    vmn = f"vm:{vm_name}"
    item = {"asset_type": "vm", "asset_key": vm_name}
    _fill_status(item, db)
    _add_node(vmn, "vm", vm_name, item["status"], item["status_label"])
    _add_edge(parent_node, vmn, "VM")

    # VM → 备份（仅已关联的）
    if vm_name in linked_backups:
        bn = f"backup:{vm_name}"
        item_b = {"asset_type": "backup", "asset_key": vm_name}
        _fill_status(item_b, db)
        _add_node(bn, "backup", vm_name, item_b["status"], item_b["status_label"])
        _add_edge(vmn, bn, "备份")

    # VM → 椒图（仅已关联的，通过IP匹配找到对应QAX key）
    for qkey in linked_qax:
        qax_name = qkey.split("@@")[0]
        qax_ip = qkey.split("@@")[1] if "@@" in qkey else ip
        srv = db.query(QianXinServer).filter(
            (QianXinServer.machine_name == qax_name) | (QianXinServer.ipv4 == qax_name)
        ).first()
        if srv and (srv.ipv4 == ip or srv.intranet_ip == ip or qax_ip == ip):
            qn = f"qax:{qkey}"
            item_q = {"asset_type": "qax", "asset_key": qkey}
            _fill_status(item_q, db)
            _add_node(qn, "qax", qax_name[:40], item_q["status"], item_q["status_label"])
            _add_edge(vmn, qn, "椒图")


# ══════════════════════════════════════════════════════════════════
# 端点 6: 全局总览
# ══════════════════════════════════════════════════════════════════

@router.get("/overview", response_model=MonitorOverview)
def get_overview(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    base = db.query(InfoSystem).filter(
        InfoSystem.system_name != "",
        ~InfoSystem.fill_type.in_(["注销", "申请注销"])
    )
    base = _filter_systems_by_user(base, current_user, db)
    systems = base.order_by(InfoSystem.system_name).all()
    items: list[SystemSummary] = []
    normal = warning = critical = 0

    for s in systems:
        links_list = db.query(SystemAssetLink).filter(
            SystemAssetLink.info_system_id == s.id
        ).all()
        if not links_list:
            continue  # 仅显示有关联资产的系统

        abnormal = 0
        for link in links_list:
            item = {"asset_type": link.asset_type, "asset_key": link.asset_key}
            _fill_status(item, db)
            if item["status"] == "down":
                abnormal += 1

        if abnormal == 0:
            status = "normal"
            normal += 1
        elif abnormal < len(links_list):
            status = "warning"
            warning += 1
        else:
            status = "critical"
            critical += 1

        items.append(SystemSummary(
            id=s.id,
            system_name=s.system_name,
            dept_name=s.dept_name or "",
            asset_count=len(links_list),
            abnormal_count=abnormal,
            status=status,
        ))

    return MonitorOverview(
        total_systems=len(items),
        normal_count=normal,
        warning_count=warning,
        critical_count=critical,
        systems=items,
    )


# ══════════════════════════════════════════════════════════════════
# 端点 7: 资产搜索（用于添加关联时搜索）
# ══════════════════════════════════════════════════════════════════

@router.post("/systems/{system_id}/auto-link")
def auto_link_assets(
    system_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """自动关联（按准确链路）：
    信息系统 → 域名 → ZDNS 公网 IP → F5 VS（匹配公网 IP）→ VS 的 iRules/ApplicationMap
    按域名获取 Pool 名称 → Pool 成员（内网 IP）→ 虚拟机 → 备份/椒图。
    若 VS 无域名规则映射且直接绑定 Pool（无 iRule 域名路由），则直接取 VS 默认 Pool 成员。
    """
    sys = db.query(InfoSystem).filter(InfoSystem.id == system_id).first()
    if not sys:
        raise HTTPException(404, "信息系统不存在")

    added = 0
    removed = 0
    seen = set()
    existing_links = db.query(SystemAssetLink).filter(
        SystemAssetLink.info_system_id == system_id
    ).all()
    # 按规范化标识去重（避免 qax 的 machine@@ip 与 machine 形式重复关联）
    seen_norm = {(l.asset_type, _norm_link_key(l.asset_type, l.asset_key)) for l in existing_links}
    desired_f5_vs = set()
    desired_f5_member = set()

    def _link(at: str, ak: str, label: str = "", notes: str = ""):
        nonlocal added
        if not ak:
            return
        key = (at, ak)
        norm_key = (at, _norm_link_key(at, ak))
        if key in seen or norm_key in seen_norm:
            return
        seen.add(key)
        seen_norm.add(norm_key)
        db.add(SystemAssetLink(
            info_system_id=system_id, asset_type=at, asset_key=ak,
            asset_label=label, notes=notes, created_by=current_user.id,
        ))
        added += 1

    def _link_f5_vs(vs_name: str):
        if not vs_name:
            return
        desired_f5_vs.add(_norm_link_key("f5_vs", vs_name))
        _link("f5_vs", vs_name, "负载均衡")

    def _link_f5_member(pool_name: str, member_ip: str, member_port):
        if not member_ip:
            return
        mk = f"{pool_name or ''}:{member_ip}:{member_port or ''}"
        desired_f5_member.add(_norm_link_key("f5_member", mk))
        _link("f5_member", mk, "负载均衡")

    def _clean_domain(raw: str) -> str:
        d = (raw or "").strip().lower()
        for p in ("https://", "http://"):
            if d.startswith(p):
                d = d[len(p):]
        return d.split("/")[0].split(":")[0].strip().strip(".")

    # ── 1. 系统域名 ──
    domains = set()
    if sys.domain:
        for raw in sys.domain.replace(",", " ").replace(";", " ").replace("，", " ").split():
            d = _clean_domain(raw)
            if d:
                domains.add(d)
                _link("domain", d, "域名")
    # 已绑定域名也纳入
    for l in db.query(SystemAssetLink).filter(
        SystemAssetLink.info_system_id == system_id,
        SystemAssetLink.asset_type == "domain",
    ).all():
        d = _clean_domain(l.asset_key or "")
        if d:
            domains.add(d)

    def _get_public_ips(domain: str) -> list:
        ips = []
        rows = db.query(ZDNSDomainMap.ip_address).filter(
            sa_func.lower(ZDNSDomainMap.domain_name) == domain,
            ZDNSDomainMap.record_type.in_(["A", "AAAA"]),
            ZDNSDomainMap.ip_address != "",
        ).distinct().all()
        for (ip,) in rows:
            if ip and ip.strip() not in ips:
                ips.append(ip.strip())
        if not ips:
            drow = db.query(DomainInventory.ip_address).filter(
                sa_func.lower(DomainInventory.domain_name) == domain,
                DomainInventory.ip_address != "",
            ).first()
            if drow and drow[0]:
                for ip in str(drow[0]).split(","):
                    if ip.strip() and ip.strip() not in ips:
                        ips.append(ip.strip())
        return ips

    # ── 2. 域名 → 公网IP → F5 路由映射 → 成员IP ──
    # 注意：一个公网 IP 可能被多个 VS/多个域名共享（如 202.118.223.23）。
    # 必须优先使用该域名明确的 iRule 路由映射；只有“公网 IP 专享 VS”或 VS 默认 Pool
    # 名称明确属于该域名时，才允许使用 VS 默认 Pool，避免把同一 VIP 下其他业务的 Pool 误关联进来。
    member_ips = set()          # 正确链路解析出的内网成员 IP
    direct_vm_ips = set()       # 无 F5 VS 时由公网 IP 直接匹配虚拟机

    def _vs_has_rules(vs) -> bool:
        raw = (vs.rules or "").strip()
        if not raw:
            return False
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return any(str(x).strip() for x in parsed)
            return bool(parsed)
        except Exception:
            return raw not in ("", "[]", "null", "None")

    def _link_default_pool(vs):
        """关联 VS 默认 Pool 的全部成员（仅用于确认无歧义的直连场景）。"""
        if not vs.pool_name:
            return
        for m in db.query(F5PoolMember).filter(
            F5PoolMember.f5_device_id == vs.f5_device_id,
            F5PoolMember.pool_name == vs.pool_name,
            F5PoolMember.member_ip != "",
        ).all():
            _link_f5_member(vs.pool_name, m.member_ip, m.member_port)
            member_ips.add(m.member_ip)

    for domain in domains:
        pub_ips = _get_public_ips(domain)

        # 2.1 优先：该域名明确的 iRule 路由映射（域名 → VS → Pool → 成员）
        app_rows = db.query(F5ApplicationMap).filter(
            F5ApplicationMap.source == "irule",
            sa_func.lower(F5ApplicationMap.domain_name).like(domain + "%"),
        ).all()
        app_rows = [
            am for am in app_rows
            if (am.domain_name or "").strip().lower() == domain
            or (am.domain_name or "").strip().lower().startswith(domain + ":")
        ]
        # 域名有公网解析时，仅采用实际解析到的 VS IP 对应映射，避免使用过期映射
        if pub_ips and app_rows:
            app_rows = [am for am in app_rows if (am.vs_ip or "").strip() in pub_ips]
        if app_rows:
            for am in app_rows:
                if am.vs_name:
                    _link_f5_vs(am.vs_name)
                if am.member_ip:
                    _link_f5_member(am.pool_name or "", am.member_ip, am.member_port)
                    member_ips.add(am.member_ip)
            continue

        # 2.2 无域名 iRule 映射：考虑公网 IP 直连 VS 默认 Pool 的场景
        if not pub_ips:
            continue
        matched_vs = db.query(F5VirtualServer).filter(
            F5VirtualServer.vs_ip.in_(pub_ips)
        ).all()
        if not matched_vs:
            # 无 F5 介入：公网 IP 直接指向虚拟机
            for ip in pub_ips:
                direct_vm_ips.add(ip)
            continue
        # 同名 VS 可能在不同 F5 设备上重复，按名称归一判断是否共享 VIP
        unique_vs_names = {vs.name for vs in matched_vs if vs.name}
        no_rule_vs = [vs for vs in matched_vs if not _vs_has_rules(vs)]
        if not no_rule_vs:
            # 该 VIP 上的 VS 均配置了 iRule，但没有匹配此域名的规则 -> 不能关联默认 Pool
            continue
        if len(unique_vs_names) == 1:
            # 该公网 IP 专属于单个无规则 VS，直接使用其默认 Pool
            for vs in no_rule_vs:
                _link_f5_vs(vs.name)
                _link_default_pool(vs)
            continue
        # 共享 VIP 场景：仅当 VS 默认 Pool 名称明确包含该域名时才使用
        for vs in no_rule_vs:
            pool_lc = (vs.pool_name or "").strip().lower()
            if pool_lc and domain in pool_lc:
                _link_f5_vs(vs.name)
                _link_default_pool(vs)

    # ── 3. 内网成员 IP / 直连公网 IP → 虚拟机 ──
    def _find_vms_by_ip(ip: str) -> set[str]:
        found = set()
        for vm in db.query(VMInventory).filter(VMInventory.ip_address.contains(ip)).all():
            ips = [x.strip() for x in (vm.ip_address or "").split(",")]
            if ip in ips:
                found.add(vm.vm_name)
        # 交换机扫描结果 MAC→VM 兜底
        if not found:
            from app.models.scan_result import ScanResult
            macs = db.query(ScanResult.mac_address).filter(
                ScanResult.ip_address == ip, ScanResult.mac_address != "",
                ScanResult.mac_address.isnot(None),
            ).distinct().all()
            for (mac,) in macs:
                for vm in db.query(VMInventory).filter(VMInventory.mac_address.contains(mac)).all():
                    found.add(vm.vm_name)
        return found

    vm_names_found = set()

    def _link_vm_by_ip(ip: str):
        for vm_name in _find_vms_by_ip(ip):
            if vm_name in vm_names_found:
                continue
            vm = db.query(VMInventory).filter(VMInventory.vm_name == vm_name).first()
            _link("vm", vm_name, "", vm.remark if vm else "")
            vm_names_found.add(vm_name)

    for ip in member_ips:
        _link_vm_by_ip(ip)
    for ip in direct_vm_ips:
        _link_vm_by_ip(ip)

    # ── 4. VM → 备份 + IP收集 → 椒图 ──
    all_ips_for_qax = set(member_ips) | set(direct_vm_ips)
    for vm_name in vm_names_found:
        vm = db.query(VMInventory).filter(VMInventory.vm_name == vm_name).first()
        if vm:
            if db.query(DingJiaBackupRecord).filter(DingJiaBackupRecord.vm_name == vm_name).first():
                _link("backup", vm_name, "备份")
            if vm.ip_address:
                for ip in vm.ip_address.split(","):
                    ip = ip.strip()
                    if ip:
                        all_ips_for_qax.add(ip)

    # ── 5. IP → 椒图 ──
    for ip in all_ips_for_qax:
        for q in db.query(QianXinServer).filter(
            (QianXinServer.ipv4 == ip) | (QianXinServer.intranet_ip == ip)
        ).all():
            _link("qax", f"{q.machine_name or q.ipv4 or ''}@@{ip}", "安全")

    # ── 6. 清理旧的错误关联（不在本次准确链路结果中的 VS/成员，以及由错误成员带出的VM/备份/椒图）─
    import re as _re
    removed_member_ips = set()
    for l in list(existing_links):
        if l.asset_type == "f5_vs":
            if _norm_link_key("f5_vs", l.asset_key) not in desired_f5_vs:
                db.delete(l)
                removed += 1
        elif l.asset_type == "f5_member":
            if _norm_link_key("f5_member", l.asset_key) not in desired_f5_member:
                m = _re.search(r"(\d{1,3}(?:\.\d{1,3}){3})", l.asset_key or "")
                if m:
                    removed_member_ips.add(m.group(1))
                db.delete(l)
                removed += 1

    # 错误 F5 成员 IP 带出的自动关联 VM（人工标注过角色的关联保留）
    removed_vm_names = set()
    removed_vm_ips = set()
    if removed_member_ips:
        for l in list(existing_links):
            if l.asset_type != "vm" or l.asset_key in vm_names_found:
                continue
            if (l.asset_label or "").strip():
                continue
            vm = db.query(VMInventory).filter(VMInventory.vm_name == l.asset_key).first()
            if not vm:
                continue
            vm_ips = {ip.strip() for ip in (vm.ip_address or "").split(",") if ip.strip()}
            if vm_ips & removed_member_ips:
                removed_vm_names.add(l.asset_key)
                removed_vm_ips.update(vm_ips)
                db.delete(l)
                removed += 1
        # 清理这些错误 VM 的自动备份/椒图关联
        for l in list(existing_links):
            if l.asset_type == "backup" and l.asset_key in removed_vm_names:
                db.delete(l)
                removed += 1
            elif l.asset_type == "qax":
                qax_ip = (l.asset_key or "").split("@@")[-1] if "@@" in (l.asset_key or "") else ""
                if qax_ip and (qax_ip in removed_member_ips or qax_ip in removed_vm_ips):
                    db.delete(l)
                    removed += 1

    # ── 7. 已绑定VM补充（无成员IP兜底）─
    for l in db.query(SystemAssetLink).filter(
        SystemAssetLink.info_system_id == system_id,
        SystemAssetLink.asset_type == "vm",
    ).all():
        vm_name = l.asset_key
        vm = db.query(VMInventory).filter(VMInventory.vm_name == vm_name).first()
        if vm:
            if db.query(DingJiaBackupRecord).filter(DingJiaBackupRecord.vm_name == vm_name).first():
                _link("backup", vm_name, "备份")
            if vm.ip_address:
                for ip in vm.ip_address.split(","):
                    ip = ip.strip()
                    if ip:
                        for q in db.query(QianXinServer).filter(
                            (QianXinServer.ipv4 == ip) | (QianXinServer.intranet_ip == ip)
                        ).all():
                            _link("qax", f"{q.machine_name or q.ipv4 or ''}@@{ip}", "安全")

    db.commit()
    msg = f"自动关联完成，新增 {added} 个资产"
    if removed:
        msg += f"，移除 {removed} 个不准确关联"
    return {"added": added, "removed": removed, "message": msg}


@router.get("/vm-folders")
def get_vm_folders(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取VM文件夹树形结构（层级树，按权限）"""
    from app.api.assets import _get_visible_dept_ids, _get_sub_dept_ids

    base = db.query(VMInventory.vm_folder, sa_func.count(VMInventory.id))
    # 权限过滤
    dept_ids = _get_visible_dept_ids(db, current_user)
    if dept_ids is not None:
        base = base.filter(VMInventory.department_id.in_(dept_ids))
    base = base.filter(VMInventory.vm_folder != "").group_by(VMInventory.vm_folder)
    rows = base.all()

    # 构建树：把 /a/b/c 拆成层级
    tree_map: dict[str, dict] = {}
    for fname, cnt in rows:
        parts = [p for p in fname.split("/") if p]
        path = ""
        for i, part in enumerate(parts):
            parent_path = path
            path = f"{path}/{part}" if path else part
            if path not in tree_map:
                tree_map[path] = {"id": path, "label": part, "path": path, "count": 0, "children": []}
            if parent_path and parent_path in tree_map:
                node = tree_map[path]
                parent = tree_map[parent_path]
                if not any(c["id"] == path for c in parent["children"]):
                    parent["children"].append(node)
        # 叶子节点计数
        if path in tree_map:
            tree_map[path]["count"] += cnt

    # 排序并返回根节点
    def sort_tree(nodes):
        nodes.sort(key=lambda x: x["label"])
        for n in nodes:
            if n["children"]:
                sort_tree(n["children"])

    roots = [v for v in tree_map.values() if "/" not in v["path"]]
    sort_tree(roots)
    for root in roots:
        root["count"] = _sum_tree_count(root)
    return {"folders": roots}


def _sum_tree_count(node: dict) -> int:
    total = node.get("count", 0)
    for child in node.get("children", []):
        total += _sum_tree_count(child)
    return total


@router.get("/search-assets", response_model=AssetSearchResult)
def search_assets(
    asset_type: str = Query(..., description="domain/vm/f5_vs/f5_member/backup/qax"),
    search: str = Query("", max_length=255),
    folder: str = Query("", max_length=255, description="VM文件夹过滤"),
    page: int = Query(1, ge=1),
    size: int = Query(30, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    items = []
    q = search.lower()

    if asset_type == "domain":
        base = db.query(DomainInventory).filter(DomainInventory.domain_name != "")
        if q:
            base = base.filter(DomainInventory.domain_name.contains(q))
        rows = base.order_by(DomainInventory.domain_name).offset((page-1)*size).limit(size).all()
        total = base.count()
        for r in rows:
            items.append({"key": r.domain_name, "name": r.domain_name, "ip": r.ip_address or "", "extra": r.record_type or ""})

    elif asset_type == "vm":
        base = db.query(VMInventory)
        # 权限过滤
        from app.api.assets import _get_visible_dept_ids
        dept_ids = _get_visible_dept_ids(db, current_user)
        if dept_ids is not None:
            base = base.filter(VMInventory.department_id.in_(dept_ids))
        if folder:
            base = base.filter(
                (VMInventory.vm_folder == folder) |
                (VMInventory.vm_folder.like(f"{folder}/%"))
            )
        if q:
            base = base.filter(
                VMInventory.vm_name.contains(q) |
                VMInventory.ip_address.contains(q) |
                VMInventory.remark.contains(q)
            )
        rows = base.order_by(VMInventory.vm_name).offset((page-1)*size).limit(size).all()
        total = base.count()
        from app.services.vm_os import load_qax_os_map, resolve_vm_os
        qax_os_map = load_qax_os_map(db)
        for r in rows:
            items.append({
                "key": r.vm_name,
                "name": r.vm_name,
                "ip": (r.ip_address or "").split(",")[0],
                "extra": r.power_state or "",
                "folder": r.vm_folder or "",
                "remark": r.remark or "",
                "os": resolve_vm_os(r.ip_address, r.os_name, qax_os_map),
                "role_hint": _guess_role(r.remark or ""),
            })

    elif asset_type == "f5_vs":
        base = db.query(F5VirtualServer)
        if q:
            base = base.filter(F5VirtualServer.name.contains(q))
        rows = base.order_by(F5VirtualServer.name).offset((page-1)*size).limit(size).all()
        total = base.count()
        for r in rows:
            items.append({"key": r.name, "name": r.name, "ip": r.vs_ip or "", "extra": f"port {r.vs_port}" if r.vs_port else ""})

    elif asset_type == "f5_member":
        base = db.query(F5PoolMember)
        if q:
            base = base.filter(F5PoolMember.member_ip.contains(q) | F5PoolMember.pool_name.contains(q))
        rows = base.order_by(F5PoolMember.pool_name, F5PoolMember.member_ip).offset((page-1)*size).limit(size).all()
        total = base.count()
        for r in rows:
            key = f"{r.pool_name}:{r.member_ip}:{r.member_port or ''}"
            items.append({"key": key, "name": f"{r.member_ip}:{r.member_port or ''}", "ip": r.member_ip, "extra": f"Pool: {r.pool_name}"})

    elif asset_type == "backup":
        base = db.query(DingJiaBackupRecord).filter(DingJiaBackupRecord.vm_name != "")
        if q:
            base = base.filter(DingJiaBackupRecord.vm_name.contains(q) | DingJiaBackupRecord.host_ip.contains(q))
        rows = base.order_by(DingJiaBackupRecord.vm_name).offset((page-1)*size).limit(size).all()
        total = base.count()
        seen = set()
        for r in rows:
            if r.vm_name in seen:
                continue
            seen.add(r.vm_name)
            items.append({"key": r.vm_name, "name": r.vm_name, "ip": r.host_ip or "", "extra": r.job_name or ""})

    elif asset_type == "qax":
        base = db.query(QianXinServer)
        if q:
            base = base.filter(QianXinServer.machine_name.contains(q) | QianXinServer.ipv4.contains(q))
        rows = base.order_by(QianXinServer.machine_name).offset((page-1)*size).limit(size).all()
        total = base.count()
        for r in rows:
            items.append({"key": r.machine_name or r.ipv4 or "", "name": r.machine_name or "", "ip": r.ipv4 or "", "extra": r.operation_system or ""})

    else:
        total = 0

    return AssetSearchResult(items=items, total=total)
