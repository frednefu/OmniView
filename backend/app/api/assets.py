"""信息资产管理 — 部门资产查询、未关联资产、搜索。"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import text, bindparam, or_, and_

from app.database import get_db
from app.api.deps import get_current_user, require_admin, require_admin_or_dept
from app.models.user import User
from app.models.department import Department
from app.services.vm_os import load_qax_os_map, resolve_vm_os
from app.services.rbac_service import (
    get_data_scope, get_scope_visible_dept_ids, get_unit_dept_ids, can_manage_scoped_asset,
)

router = APIRouter(prefix="/assets", tags=["信息资产管理"])


def _is_admin_user(u) -> bool:
    from app.services.rbac_service import is_active_admin
    return is_active_admin(u)


def _is_dept_admin_or_admin(u) -> bool:
    """当前生效角色为管理员/部门级管理员。"""
    from app.services.rbac_service import is_active_admin_or_dept
    return is_active_admin_or_dept(u)


def _get_sub_dept_ids(db: Session, dept_id: int) -> list[int]:
    """获取部门及其所有下级部门 ID 列表。"""
    dept = db.execute(text("SELECT dwbm FROM departments WHERE id=:id"), {"id": dept_id}).fetchone()
    if not dept:
        return [dept_id]
    all_depts = db.execute(text("SELECT id, dwbm, lsdwh FROM departments")).fetchall()
    children_map = {}
    for d in all_depts:
        children_map.setdefault(d.lsdwh or "__root__", []).append(d.id)

    result = [dept_id]
    def collect(dwbm):
        for cid in children_map.get(dwbm, []):
            if cid not in result:
                result.append(cid)
                child = next((d for d in all_depts if d.id == cid), None)
                if child:
                    collect(child.dwbm)
    collect(dept.dwbm)
    return result


def _should_skip_domain(name: str) -> bool:
    """排除 in-addr.arpa 等反向解析域名。"""
    if not name:
        return True
    return ".in-addr.arpa" in name.lower()


def _collect_domains(db: Session, linked_ips: set = None) -> list[dict]:
    """从 domain_inventory 物理表收集域名。"""
    seen = {}
    rows = db.execute(text(
        "SELECT domain_name, record_type, ip_address, source, owner_user_id, department_id, owner_name, source_type, vm_name, claim_status FROM domain_inventory"
    )).fetchall()
    for r in rows:
        name = (r.domain_name or "").strip()
        if _should_skip_domain(name): continue
        if linked_ips is not None:
            if (r.ip_address or "").strip() in linked_ips: continue
            if r.owner_user_id or r.department_id: continue
        key = name.lower()
        if key not in seen:
            seen[key] = {"domain_name": name, "record_type": r.record_type,
                         "ip_address": r.ip_address, "source": r.source or "ZDNS",
                         "vm_name": r.vm_name or None, "vm_id": None,
                         "source_type": r.source_type or "",
                         "owner_user_id": r.owner_user_id, "owner_name": r.owner_name or "",
                         "department_id": r.department_id,
                         "claim_status": r.claim_status or ""}
    return list(seen.values())


@router.get("/vm-filters")
def get_vm_filters(department_id: int = Query(None, description="按部门筛选文件夹"),
                   db: Session = Depends(get_db), _=Depends(get_current_user)):
    """获取 VM 筛选选项。"""
    power_states = db.execute(text(
        "SELECT DISTINCT power_state FROM vm_inventory WHERE power_state IS NOT NULL AND power_state != ''"
    )).fetchall()
    os_names = db.execute(text(
        "SELECT DISTINCT os_name FROM vm_inventory WHERE os_name IS NOT NULL AND os_name != ''"
    )).fetchall()
    qax_os_names = db.execute(text(
        "SELECT DISTINCT operation_system FROM qax_servers WHERE operation_system IS NOT NULL AND operation_system != ''"
    )).fetchall()
    networks = db.execute(text(
        "SELECT DISTINCT network_name FROM vm_inventory WHERE network_name IS NOT NULL AND network_name != ''"
    )).fetchall()

    # 文件夹：可选按部门（含子部门）过滤
    # department_id=0 表示未关联资产（claim_status='unlinked'或未在asset_inventory中）
    if department_id == 0:
        folders = db.execute(text(
            "SELECT DISTINCT v.vm_folder FROM vm_inventory v "
            "LEFT JOIN asset_inventory a ON v.vm_name = a.vm_name "
            "WHERE (a.id IS NULL OR a.claim_status = 'unlinked') "
            "AND v.vm_folder IS NOT NULL AND v.vm_folder != ''"
        )).fetchall()
    elif department_id is not None and department_id > 0:
        sub_ids = _get_sub_dept_ids(db, department_id)
        placeholders = ",".join(str(s) for s in sub_ids)
        folders = db.execute(text(
            f"SELECT DISTINCT v.vm_folder FROM vm_inventory v "
            f"JOIN asset_inventory a ON v.vm_name = a.vm_name "
            f"WHERE a.department_id IN ({placeholders}) AND v.vm_folder IS NOT NULL AND v.vm_folder != ''"
        )).fetchall()
    else:
        folders = db.execute(text(
            "SELECT DISTINCT vm_folder FROM vm_inventory WHERE vm_folder IS NOT NULL AND vm_folder != ''"
        )).fetchall()
    return {
        "power_states": [r.power_state for r in power_states],
        "os_names": sorted({r[0] for r in os_names if r[0]} | {r[0] for r in qax_os_names if r[0]}),
        "networks": [r.network_name for r in networks],
        "folders": [r.vm_folder for r in folders],
    }


def _get_visible_dept_ids(db: Session, user: User) -> set[int] | None:
    """按 RBAC 数据权限（assets）返回可见部门 ID 集合；None 表示全校可见。"""
    scope = get_data_scope(db, user, "assets")
    if scope is None:
        return set()
    return get_scope_visible_dept_ids(db, user, scope)


@router.post("/sync")
def sync_assets(db: Session = Depends(get_db), _=Depends(require_admin)):
    """从 vm_inventory 同步新 VM 到 asset_inventory（新 VM 标记为 unlinked）。

    还清理 asset_inventory 中在 vm_inventory 已不存在的僵尸记录。
    """
    from app.models.scan_log import ScanLog as SL, ScanStatus as SST, TriggerType as TT
    from datetime import datetime as dt, timezone as tz, timedelta as td
    tz8 = tz(td(hours=8))
    now_start = dt.now(tz8).replace(tzinfo=None)
    sl = SL(source_type="asset_sync", source_name="资产同步",
            triggered_by=TT.manual, status=SST.running, started_at=now_start)
    db.add(sl); db.commit(); db.refresh(sl)

    vi_total = db.execute(text("SELECT COUNT(*) FROM vm_inventory")).scalar() or 0
    ai_before = db.execute(text("SELECT COUNT(*) FROM asset_inventory")).scalar() or 0

    # 1. 将 vm_inventory 中新增的 VM 插入 asset_inventory（显式设为 unlinked）
    new_rows = db.execute(text(
        "INSERT IGNORE INTO asset_inventory (vm_name, claim_status) "
        "SELECT vm_name, 'unlinked' FROM vm_inventory "
        "WHERE vm_name IS NOT NULL AND vm_name != '' "
        "  AND (source_status IS NULL OR source_status = 'active')"
    ))
    db.commit()
    new_count = new_rows.rowcount

    # 1a. 修复已有的 NULL claim_status → 'unlinked'（历史遗留）
    fixed_rows = db.execute(text(
        "UPDATE asset_inventory SET claim_status = 'unlinked' WHERE claim_status IS NULL"
    ))
    db.commit()

    # 注意：不再按 updated_at 清理 VM，也不再删除 asset_inventory 记录。
    # 系统不定期关机可能造成同步间隔超期，不能据此判定僵尸数据；
    # vCenter 中缺失的 VM 由扫描任务软标记为 deleted_in_vcenter，管理信息只能由用户手动删除。

    # 3. 域名同步：有部门归属的VM → 复制负责人/部门/认领状态到 vm_inventory（域名通过IP匹配显示）
    domain_claimed = db.execute(text(
        "UPDATE vm_inventory v "
        "JOIN asset_inventory a ON v.vm_name = a.vm_name "
        "SET v.department_id = a.department_id, "
        "    v.owner_user_id = a.owner_user_id, "
        "    v.claim_status = COALESCE(a.claim_status, 'manual') "
        "WHERE a.department_id IS NOT NULL "
        "  AND (v.department_id IS NULL OR v.owner_user_id IS NULL "
        "       OR v.department_id != a.department_id "
        "       OR v.owner_user_id != a.owner_user_id)"
    ))
    db.commit()
    domain_count = domain_claimed.rowcount

    # 4. 信息系统域名同步：InfoSystem.domain → ZDNS 域名 → VM → 复制管理员/部门
    is_synced = 0
    try:
        from app.models.info_system import InfoSystem, SupplyChain
        systems = db.query(InfoSystem).filter(
            InfoSystem.domain.isnot(None), InfoSystem.domain != "",
            InfoSystem.manager_name.isnot(None), InfoSystem.manager_name != "",
        ).all()
        for s in systems:
            # 清洗域名：去掉 http/https 前缀和路径
            raw_domains = [d.strip() for d in s.domain.split(",") if d.strip()]
            clean_domains = []
            for d in raw_domains:
                d = d.lower()
                for p in ("https://", "http://"):
                    if d.startswith(p):
                        d = d[len(p):]
                d = d.split("/")[0].split(":")[0]  # 去路径和端口
                if d:
                    clean_domains.append(d)
            if not clean_domains:
                continue
            for dom in clean_domains:
                # 匹配 ZDNS 域名
                zdns = db.execute(text(
                    "SELECT ip_address FROM zdns_domain_map WHERE LOWER(domain_name)=:d LIMIT 1"
                ), {"d": dom}).fetchone()
                if not zdns or not zdns.ip_address or not zdns.ip_address.strip():
                    continue
                ip = zdns.ip_address.strip()
                # 更新匹配该 IP 的 VM 的管理员和部门
                updated = db.execute(text(
                    "UPDATE vm_inventory v SET "
                    "  department_id = COALESCE(v.department_id, :dept), "
                    "  owner_user_id = COALESCE(v.owner_user_id, "
                    "    (SELECT id FROM users WHERE name=:mgr_name LIMIT 1)) "
                    "WHERE (v.ip_address LIKE :ip1 OR v.ip_address LIKE :ip2 OR v.ip_address = :ip3) "
                    "  AND (v.department_id IS NULL OR v.owner_user_id IS NULL)"
                ), {"dept": s.dept_id, "mgr_name": s.manager_name,
                    "ip1": f"{ip},%", "ip2": f"%,{ip}", "ip3": ip}).rowcount
                is_synced += updated
        if is_synced > 0:
            db.commit()
    except Exception:
        db.rollback()

    # 5. 数据关联：有管理员的VM → 匹配域名 → 回写信息系统的管理员
    is_manager_synced = 0
    try:
        # 查询有 owner 的 VM，获取其 IP、owner 信息
        vm_rows = db.execute(text(
            "SELECT v.ip_address, v.owner_user_id, u.name as owner_name, u.gh as owner_gh "
            "FROM vm_inventory v JOIN users u ON v.owner_user_id = u.id "
            "WHERE v.owner_user_id IS NOT NULL"
        )).fetchall()
        if vm_rows:
            # 预加载 ZDNS 域名→IP 映射
            zdns_all = db.execute(text(
                "SELECT LOWER(domain_name) as d, ip_address FROM zdns_domain_map"
            )).fetchall()
            zdns_by_ip = {}
            for z in zdns_all:
                ip = (z.ip_address or "").strip()
                if ip and ip not in zdns_by_ip:
                    zdns_by_ip[ip] = z.d

            # 为每个 VM 的 IP 查找对应域名，匹配 InfoSystem
            for v in vm_rows:
                if not v.ip_address:
                    continue
                vm_ips = [ip.strip() for ip in v.ip_address.split(",") if ip.strip()]
                for ip in vm_ips:
                    domain = zdns_by_ip.get(ip)
                    if not domain:
                        continue
                    # 查找域名匹配的信息系统（管理员为空时更新）
                    updated = db.execute(text(
                        "UPDATE info_systems SET manager_name = :name, manager_gh = :gh "
                        "WHERE (manager_gh IS NULL OR manager_gh = '') "
                        "AND (LOWER(domain) LIKE :d1 OR LOWER(domain) LIKE :d2 OR LOWER(domain) = :d3)"
                    ), {
                        "name": v.owner_name, "gh": v.owner_gh,
                        "d1": f"%{domain}%", "d2": f"%{domain},%", "d3": domain,
                    }).rowcount
                    is_manager_synced += updated
        if is_manager_synced > 0:
            db.commit()
    except Exception:
        db.rollback()

    ai_after = db.execute(text("SELECT COUNT(*) FROM asset_inventory")).scalar() or 0
    unlinked = db.execute(text(
        "SELECT COUNT(*) FROM asset_inventory WHERE claim_status = 'unlinked'"
    )).scalar() or 0

    msg_parts = [f"同步完成：新增 {new_count} 个 VM"]
    if domain_count:
        msg_parts.append(f"域名同步 {domain_count} 条")
    if is_synced:
        msg_parts.append(f"信息系统域名同步 {is_synced} 条")
    if is_manager_synced:
        msg_parts.append(f"管理员关联 {is_manager_synced} 条")
    # 物理同步：域名表写入认领信息
    domain_phy = 0
    try:
        # 从 VM 写入域名认领
        d1 = db.execute(text(
            "UPDATE zdns_domain_map z JOIN ("
            "SELECT DISTINCT z2.id, a.owner_user_id, u.name as owner_name, a.department_id "
            "FROM zdns_domain_map z2 "
            "JOIN vm_inventory v ON (v.ip_address LIKE CONCAT('%,',z2.ip_address) OR v.ip_address LIKE CONCAT(z2.ip_address,',%') OR v.ip_address=z2.ip_address) "
            "JOIN asset_inventory a ON v.vm_name=a.vm_name "
            "LEFT JOIN users u ON a.owner_user_id=u.id "
            "WHERE a.owner_user_id IS NOT NULL"
            ") t ON z.id=t.id "
            "SET z.owner_user_id=t.owner_user_id, z.owner_name=t.owner_name, z.department_id=t.department_id"
        )).rowcount
        # 从 IS 写入域名认领
        d2 = db.execute(text(
            "UPDATE zdns_domain_map z JOIN ("
            "SELECT DISTINCT z2.id, s.manager_name as owner_name, s.dept_id "
            "FROM zdns_domain_map z2 JOIN info_systems s ON LOWER(z2.domain_name) IN ("
            "  SELECT TRIM(LOWER(SUBSTRING_INDEX(SUBSTRING_INDEX(SUBSTRING_INDEX(domain,',',n),',',-1),'/',1))) AS d "
            "  FROM info_systems CROSS JOIN (SELECT 1 n UNION SELECT 2 UNION SELECT 3 UNION SELECT 4 UNION SELECT 5) nums "
            "  WHERE domain IS NOT NULL"
            ") "
            "WHERE s.manager_name IS NOT NULL AND s.manager_name!=''"
            ") t ON z.id=t.id "
            "SET z.owner_name=COALESCE(z.owner_name,t.owner_name), z.department_id=COALESCE(z.department_id,t.dept_id)"
        )).rowcount
        domain_phy = d1 + d2
        if domain_phy > 0:
            db.commit()
    except Exception:
        pass
    if domain_phy:
        msg_parts.append(f"域名认领物理写入 {domain_phy} 条")
    # 同步 ZDNS → DomainInventory（物理表，不覆盖已有的认领信息）
    di_count = 0
    try:
        from app.models.domain_inventory import DomainInventory
        # 1. 新增域名（不在物理表中的 ZDNS 域名，默认填报状态为"自动"）
        di_count += db.execute(text(
            "INSERT IGNORE INTO domain_inventory (domain_name, record_type, ip_address, source, claim_status) "
            "SELECT domain_name, record_type, ip_address, 'ZDNS', 'auto' FROM zdns_domain_map "
            "WHERE domain_name NOT LIKE '%.in-addr.arpa'"
        )).rowcount
        # 1a. 回填存量域名的空 claim_status → 'auto'（历史数据迁移）
        db.execute(text(
            "UPDATE domain_inventory SET claim_status='auto' WHERE (claim_status IS NULL OR claim_status='') AND source='ZDNS'"
        ))
        # 2. 清理脏数据：owner_user_id 为空时清空残留的 owner_name
        db.execute(text(
            "UPDATE domain_inventory SET owner_name=NULL WHERE owner_user_id IS NULL AND owner_name IS NOT NULL AND owner_name != ''"
        ))
        # 3. 更新 ip_address（ZDNS 扫描可能变化，但保留 owner/department）
        db.execute(text(
            "UPDATE domain_inventory d JOIN zdns_domain_map z ON d.domain_name=z.domain_name "
            "SET d.ip_address=z.ip_address, d.record_type=z.record_type"
        ))
        db.commit()
        # 4. VM 关联：IP→VM→owner→回写 domain_inventory（仅填写空的 owner）
        db.execute(text(
            "UPDATE domain_inventory d JOIN ("
            "SELECT DISTINCT z.domain_name, a.owner_user_id, u.name as owner_name, a.department_id "
            "FROM zdns_domain_map z "
            "JOIN vm_inventory v ON (v.ip_address LIKE CONCAT('%,',z.ip_address) OR v.ip_address LIKE CONCAT(z.ip_address,',%') OR v.ip_address=z.ip_address) "
            "JOIN asset_inventory a ON v.vm_name=a.vm_name "
            "LEFT JOIN users u ON a.owner_user_id=u.id WHERE a.owner_user_id IS NOT NULL"
            ") t ON d.domain_name=t.domain_name AND d.owner_user_id IS NULL "
            "SET d.owner_user_id=t.owner_user_id, d.owner_name=t.owner_name, d.department_id=t.department_id, d.vm_name='', d.source_type='vm'"
        )).rowcount
        db.commit()
        # 5. IS 关联：IS.domain→ZDNS→回写 domain_inventory（填写空的 owner 和 dept）
        import re
        is_rows = db.query(InfoSystem).filter(
            InfoSystem.domain.isnot(None), InfoSystem.domain != "",
        ).all()
        for s in is_rows:
            for raw in [x.strip() for x in s.domain.split(",") if x.strip()]:
                dom = raw.lower()
                for p in ("https://", "http://"):
                    if dom.startswith(p): dom = dom[len(p):]
                dom = dom.split("/")[0].split(":")[0]
                if not dom: continue
                db.execute(text(
                    "UPDATE domain_inventory SET "
                    "owner_name=COALESCE(NULLIF(owner_name,''),:o), "
                    "department_id=COALESCE(department_id,:d), "
                    "vm_name=COALESCE(NULLIF(vm_name,''),:v), "
                    "source_type=COALESCE(NULLIF(source_type,''),'is') "
                    "WHERE domain_name=:dn AND (owner_user_id IS NULL OR department_id IS NULL)"
                ), {"o": s.manager_name or "", "d": s.dept_id, "v": s.system_name, "dn": dom})
        db.commit()
        # 6. 清理域名：不在 ZDNS 中的旧域名
        db.execute(text(
            "DELETE FROM domain_inventory WHERE source='ZDNS' AND domain_name NOT IN (SELECT domain_name FROM zdns_domain_map)"
        ))
        db.commit()
        di_count = db.execute(text("SELECT COUNT(*) FROM domain_inventory")).scalar() or 0
    except Exception:
        pass
    if di_count:
        msg_parts.append(f"域名清单同步 {di_count} 条")
    msg_parts.append(f"共 {ai_after} 个（{unlinked} 个未关联）")

    # 标记扫描日志成功
    now_end = dt.now(tz8).replace(tzinfo=None)
    sl.status = SST.success
    sl.hosts_found = new_count + domain_count + is_synced + is_manager_synced
    sl.completed_at = now_end
    sl.duration_seconds = round((now_end - now_start).total_seconds(), 1)
    db.commit()

    return {
        "message": "，".join(msg_parts),
        "new": new_count, "stale": 0, "vm_stale": 0,
        "domain_claimed": domain_count, "is_synced": is_synced,
        "is_manager_synced": is_manager_synced,
        "di_count": di_count,
        "total": ai_after, "unlinked": unlinked,
    }


@router.post("/batch-delete")
def batch_delete_vms(body: dict, db: Session = Depends(get_db), _=Depends(require_admin)):
    """管理员手动删除已从 vCenter 删除的虚拟机记录（同时删除其资产管理记录）。"""
    raw_ids = body.get("ids", [])
    id_list = sorted({int(i) for i in raw_ids if str(i).isdigit()})
    if not id_list:
        raise HTTPException(400, "请选择虚拟机")
    rows = db.execute(
        text("SELECT id, vm_name, source_status FROM vm_inventory WHERE id IN :ids")
        .bindparams(bindparam("ids", expanding=True)),
        {"ids": id_list},
    ).fetchall()
    if not rows:
        raise HTTPException(404, "虚拟机不存在")
    deletable = [r for r in rows if (r.source_status or "active") == "deleted_in_vcenter"]
    skipped = len(rows) - len(deletable)
    if not deletable:
        raise HTTPException(400, "仅允许手动删除已从 vCenter 删除的虚拟机")
    names = sorted({r.vm_name for r in deletable if r.vm_name})
    del_ids = [r.id for r in deletable]
    if names:
        db.execute(
            text("DELETE FROM asset_inventory WHERE vm_name IN :names")
            .bindparams(bindparam("names", expanding=True)),
            {"names": names},
        )
    db.execute(
        text("DELETE FROM vm_inventory WHERE id IN :ids")
        .bindparams(bindparam("ids", expanding=True)),
        {"ids": del_ids},
    )
    db.commit()
    suffix = f"，跳过 {skipped} 个正常状态的虚拟机" if skipped else ""
    return {"message": f"已删除 {len(deletable)} 个已从 vCenter 删除的虚拟机记录{suffix}",
            "deleted": len(deletable), "skipped": skipped}


@router.post("/batch-cancel")
def batch_cancel(body: dict, db: Session = Depends(get_db), user=Depends(get_current_user)):
    """批量申请注销（本人认领的记录可申请）。"""
    ids = body.get("ids", [])
    typ = body.get("type", "")
    if not ids: raise HTTPException(400, "请选择记录")
    count = 0
    if typ == "vm":
        # 本人认领或处于当前账号数据范围内的虚拟机可申请注销
        id_tuple = tuple(int(i) for i in ids if str(i).isdigit())
        if not id_tuple:
            raise HTTPException(400, "无效的ID列表")
        rows = db.execute(
            text(
                "SELECT v.id, v.vm_name, a.owner_user_id, a.department_id "
                "FROM vm_inventory v LEFT JOIN asset_inventory a ON v.vm_name=a.vm_name "
                "WHERE v.id IN :ids"
            ).bindparams(bindparam("ids", expanding=True)),
            {"ids": list(id_tuple)},
        ).fetchall()
        allowed_names = [
            r.vm_name for r in rows
            if can_manage_scoped_asset(db, user, r.department_id, r.owner_user_id, "assets", "my_vms")
        ]
        if allowed_names:
            db.execute(
                text("UPDATE vm_inventory SET claim_status='申请注销' WHERE vm_name IN :names")
                .bindparams(bindparam("names", expanding=True)),
                {"names": allowed_names},
            )
            # 同步更新 asset_inventory（VM 清单展示的是 asset_inventory.claim_status）
            db.execute(
                text("UPDATE asset_inventory SET claim_status='申请注销' WHERE vm_name IN :names")
                .bindparams(bindparam("names", expanding=True)),
                {"names": allowed_names},
            )
            count = len(allowed_names)
        if count == 0:
            raise HTTPException(400, "没有符合条件的虚拟机可申请注销（需为本人认领或处于数据范围内）")
    elif typ == "domain":
        # 域名：直接操作 domain_inventory，本人认领的才能申请注销
        is_admin = _is_admin_user(user)
        not_found = 0
        not_owned = 0
        for domain_name in ids:
            if not domain_name or not domain_name.strip(): continue
            name = domain_name.strip()
            row = db.execute(text(
                "SELECT owner_user_id, claim_status FROM domain_inventory WHERE domain_name=:n"
            ), {"n": name}).fetchone()
            if not row:
                not_found += 1
                continue
            if not is_admin and (row.owner_user_id is None or row.owner_user_id != user.id):
                not_owned += 1
                continue
            db.execute(text(
                "UPDATE domain_inventory SET claim_status='申请注销' WHERE domain_name=:n"
            ), {"n": name})
            count += 1
        db.commit()
        if not count:
            reasons = []
            if not_found: reasons.append(f"{not_found} 个域名未在域名库中找到")
            if not_owned: reasons.append(f"{not_owned} 个域名不是您认领的")
            detail = "；".join(reasons) if reasons else "没有符合条件的域名"
            raise HTTPException(400, f"申请注销失败：{detail}")
        return {"message": f"已申请注销 {count} 条"}
    elif typ == "info_system":
        user_gh = str(user.gh or user.id)
        for rid in ids:
            sid = int(rid) if str(rid).isdigit() else None
            if not sid: continue
            from app.models.info_system import InfoSystem
            s = db.query(InfoSystem).get(sid)
            if s and (str(s.manager_gh or '') == user_gh or s.created_by == user.id or _is_admin_user(user)):
                s.fill_type = "申请注销"
                count += 1
    else:
        raise HTTPException(400, "不支持的类型")
    db.commit()
    return {"message": f"已申请注销 {count} 条"}


@router.post("/domain-assign")
def assign_domains_api(body: dict, db: Session = Depends(get_db), _=Depends(require_admin_or_dept)):
    """管理员/部门管理员指领域名 — 直接写物理认领字段。"""
    names = body.get("domain_names", [])
    dept_id = body.get("department_id")
    user_id = body.get("user_id")
    user_name = body.get("user_name", "")
    if not names: raise HTTPException(400, "请选择域名")
    count = 0
    for name in names:
        db.execute(text("UPDATE domain_inventory SET owner_user_id=:u,department_id=:d,owner_name=:o WHERE domain_name=:n"),
                   {"u": user_id, "d": dept_id, "o": user_name or "", "n": name})
        db.execute(text("UPDATE zdns_domain_map SET owner_user_id=:u,department_id=:d,owner_name=:o WHERE domain_name=:n"),
                   {"u": user_id, "d": dept_id, "o": user_name or "", "n": name})
        count += 1
    db.commit()
    return {"message": f"成功指派 {count} 个域名", "count": count}


@router.post("/domain-claim")
def claim_domains_api(body: dict, db: Session = Depends(get_db), user=Depends(get_current_user)):
    """认领域名 — 非管理员只能认领无主域名。使用 INSERT ON DUPLICATE KEY 确保域名存在。"""
    names = body.get("domain_names", [])
    if not names: raise HTTPException(400, "请选择域名")
    is_admin = _is_admin_user(user)
    dept_id = getattr(user, 'department_id', None)
    owner_name = user.name or user.username or ""
    count = 0
    skipped = 0
    notfound = 0
    for name in names:
        if not name or not name.strip(): continue
        n = name.strip()
        # 从 zdns_domain_map 获取域名信息（IP、记录类型等）
        zdns = db.execute(text(
            "SELECT domain_name, ip_address, record_type FROM zdns_domain_map WHERE domain_name=:n LIMIT 1"
        ), {"n": n}).fetchone()
        # 检查域名是否已被他人认领
        exist = db.execute(text(
            "SELECT owner_user_id FROM domain_inventory WHERE domain_name=:n AND owner_user_id IS NOT NULL"
        ), {"n": n}).fetchone()
        if exist and not is_admin and exist.owner_user_id != user.id:
            skipped += 1
            continue
        # 使用 INSERT ... ON DUPLICATE KEY UPDATE 确保域名记录存在
        ip = zdns.ip_address if zdns else ""
        rtype = zdns.record_type if zdns else ""
        db.execute(text(
            "INSERT INTO domain_inventory (domain_name, record_type, ip_address, source, owner_user_id, department_id, owner_name, claim_status) "
            "VALUES (:n, :r, :ip, 'ZDNS', :u, :d, :o, 'manual') "
            "ON DUPLICATE KEY UPDATE owner_user_id=:u2, department_id=:d2, owner_name=:o2, claim_status='manual', updated_at=NOW()"
        ), {"n": n, "r": rtype, "ip": ip, "u": user.id, "d": dept_id, "o": owner_name, "u2": user.id, "d2": dept_id, "o2": owner_name})
        # 同步更新 zdns_domain_map
        db.execute(text("UPDATE zdns_domain_map SET owner_user_id=:u,department_id=:d,owner_name=:o WHERE domain_name=:n"),
                   {"u": user.id, "d": dept_id, "o": owner_name, "n": n})
        count += 1
    db.commit()
    if skipped and not count:
        raise HTTPException(403, f"操作失败：{skipped} 个域名已被他人认领，您无权覆盖")
    suffix = f"，{skipped} 个已被他人认领已跳过" if skipped else ""
    notfound_msg = f"，{notfound} 个域名未在 ZDNS 中找到" if notfound else ""
    return {"message": f"成功认领 {count} 个域名{suffix}{notfound_msg}", "count": count, "skipped": skipped}


@router.post("/domain-revoke")
def revoke_domains_api(body: dict, db: Session = Depends(get_db), user=Depends(get_current_user)):
    """撤销域名认领 — 非管理员只能撤销自己认领的域名。"""
    names = body.get("domain_names", [])
    if not names: raise HTTPException(400, "请选择域名")
    is_admin = _is_admin_user(user)
    count = 0
    skipped = 0
    for name in names:
        row = db.execute(text("SELECT owner_user_id FROM domain_inventory WHERE domain_name=:n"), {"n": name}).fetchone()
        if not row: continue
        if row.owner_user_id != user.id and not is_admin:
            skipped += 1
            continue
        db.execute(text("UPDATE domain_inventory SET owner_user_id=NULL,department_id=NULL,owner_name=NULL,claim_status='unlinked' WHERE domain_name=:n"), {"n": name})
        db.execute(text("UPDATE zdns_domain_map SET owner_user_id=NULL,department_id=NULL,owner_name=NULL WHERE domain_name=:n"), {"n": name})
        count += 1
    db.commit()
    if skipped and not count:
        raise HTTPException(403, f"操作失败：{skipped} 个域名不是您认领的，无权撤销")
    suffix = f"，{skipped} 个非本人认领已跳过" if skipped else ""
    return {"message": f"成功撤销 {count} 个域名认领{suffix}", "count": count, "skipped": skipped}


@router.post("/batch-uncancel")
def batch_uncancel(body: dict, db: Session = Depends(get_db), user=Depends(get_current_user)):
    """批量撤销注销（恢复为手动状态）。"""
    ids = body.get("ids", [])
    typ = body.get("type", "")
    if not ids: raise HTTPException(400, "请选择记录")
    count = 0
    if typ == "vm":
        id_tuple = tuple(int(i) for i in ids if str(i).isdigit())
        if not id_tuple: raise HTTPException(400, "无效的ID列表")
        rows = db.execute(
            text(
                "SELECT v.id, v.vm_name, v.claim_status AS vclaim, a.claim_status AS aclaim, "
                "a.owner_user_id, a.department_id "
                "FROM vm_inventory v LEFT JOIN asset_inventory a ON v.vm_name=a.vm_name "
                "WHERE v.id IN :ids"
            ).bindparams(bindparam("ids", expanding=True)),
            {"ids": list(id_tuple)},
        ).fetchall()
        allowed_names = [
            r.vm_name for r in rows
            if (r.vclaim == "申请注销" or r.aclaim == "申请注销")
            and can_manage_scoped_asset(db, user, r.department_id, r.owner_user_id, "assets", "my_vms")
        ]
        if allowed_names:
            db.execute(
                text("UPDATE vm_inventory SET claim_status='manual' WHERE vm_name IN :names")
                .bindparams(bindparam("names", expanding=True)),
                {"names": allowed_names},
            )
            db.execute(
                text("UPDATE asset_inventory SET claim_status='manual' WHERE vm_name IN :names")
                .bindparams(bindparam("names", expanding=True)),
                {"names": allowed_names},
            )
            count = len(allowed_names)
    elif typ == "domain":
        # 域名：直接操作 domain_inventory，状态为"申请注销"且是本人认领的才能恢复
        is_admin = _is_admin_user(user)
        not_found = 0
        not_canceled = 0
        not_owned = 0
        for domain_name in ids:
            if not domain_name or not domain_name.strip(): continue
            name = domain_name.strip()
            row = db.execute(text(
                "SELECT owner_user_id, claim_status FROM domain_inventory WHERE domain_name=:n"
            ), {"n": name}).fetchone()
            if not row:
                not_found += 1
                continue
            if row.claim_status != '申请注销':
                not_canceled += 1
                continue
            if not is_admin and (row.owner_user_id is None or row.owner_user_id != user.id):
                not_owned += 1
                continue
            db.execute(text(
                "UPDATE domain_inventory SET claim_status='manual' WHERE domain_name=:n"
            ), {"n": name})
            count += 1
        db.commit()
        if not count:
            reasons = []
            if not_found: reasons.append(f"{not_found} 个域名未找到")
            if not_canceled: reasons.append(f'{not_canceled} 个域名状态不是“申请注销”')
            if not_owned: reasons.append(f"{not_owned} 个域名不是您认领的")
            detail = "；".join(reasons) if reasons else "没有符合条件的域名"
            raise HTTPException(400, f"撤销注销失败：{detail}")
        return {"message": f"已撤销注销 {count} 条"}
    elif typ == "info_system":
        user_gh = str(user.gh or user.id)
        for rid in ids:
            sid = int(rid) if str(rid).isdigit() else None
            if not sid: continue
            from app.models.info_system import InfoSystem
            s = db.query(InfoSystem).get(sid)
            if s and s.fill_type == '申请注销' and (str(s.manager_gh or '') == user_gh or _is_admin_user(user)):
                s.fill_type = '手动'
                count += 1
    else:
        raise HTTPException(400, "不支持的类型")
    db.commit()
    return {"message": f"已撤销注销 {count} 条"}


@router.get("/tree")
def get_asset_tree(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """资产总览部门树：V/D/S 统计与点击部门节点后的列表接口保持同一范围与归属口径。"""
    from collections import defaultdict
    from app.models.info_system import InfoSystem

    scope = get_data_scope(db, current_user, "assets") or "self"
    visible = _get_visible_dept_ids(db, current_user)
    visible_set = set(visible) if visible is not None else None
    uid = current_user.id
    gh_me = str(current_user.gh or current_user.id)

    depts = db.execute(text("SELECT id, dwmc, dwjc, dwbm, lsdwh, pxh FROM departments")).fetchall()
    dept_ids = {d.id for d in depts}
    dept_by_code = {d.dwbm: d for d in depts if d.dwbm}
    parent_map = {}
    for d in depts:
        if d.lsdwh and d.lsdwh in dept_by_code:
            parent_map[d.id] = dept_by_code[d.lsdwh].id
    chain_cache: dict[int, list[int]] = {}

    def dept_chain(did):
        if did in chain_cache:
            return chain_cache[did]
        res, seen, cur = [], set(), did
        while cur is not None and cur not in seen:
            seen.add(cur)
            res.append(cur)
            cur = parent_map.get(cur)
        chain_cache[did] = res
        return res

    def add_dept_nodes(nodes: set, did):
        if did is not None and did in dept_ids:
            nodes.update(dept_chain(did))

    def lca_dept(a, b):
        if a is None or b is None or a not in dept_ids or b not in dept_ids:
            return None
        sa = set(dept_chain(a))
        for x in dept_chain(b):
            if x in sa:
                return x
        return None

    # 用户 → 部门 / 工号 → 部门映射
    users = db.query(User.id, User.gh, User.department_id).all()
    uid_dept = {u.id: u.department_id for u in users}
    gh_depts = defaultdict(set)
    for u in users:
        if u.gh:
            gh_depts[str(u.gh)].add(u.department_id)

    # ═══════════ 虚拟机统计（对齐 get_dept_vms） ═══════════
    vm_node_counts = defaultdict(int)
    unlinked_vms = 0
    linked_vm_names = set()
    if scope == "self":
        linked_vm_names = {
            r[0] for r in db.execute(text(
                "SELECT l.asset_key FROM system_asset_links l "
                "JOIN info_systems s ON s.id = l.info_system_id "
                "WHERE l.asset_type='vm' AND s.manager_gh = :gh"
            ), {"gh": gh_me}).fetchall() if r[0]
        }
    vm_rows = db.execute(text(
        "SELECT v.vm_name, v.ip_address, v.department_id AS vdept, v.claim_status AS vclaim, "
        "a.id AS aid, a.department_id AS adept, a.claim_status AS aclaim, "
        "a.owner_user_id AS owner_id, u.department_id AS udept "
        "FROM vm_inventory v "
        "LEFT JOIN asset_inventory a ON v.vm_name = a.vm_name "
        "LEFT JOIN users u ON a.owner_user_id = u.id"
    )).fetchall()
    for r in vm_rows:
        unlinked = (r.aid is None) or ((r.aclaim or "") == "unlinked")
        if scope == "all":
            nodes = set()
            add_dept_nodes(nodes, r.adept)
            for n in nodes:
                vm_node_counts[n] += 1
            if unlinked:
                unlinked_vms += 1
            continue
        if scope == "self":
            eligible = (r.owner_id == uid) or (r.owner_id is None) or (r.vm_name in linked_vm_names)
            if not eligible:
                continue
            nodes = set()
            if r.adept in visible_set:
                add_dept_nodes(nodes, r.adept)
            elif r.adept and (r.udept in visible_set):
                add_dept_nodes(nodes, lca_dept(r.adept, r.udept))
            for n in nodes:
                vm_node_counts[n] += 1
            if unlinked and (
                (r.adept in visible_set) or (r.udept in visible_set)
                or (r.adept is None and r.udept is None)
            ):
                unlinked_vms += 1
            continue
        # 本部门 / 本单位
        nodes = set()
        if r.adept in visible_set:
            add_dept_nodes(nodes, r.adept)
        if r.udept in visible_set:
            add_dept_nodes(nodes, r.udept)
        for n in nodes:
            vm_node_counts[n] += 1
        if unlinked and (
            (r.adept in visible_set) or (r.udept in visible_set)
            or (r.adept is None and r.udept is None)
        ):
            unlinked_vms += 1

    # ═══════════ 信息系统统计（对齐 get_dept_systems） ═══════════
    sys_node_counts = defaultdict(int)
    unlinked_systems = 0
    sys_rows = db.query(
        InfoSystem.id, InfoSystem.dept_id, InfoSystem.manager_gh,
        InfoSystem.created_by, InfoSystem.claimed_by,
    ).all()
    for s in sys_rows:
        mgr = str(s.manager_gh or "").strip()
        attr = set()
        if s.dept_id and s.dept_id in dept_ids:
            attr.add(s.dept_id)
        if mgr:
            attr.update(d for d in gh_depts.get(mgr, set()) if d in dept_ids)
        else:
            for u in (s.created_by, s.claimed_by):
                d = uid_dept.get(u)
                if d in dept_ids:
                    attr.add(d)
        eligible_self = (mgr == gh_me) or (not mgr) or (s.created_by == uid) or (s.claimed_by == uid)
        if s.dept_id is None or s.dept_id == 0:
            if scope != "self" or eligible_self:
                unlinked_systems += 1
        if scope == "self" and not eligible_self:
            continue
        nodes = set()
        for d in attr:
            if scope == "all" or d in visible_set:
                add_dept_nodes(nodes, d)
        for n in nodes:
            sys_node_counts[n] += 1

    # ═══════════ 域名统计（对齐 get_dept_domains） ═══════════
    domain_node_counts = defaultdict(int)
    domain_nodes = defaultdict(set)
    unlinked_domains = 0

    # 自建系统的域名集合（仅 scope=self 的最终过滤使用）
    my_domain_names = set()
    if scope == "self":
        for _sys in db.query(InfoSystem.domain).filter(InfoSystem.manager_gh == gh_me).all():
            for _tok in (_sys.domain or "").replace(";", ",").replace("，", ",").replace(" ", ",").split(","):
                _d = _tok.strip().lower()
                for _p in ("https://", "http://"):
                    if _d.startswith(_p):
                        _d = _d[len(_p):]
                _d = _d.split("/")[0].split(":")[0]
                if _d:
                    my_domain_names.add(_d)
        for (key,) in db.execute(text(
            "SELECT l.asset_key FROM system_asset_links l "
            "JOIN info_systems s ON s.id = l.info_system_id "
            "WHERE l.asset_type='domain' AND s.manager_gh = :gh"
        ), {"gh": gh_me}).fetchall():
            if key:
                my_domain_names.add(str(key).strip().lower())

    di_rows = db.execute(text(
        "SELECT domain_name, ip_address, owner_user_id, department_id FROM domain_inventory"
    )).fetchall()
    di_by_lname = {}
    for r in di_rows:
        name = (r.domain_name or "").strip()
        if _should_skip_domain(name):
            continue
        di_by_lname[name.lower()] = r
    di_names = set(di_by_lname.keys())

    def domain_visible_for_self(lname: str, di) -> bool:
        if scope != "self":
            return True
        if di.owner_user_id is None or di.owner_user_id == uid:
            return True
        return lname in my_domain_names

    # 域名-虚拟机路径：VM 的资产部门 / 负责人部门 / vm_inventory 部门任意一个在 effective_depts
    vm_rows_dom = db.execute(text(
        "SELECT v.vm_name, v.ip_address, v.department_id AS vdept, "
        "a.department_id AS adept, u.department_id AS udept, v.claim_status AS vclaim "
        "FROM vm_inventory v "
        "LEFT JOIN asset_inventory a ON v.vm_name = a.vm_name "
        "LEFT JOIN users u ON a.owner_user_id = u.id"
    )).fetchall()
    vm_ip_attr = defaultdict(set)
    linked_ips = set()
    for r in vm_rows_dom:
        raw = {r.vdept, r.adept, r.udept}
        raw.discard(None)
        raw = {d for d in raw if d in dept_ids}
        if visible_set is not None:
            raw = raw & visible_set
        if raw:
            for ip in (r.ip_address or "").split(","):
                ip = ip.strip()
                if ip:
                    vm_ip_attr[ip].update(raw)
        # 未关联域名逻辑使用 vm_inventory.department_id / claim_status
        if visible_set is None:
            if r.vdept is not None and (r.vclaim or "") != "unlinked":
                for ip in (r.ip_address or "").split(","):
                    if ip.strip():
                        linked_ips.add(ip.strip())
        elif r.vdept in visible_set and (r.vclaim or "") != "unlinked":
            for ip in (r.ip_address or "").split(","):
                if ip.strip():
                    linked_ips.add(ip.strip())

    # 物理表域名路径（B2）+ VM IP 关联路径（A）
    for lname, di in di_by_lname.items():
        if not domain_visible_for_self(lname, di):
            continue
        nodes = domain_nodes[lname]
        ip = (di.ip_address or "").strip()
        if ip and ip in vm_ip_attr:
            for d in vm_ip_attr[ip]:
                add_dept_nodes(nodes, d)
        raw = set()
        if di.department_id in dept_ids:
            raw.add(di.department_id)
        od = uid_dept.get(di.owner_user_id)
        if od in dept_ids:
            raw.add(od)
        if visible_set is not None:
            raw = raw & visible_set
        for d in raw:
            add_dept_nodes(nodes, d)

    # 信息系统域名路径（B3）：需系统在范围内，且系统部门位于所选节点子树（或系统无部门）
    for s in db.query(
        InfoSystem.dept_id, InfoSystem.domain, InfoSystem.manager_gh,
        InfoSystem.created_by, InfoSystem.claimed_by,
    ).filter(InfoSystem.domain.isnot(None), InfoSystem.domain != "").all():
        sd = s.dept_id if (s.dept_id and s.dept_id in dept_ids) else None
        if s.dept_id and not sd:
            continue
        # 信息系统归属规则：已指定管理员按管理员所属部门；管理员为空才按创建人/认领人归属
        sys_attrs = set()
        if sd:
            sys_attrs.add(sd)
        mgr = str(s.manager_gh or "").strip()
        if mgr:
            sys_attrs.update(d for d in gh_depts.get(mgr, set()) if d in dept_ids)
        else:
            for u in (s.created_by, s.claimed_by):
                d = uid_dept.get(u)
                if d in dept_ids:
                    sys_attrs.add(d)
        if visible_set is not None:
            sys_attrs = sys_attrs & visible_set
        if not sys_attrs:
            continue
        for tok in [x.strip() for x in (s.domain or "").split(",") if x.strip()]:
            x = tok.lower()
            for pfx in ("https://", "http://"):
                if x.startswith(pfx):
                    x = x[len(pfx):]
            x = x.split("/")[0].split(":")[0]
            if not x or x not in di_names:
                continue
            di = di_by_lname[x]
            if not domain_visible_for_self(x, di):
                continue
            nodes = domain_nodes[x]
            for od in sys_attrs:
                if sd:
                    lnode = lca_dept(sd, od)
                    if lnode:
                        add_dept_nodes(nodes, lnode)
                else:
                    add_dept_nodes(nodes, od)

    for lname, nodes in domain_nodes.items():
        for n in nodes:
            domain_node_counts[n] += 1

    # 未关联域名（对齐 get_dept_domains dept_id=0）
    unlinked_domain_set = set()
    for lname, di in di_by_lname.items():
        if (not di.owner_user_id) and (not di.department_id):
            if (di.ip_address or "").strip() not in linked_ips:
                unlinked_domain_set.add(lname)
    # 补充无管理员信息系统的域名（仅当域名在物理表中且无归属）
    for s in db.query(InfoSystem.domain, InfoSystem.manager_name).filter(
        InfoSystem.domain.isnot(None), InfoSystem.domain != "",
    ).all():
        if s.manager_name and s.manager_name.strip():
            continue
        for tok in (s.domain or "").split(","):
            x = tok.strip().lower()
            for pfx in ("https://", "http://"):
                if x.startswith(pfx):
                    x = x[len(pfx):]
            x = x.split("/")[0].split(":")[0]
            if not x:
                continue
            zdns = di_by_lname.get(x)
            if not zdns:
                continue
            if zdns.owner_user_id or zdns.department_id:
                continue
            unlinked_domain_set.add(x)
    unlinked_domains = len(unlinked_domain_set)

    # ═══════════ 构建部门树（节点计数已包含子树，不再重复累加） ═══════════
    children_by_parent = defaultdict(list)
    for d in depts:
        key = d.lsdwh if d.lsdwh else "__root__"
        children_by_parent[key].append(d)

    def make_node(d):
        vc = vm_node_counts.get(d.id, 0)
        dc = domain_node_counts.get(d.id, 0)
        sc = sys_node_counts.get(d.id, 0)
        kids = [make_node(c) for c in children_by_parent.get(d.dwbm, [])]
        return {"id": d.id, "label": d.dwjc or d.dwmc or d.dwbm, "full_name": d.dwmc,
                "vm_count": vc, "domain_count": dc, "system_count": sc,
                "count": vc + dc + sc, "children": kids}

    roots = [make_node(d) for d in children_by_parent.get("__root__", [])]
    roots.sort(key=lambda n: n["label"])
    roots.append({"id": -1, "label": "未关联资产",
                  "vm_count": unlinked_vms, "domain_count": unlinked_domains, "system_count": unlinked_systems,
                  "count": unlinked_vms + unlinked_domains + unlinked_systems, "children": []})

    # 非管理员只显示本处级单位子树（含祖先节点）
    if visible is not None:
        extended = set(visible)
        for did in list(visible):
            d = next((x for x in depts if x.id == did), None)
            while d and d.lsdwh and d.lsdwh in dept_by_code:
                parent = dept_by_code[d.lsdwh]
                extended.add(parent.id)
                d = parent

        def filter_tree(nodes):
            result = []
            for n in nodes:
                if n["id"] == -1 or n["id"] in extended:
                    if n.get("children"):
                        n["children"] = filter_tree(n["children"])
                    result.append(n)
            return result
        roots = filter_tree(roots)
    return {"nodes": roots}


def _enrich_vms(db: Session, vm_rows: list) -> list[dict]:
    """增强 VM 数据：椒图 OS、F5 公网IP/域名、交换机 MAC→IP。"""
    if not vm_rows:
        return []

    # 收集 IPv4
    vm_ips = set()
    for r in vm_rows:
        for ip in (r.ip_address or "").split(","):
            ip = ip.strip()
            if ip and ":" not in ip:
                vm_ips.add(ip)

    # 椒图 OS 映射（统一规则：椒图优先，其次虚拟化采集 OS）
    qax_os = load_qax_os_map(db)

    # F5 映射
    f5_data = {}
    try:
        rows = db.execute(text(
            "SELECT member_ip, vs_ip, domain_name FROM f5_application_map WHERE member_ip IS NOT NULL AND member_ip != ''"
        )).fetchall()
        for r in rows:
            key = r.member_ip.strip() if r.member_ip else ""
            if key and key not in f5_data:
                f5_data[key] = []
            if key:
                f5_data[key].append({"public_ip": r.vs_ip, "domain": r.domain_name})
    except Exception:
        pass

    # 交换机 MAC→IP + IP 子网统计
    switch_mac_ips = {}  # mac → list of IPs
    subnet_counts = {}   # /24 subnet → count
    try:
        rows = db.execute(text(
            "SELECT mac_address, ip_address FROM scan_results WHERE mac_address IS NOT NULL AND mac_address != ''"
        )).fetchall()
        for r in rows:
            ip = (r.ip_address or "").strip()
            if not ip or ":" in ip:
                continue
            subnet = ".".join(ip.split(".")[:3])
            subnet_counts[subnet] = subnet_counts.get(subnet, 0) + 1
            for mac in (r.mac_address or "").split(","):
                mac = mac.strip().lower()
                if mac:
                    switch_mac_ips.setdefault(mac, []).append(ip)
    except Exception:
        pass

    # 按 IP 数量最多的子网排序（用于选择最佳 IP）
    best_subnets = sorted(subnet_counts.items(), key=lambda x: -x[1])

    # 椒图安全关联（IP 匹配）
    qax_ips = set()
    try:
        qax_rows = db.execute(text("SELECT DISTINCT ipv4 FROM qax_servers WHERE ipv4 IS NOT NULL AND ipv4 != ''")).fetchall()
        qax_ips = {r.ipv4.strip() for r in qax_rows}
    except Exception:
        pass

    # 鼎甲备份关联（VM 名称匹配）
    dj_backup_info = {}
    try:
        dj_rows = db.execute(text("SELECT vm_name, last_run_time FROM dingjia_backup_records WHERE vm_name IS NOT NULL AND vm_name != ''")).fetchall()
        for r in dj_rows:
            name = r.vm_name
            if name not in dj_backup_info or (r.last_run_time and (not dj_backup_info[name] or r.last_run_time > dj_backup_info[name])):
                dj_backup_info[name] = r.last_run_time
    except Exception:
        pass

    # 组装
    items = []
    for r in vm_rows:
        vm_ips_r = [ip.strip() for ip in (r.ip_address or "").split(",") if ip.strip()]
        vm_macs = [mac.strip().lower() for mac in (r.mac_address or "").split(",") if mac.strip()]

        # IP 增强：如果 VM 的 IP 为空，从 MAC 查交换机 IP
        if not vm_ips_r:
            for mac in vm_macs:
                if mac in switch_mac_ips:
                    vm_ips_r.extend(switch_mac_ips[mac])

        # 选择最佳 IP：优先取数量最多的 /24 子网中的 IP
        best_ip = r.ip_address or ""
        if vm_ips_r:
            best_ip = vm_ips_r[0]  # default first
            for sub, _ in best_subnets:
                matching = [ip for ip in vm_ips_r if ip.startswith(sub + ".")]
                if matching:
                    best_ip = matching[0]
                    break

        os_name = resolve_vm_os(r.ip_address, r.os_name, qax_os)

        # 公网IP/域名：用 VM IP 和 VM 名称匹配
        f5_ips, f5_doms = set(), set()
        for ip in vm_ips_r:
            if ip in f5_data:
                for e in f5_data[ip]:
                    if e["public_ip"]: f5_ips.add(e["public_ip"])
                    if e["domain"]: f5_doms.add(e["domain"])
        # 也用 VM 名称去 F5 数据中匹配
        vm_name_lower = (r.vm_name or "").lower()
        for key, entries in f5_data.items():
            for e in entries:
                if e.get("domain") and vm_name_lower in (e["domain"] or "").lower():
                    f5_doms.add(e["domain"])
                    if e.get("public_ip"):
                        f5_ips.add(e["public_ip"])

        sw_ips = set()
        for mac in vm_macs:
            if mac in switch_mac_ips:
                sw_ips.update(switch_mac_ips[mac])

        items.append({
            "id": r.id, "vm_name": r.vm_name,
            "ip_address": best_ip, "mac_address": r.mac_address,
            "vm_folder": r.vm_folder, "os_name": os_name,
            "power_state": r.power_state,
            "cpu_count": r.cpu_count, "memory_gb": r.memory_gb,
            "provisioned_gb": r.provisioned_gb, "used_gb": r.used_gb,
            "network_name": r.network_name,
            "department_id": r.department_id,
            "department_name": r.dept_name if hasattr(r, "dept_name") else None,
            "owner_user_id": r.owner_user_id,
            "owner_name": r.owner_name if hasattr(r, "owner_name") else None,
            "vcenter_name": r.vcenter_name if hasattr(r, "vcenter_name") and r.vcenter_name else "",
            "resource_pool": r.resource_pool or "",
            "remark": r.remark or "",
            "claim_status": r.claim_status or "unlinked",
            "claimed_at": r.claimed_at.isoformat() if hasattr(r, "claimed_at") and r.claimed_at else None,
            "source_status": getattr(r, "source_status", None) or "active",
            "deleted_in_vcenter_at": r.deleted_in_vcenter_at.isoformat() if hasattr(r, "deleted_in_vcenter_at") and r.deleted_in_vcenter_at else None,
            "last_seen_at": r.last_seen_at.isoformat() if hasattr(r, "last_seen_at") and r.last_seen_at else None,
            "f5_public_ips": ",".join(sorted(f5_ips)) if f5_ips else "",
            "f5_domains": ",".join(sorted(f5_doms)) if f5_doms else "",
            "switch_ips": ",".join(sw_ips) if sw_ips else "",
            "has_qax": any(ip in qax_ips for ip in vm_ips_r) if vm_ips_r else False,
            "has_backup": r.vm_name in dj_backup_info if hasattr(r, "vm_name") else False,
            "last_backup_time": dj_backup_info.get(r.vm_name).isoformat() if dj_backup_info.get(r.vm_name) else None,
            "local_remark": "",
        })
    return items


@router.get("/departments/{dept_id}/vms")
def get_dept_vms(
    dept_id: int,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    search: str = Query("", max_length=128),
    claim_status: str = Query("", max_length=16, description="分组状态"),
    claimed: str = Query("", max_length=8, description="认领状态: yes/no"),
    has_qax: str = Query("", max_length=4, description="安全: yes/no"),
    has_backup: str = Query("", max_length=4, description="备份: yes/no"),
    power_state: str = Query("", max_length=32),
    os_name: str = Query("", max_length=128),
    network_name: str = Query("", max_length=256),
    vm_folder: str = Query("", max_length=256),
    source_status: str = Query("", max_length=24, description="资产状态: active/deleted_in_vcenter"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    visible_depts = _get_visible_dept_ids(db, current_user)
    scope = get_data_scope(db, current_user, "assets") or "self"
    # 数据范围为「本人」时：本人认领 + 关联到本人管理信息系统的数据 + 未认领（认领流程）
    owner_filter = ""
    if scope == "self":
        gh_esc = str(current_user.gh or current_user.id).replace("\\", "\\\\").replace("'", "''")
        linked_vm_sub = (
            "SELECT l.asset_key FROM system_asset_links l JOIN info_systems s ON s.id = l.info_system_id "
            f"WHERE l.asset_type = 'vm' AND s.manager_gh = '{gh_esc}'"
        )
        owner_filter = (
            f"AND (a.owner_user_id = {current_user.id} OR a.owner_user_id IS NULL "
            f"OR v.vm_name IN ({linked_vm_sub}))"
        )
    if dept_id == -2:
        # 全部 VM（管理员视图）
        q = db.execute(text(
            f"SELECT v.*, a.department_id, a.owner_user_id, a.claim_status, a.claimed_by, a.claimed_at, "
            "d.dwmc as dept_name, COALESCE(u.name, u.username) as owner_name, u.department_id as owner_dept_id, "
            "vc.name as vcenter_name FROM vm_inventory v "
            "LEFT JOIN asset_inventory a ON v.vm_name = a.vm_name "
            "LEFT JOIN departments d ON a.department_id = d.id "
            "LEFT JOIN users u ON a.owner_user_id = u.id "
            "LEFT JOIN vcenters vc ON v.vcenter_id = vc.id "
            f"WHERE 1=1 {owner_filter}"
        ))
    elif dept_id == 0:
        q = db.execute(text(
            f"SELECT v.*, a.department_id, a.owner_user_id, a.claim_status, a.claimed_by, a.claimed_at, "
            "d.dwmc as dept_name, COALESCE(u.name, u.username) as owner_name, u.department_id as owner_dept_id, "
            "vc.name as vcenter_name FROM vm_inventory v "
            "LEFT JOIN asset_inventory a ON v.vm_name = a.vm_name "
            "LEFT JOIN departments d ON a.department_id = d.id "
            "LEFT JOIN users u ON a.owner_user_id = u.id "
            "LEFT JOIN vcenters vc ON v.vcenter_id = vc.id "
            f"WHERE (a.id IS NULL OR a.claim_status = 'unlinked') {owner_filter}"
        ))
    else:
        sub_ids = _get_sub_dept_ids(db, dept_id)
        placeholders = ",".join(str(s) for s in sub_ids)
        where_dept = "1=1" if scope in ("dept", "unit") else f"a.department_id IN ({placeholders})"
        q = db.execute(text(
            f"SELECT v.*, a.department_id, a.owner_user_id, a.claim_status, a.claimed_by, a.claimed_at, "
            f"d.dwmc as dept_name, COALESCE(u.name, u.username) as owner_name, u.department_id as owner_dept_id, "
            f"vc.name as vcenter_name FROM vm_inventory v "
            f"LEFT JOIN asset_inventory a ON v.vm_name = a.vm_name "
            f"LEFT JOIN departments d ON a.department_id = d.id "
            f"LEFT JOIN users u ON a.owner_user_id = u.id "
            f"LEFT JOIN vcenters vc ON v.vcenter_id = vc.id "
            f"WHERE {where_dept} {owner_filter}"
        ))

    rows = q.fetchall()

    def _row_in_scope(r):
        return (r.department_id in visible_depts) or (getattr(r, "owner_dept_id", None) in visible_depts)

    if visible_depts is not None:
        if dept_id == 0:
            # 未关联资产：无部门无负责人的数据属于公共待认领池，各数据范围均可查看
            rows = [r for r in rows
                    if _row_in_scope(r) or (r.department_id is None and getattr(r, "owner_dept_id", None) is None)]
        elif dept_id == -2:
            rows = [r for r in rows if _row_in_scope(r)]
        elif scope in ("dept", "unit"):
            # 本部门/本单位：本范围全部用户的数据（按资产部门或负责人所属部门识别）+ 所选组织节点下数据
            requested_ids = set(_get_sub_dept_ids(db, dept_id))
            rows = [r for r in rows
                    if _row_in_scope(r) and (
                        r.department_id in requested_ids or getattr(r, "owner_dept_id", None) in requested_ids
                    )]
        else:
            rows = [r for r in rows if _row_in_scope(r)]
    all_items = _enrich_vms(db, rows)
    # 本地备注（加密存储）：仅虚拟机管理员（认领人本人）和系统管理员可查看
    try:
        from app.services.remark_crypto import decrypt_remark
        remark_rows = db.execute(text(
            "SELECT vm_name, local_remark FROM asset_inventory WHERE local_remark IS NOT NULL AND local_remark != ''"
        )).fetchall()
        remark_map = {r.vm_name: r.local_remark for r in remark_rows}
        is_admin_view = _is_admin_user(current_user)
        visible_cache = {}
        for it in all_items:
            vm_name = it.get("vm_name")
            if vm_name in remark_map and (is_admin_view or it.get("owner_user_id") == current_user.id):
                if vm_name not in visible_cache:
                    visible_cache[vm_name] = decrypt_remark(remark_map[vm_name])
                it["local_remark"] = visible_cache[vm_name]
            else:
                it["local_remark"] = ""
    except Exception:
        for it in all_items:
            it.setdefault("local_remark", "")
    if search:
        kw = search.lower()
        all_items = [it for it in all_items
                     if kw in (it["vm_name"] or "").lower()
                     or kw in (it["ip_address"] or "").lower()
                     or kw in (it["mac_address"] or "").lower()
                     or kw in (it["os_name"] or "").lower()
                     or kw in (it["f5_domains"] or "").lower()
                     or kw in (it.get("owner_name") or "").lower()
                     or kw in (it.get("department_name") or "").lower()]
    if claim_status:
        all_items = [it for it in all_items if (it.get("claim_status") or "unlinked") == claim_status]
    if claimed == "yes":
        all_items = [it for it in all_items if it.get("owner_name")]
    elif claimed == "no":
        all_items = [it for it in all_items if not it.get("owner_name")]
    if has_qax == "yes":
        all_items = [it for it in all_items if it.get("has_qax")]
    elif has_qax == "no":
        all_items = [it for it in all_items if not it.get("has_qax")]
    if has_backup == "yes":
        all_items = [it for it in all_items if it.get("has_backup")]
    elif has_backup == "no":
        all_items = [it for it in all_items if not it.get("has_backup")]
    if power_state:
        all_items = [it for it in all_items if (it["power_state"] or "") == power_state]
    if os_name:
        all_items = [it for it in all_items if os_name.lower() in (it["os_name"] or "").lower()]
    if network_name:
        all_items = [it for it in all_items if network_name.lower() in (it["network_name"] or "").lower()]
    if vm_folder:
        all_items = [it for it in all_items if vm_folder.lower() in (it["vm_folder"] or "").lower()]
    if source_status:
        all_items = [it for it in all_items if (it.get("source_status") or "active") == source_status]

    all_items.sort(key=lambda x: (
        (x.get("resource_pool") or "").lower(),
        (x.get("vm_name") or "").lower(),
        0 if x.get("power_state") == "poweredOn" else 1,
    ))
    total = len(all_items)
    start = (page - 1) * size
    return {"items": all_items[start:start + size], "total": total, "page": page, "size": size}


def _supplement_is_domains(db, results, dept_id):
    """补充信息系统域名到域名清单（从 domain_inventory 物理表读取）。"""
    from app.models.info_system import InfoSystem
    di_all = db.execute(text(
        "SELECT LOWER(domain_name) as d, domain_name, ip_address, record_type, owner_user_id, department_id, owner_name, claim_status FROM domain_inventory"
    )).fetchall()
    di_map = {r.d: r for r in di_all}
    is_systems = db.query(InfoSystem).filter(
        InfoSystem.domain.isnot(None), InfoSystem.domain != "",
    ).all()  # 所有有域名的IS（不要求有manager）
    is_dept_map = {}
    is_dept_ids = {s.dept_id for s in is_systems if s.dept_id}
    if is_dept_ids:
        depts = db.query(Department).filter(Department.id.in_(is_dept_ids)).all()
        is_dept_map = {d.id: d.dwmc for d in depts}
    sub_ids_set = set(_get_sub_dept_ids(db, dept_id)) if dept_id > 0 else None
    seen = {d["domain_name"].lower() for d in results}
    for s in is_systems:
        if sub_ids_set and s.dept_id and s.dept_id not in sub_ids_set:
            continue
        # 未关联资产视图：只显示无管理员的IS域名
        if dept_id == 0 and s.manager_name and s.manager_name.strip():
            continue
        for x in [x.strip() for x in s.domain.split(",") if x.strip()]:
            x = x.lower()
            for p in ("https://", "http://"):
                if x.startswith(p): x = x[len(p):]
            x = x.split("/")[0].split(":")[0]
            if not x or x in seen: continue
            zdns = di_map.get(x)
            if not zdns: continue
            if dept_id == 0 and (zdns.owner_user_id or zdns.department_id): continue
            # 只使用 domain_inventory 的认领字段（认领后由 claim API 写入）
            # 不再回退到 IS 的 manager_name，避免未认领域名显示他人姓名
            owner_name = zdns.owner_name or ""
            owner_user_id = zdns.owner_user_id
            department_id = zdns.department_id or s.dept_id
            results.append({
                "domain_name": zdns.domain_name, "record_type": zdns.record_type,
                "ip_address": zdns.ip_address, "source": "ZDNS",
                "vm_name": s.system_name or "", "vm_id": None,
                "owner_name": owner_name,
                "owner_user_id": owner_user_id,
                "department_id": department_id,
                "dept_name": is_dept_map.get(s.dept_id, ""),
                "source_type": "is",
                "claim_status": zdns.claim_status or "",
            })
            seen.add(x)


@router.get("/departments/{dept_id}/domains")
def get_dept_domains(
    dept_id: int,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    search: str = Query("", max_length=256),
    record_type: str = Query("", max_length=32),
    claimed: str = Query("", max_length=8),
    status: str = Query("", max_length=16, description="填报状态筛选"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    visible = _get_visible_dept_ids(db, current_user)
    scope = get_data_scope(db, current_user, "assets") or "self"
    from app.models.user import User as _U
    if dept_id == 0:
        linked_ips = set()
        if visible is not None:
            # 仅统计可见部门 VM 的 IP
            placeholders = ",".join([str(d) for d in visible])
            linked_rows = db.execute(text(
                f"SELECT ip_address FROM vm_inventory WHERE department_id IN ({placeholders}) AND claim_status != 'unlinked'"
            )).fetchall()
        else:
            linked_rows = db.execute(text(
                "SELECT ip_address FROM vm_inventory WHERE department_id IS NOT NULL AND claim_status != 'unlinked'"
            )).fetchall()
        for r in linked_rows:
            for ip in (r.ip_address or "").split(","):
                ip = ip.strip()
                if ip:
                    linked_ips.add(ip)
        results = _collect_domains(db, linked_ips)
        # 填充物理认领字段到 owner_name
        for d in results:
            if d.get("owner_name") and not d.get("dept_name") and d.get("department_id"):
                dept = db.query(Department).get(d["department_id"])
                if dept: d["dept_name"] = dept.dwmc
        # 补充信息系统域名
        _supplement_is_domains(db, results, dept_id)
    elif dept_id == -2:
        # 全部：与 ZDNS 同步清单保持一致（以 domain_inventory 物理表为主，保留已有认领/标记字段）
        results = _collect_domains(db)
        seen_all = {d["domain_name"].lower() for d in results if d.get("domain_name")}
        # ZDNS 已同步但尚未写入物理表的域名（防止同步延迟导致清单缺失）
        zdns_rows = db.execute(text(
            "SELECT DISTINCT domain_name, record_type, ip_address FROM zdns_domain_map "
            "WHERE domain_name IS NOT NULL AND domain_name != ''"
        )).fetchall()
        for r in zdns_rows:
            name = (r.domain_name or "").strip()
            if _should_skip_domain(name):
                continue
            key = name.lower()
            if key in seen_all:
                continue
            seen_all.add(key)
            results.append({
                "domain_name": name, "record_type": r.record_type or "",
                "ip_address": r.ip_address or "", "source": "ZDNS",
                "vm_name": None, "vm_id": None, "source_type": "",
                "owner_user_id": None, "owner_name": "",
                "department_id": None, "claim_status": "auto",
            })
        # 全量 VM IP → VM 关联（仅补充展示字段，不修改认领数据）
        dept_names = {d.id: d.dwmc for d in db.query(Department).all()}
        vm_rows = db.execute(text(
            "SELECT v.ip_address, v.vm_name, v.id, d.dwmc as dept_name "
            "FROM vm_inventory v LEFT JOIN asset_inventory a ON v.vm_name=a.vm_name "
            "LEFT JOIN departments d ON a.department_id = d.id"
        )).fetchall()
        vm_by_ip = {}
        for r in vm_rows:
            for ip in (r.ip_address or "").split(","):
                ip = ip.strip()
                if ip and ip not in vm_by_ip:
                    vm_by_ip[ip] = (r.vm_name, r.id, r.dept_name or "")
        for d in results:
            if d.get("department_id") and not d.get("dept_name"):
                d["dept_name"] = dept_names.get(d["department_id"], "")
            ip = (d.get("ip_address") or "").strip()
            vi = vm_by_ip.get(ip)
            if vi:
                if not d.get("vm_name"):
                    d["vm_name"] = vi[0]
                if d.get("vm_id") is None:
                    d["vm_id"] = vi[1]
                if not d.get("source_type"):
                    d["source_type"] = "vm"
                if not d.get("dept_name") and vi[2]:
                    d["dept_name"] = vi[2]
        # 补充信息系统域名（与物理表去重）
        _supplement_is_domains(db, results, dept_id)
    else:
        sub_ids = _get_sub_dept_ids(db, dept_id)
        requested_set = set(sub_ids)
        if scope == "all":
            effective_depts = requested_set
        else:
            effective_depts = (visible or set()) & requested_set
        if not effective_depts:
            return {"items": [], "total": 0}
        placeholders = ",".join(str(int(s)) for s in effective_depts)
        vm_rows = db.execute(text(
            f"SELECT v.ip_address, v.vm_name, v.id, COALESCE(u.name, u.username) as owner_name, "
            f"d.dwmc as dept_name FROM vm_inventory v "
            f"LEFT JOIN asset_inventory a ON v.vm_name = a.vm_name "
            f"LEFT JOIN users u ON a.owner_user_id = u.id "
            f"LEFT JOIN departments d ON a.department_id = d.id "
            f"WHERE a.department_id IN ({placeholders}) OR u.department_id IN ({placeholders}) "
            f"OR v.department_id IN ({placeholders})"
        )).fetchall()
        vm_ips = set()
        vm_by_ip = {}
        for r in vm_rows:
            for ip in (r.ip_address or "").split(","):
                ip = ip.strip()
                if ip:
                    vm_ips.add(ip)
                    vm_by_ip[ip] = (r.vm_name, r.id, r.owner_name, r.dept_name)
        all_domains = _collect_domains(db)
        results = []
        matched_domain_ips = set()
        for d in all_domains:
            if d["ip_address"] and d["ip_address"].strip() in vm_ips:
                ip = d["ip_address"].strip()
                vi = vm_by_ip[ip]
                d["vm_name"] = vi[0]
                d["vm_id"] = vi[1]
                # 仅当 domain_inventory 无部门时，从 VM 补充部门名
                # owner_name 只取 domain_inventory 的认领值，不取 VM owner 误导
                if not d.get("department_id"):
                    d["dept_name"] = vi[3] or ""
                d["source_type"] = "vm"
                results.append(d)
                matched_domain_ips.add(ip)

        _supplement_is_domains(db, results, dept_id)

        # 补充物理认领的域名（从 domain_inventory 读取，确保 claim_status 等管理字段完整）
        seen_doms = {d["domain_name"].lower() for d in results}
        phys_rows = db.execute(text(
            f"SELECT di.domain_name, di.record_type, di.ip_address, di.owner_name, di.owner_user_id, "
            f"di.department_id, di.claim_status, d.dwmc as dept_name "
            f"FROM domain_inventory di LEFT JOIN users ou ON di.owner_user_id=ou.id "
            f"LEFT JOIN departments d ON di.department_id=d.id "
            f"WHERE (di.department_id IN ({placeholders}) OR ou.department_id IN ({placeholders})) "
            f"AND di.owner_user_id IS NOT NULL AND di.claim_status != 'unlinked'"
        )).fetchall()
        for r in phys_rows:
            key = r.domain_name.lower() if r.domain_name else ""
            if key in seen_doms: continue
            results.append({
                "domain_name": r.domain_name, "record_type": r.record_type,
                "ip_address": r.ip_address, "source": "ZDNS",
                "vm_name": "", "vm_id": None,
                "owner_name": r.owner_name or "",
                "owner_user_id": r.owner_user_id,
                "dept_name": r.dept_name or "",
                "source_type": "phys",
                "claim_status": r.claim_status or "",
            })
            seen_doms.add(key)

        # 补充已归属本部门的域名（domain_inventory.department_id 在本部门范围内，保留已有认领/标记）
        dept_di_rows = db.execute(text(
            f"SELECT di.domain_name, di.record_type, di.ip_address, di.owner_name, di.owner_user_id, "
            f"di.department_id, di.claim_status, di.source_type, di.vm_name, d.dwmc as dept_name "
            f"FROM domain_inventory di LEFT JOIN users ou ON di.owner_user_id=ou.id "
            f"LEFT JOIN departments d ON di.department_id=d.id "
            f"WHERE di.department_id IN ({placeholders}) OR ou.department_id IN ({placeholders})"
        )).fetchall()
        for r in dept_di_rows:
            key = r.domain_name.lower() if r.domain_name else ""
            if not key or key in seen_doms:
                continue
            results.append({
                "domain_name": r.domain_name, "record_type": r.record_type,
                "ip_address": r.ip_address, "source": "ZDNS",
                "vm_name": r.vm_name or "", "vm_id": None,
                "owner_name": r.owner_name or "",
                "owner_user_id": r.owner_user_id,
                "department_id": r.department_id,
                "dept_name": r.dept_name or "",
                "source_type": r.source_type or "dept",
                "claim_status": r.claim_status or "",
            })
            seen_doms.add(key)

        # 按数据范围 + 所选组织节点交集过滤域名归属（部门内用户认领/信息系统/虚拟机关联）
        from app.models.info_system import InfoSystem as _IS2
        from app.models.domain_inventory import DomainInventory
        allowed_names = set()
        for d in all_domains:
            if (d.get("ip_address") or "").strip() in vm_ips:
                allowed_names.add((d.get("domain_name") or "").lower())
        _u_dept = {r[0]: r[1] for r in db.query(_U.id, _U.department_id).all()}
        _gh_dept = {r[1]: r[2] for r in db.query(_U.id, _U.gh, _U.department_id).all() if r[1]}
        for r in db.query(DomainInventory.domain_name, DomainInventory.department_id, DomainInventory.owner_user_id).all():
            if (r.department_id in effective_depts) or (_u_dept.get(r.owner_user_id) in effective_depts):
                allowed_names.add((r.domain_name or "").lower())
        for sr in db.query(_IS2).all():
            _mgr = str(sr.manager_gh or "").strip()
            in_scope = (
                (sr.dept_id in effective_depts)
                or (bool(_mgr) and (_gh_dept.get(_mgr) in effective_depts))
                or (
                    not _mgr and (
                        _u_dept.get(sr.created_by) in effective_depts
                        or _u_dept.get(sr.claimed_by) in effective_depts
                    )
                )
            )
            if not in_scope:
                continue
            for tok in (sr.domain or "").replace(",", " ").replace(";", " ").replace("，", " ").split():
                dom = tok.strip().lower()
                for pfx in ("https://", "http://"):
                    if dom.startswith(pfx):
                        dom = dom[len(pfx):]
                dom = dom.split("/")[0].split(":")[0]
                if dom:
                    allowed_names.add(dom)
        results = [d for d in results if (d.get("domain_name") or "").lower() in allowed_names]

    if search:
        kw = search.lower()
        results = [d for d in results if kw in d["domain_name"].lower() or kw in (d["ip_address"] or "").lower()
                   or kw in (d.get("record_type") or "").lower() or kw in (d.get("owner_name") or "").lower()]
    if record_type:
        results = [d for d in results if (d.get("record_type") or "") == record_type]
    if claimed == "yes":
        results = [d for d in results if d.get("owner_user_id")]
    elif claimed == "no":
        results = [d for d in results if not d.get("owner_user_id")]
    if status:
        results = [d for d in results if (d.get("claim_status") or "") == status]
    # 数据范围为「本人」时只能看到本人认领+未认领；其他范围可见部门/单位/全校数据
    if scope == "self":
        # 本人认领 + 关联到本人管理信息系统的域名 + 未认领
        from app.models.info_system import InfoSystem as _IS
        gh_me = str(current_user.gh or current_user.id)
        my_domains = set()
        for _sys in db.query(_IS).filter(_IS.manager_gh == gh_me).all():
            for _d in (_sys.domain or "").replace(";", ",").replace("，", ",").replace(" ", ",").split(","):
                _d = _d.strip().lower()
                for _p in ("https://", "http://"):
                    if _d.startswith(_p):
                        _d = _d[len(_p):]
                _d = _d.split("/")[0].split(":")[0]
                if _d:
                    my_domains.add(_d)
        _link_rows = db.execute(text(
            "SELECT l.asset_key FROM system_asset_links l JOIN info_systems s ON s.id=l.info_system_id "
            "WHERE l.asset_type='domain' AND s.manager_gh=:gh"
        ), {"gh": gh_me}).fetchall()
        my_domains.update((r[0] or "").strip().lower() for r in _link_rows if r[0])
        results = [d for d in results
                   if (not d.get("owner_user_id")) or d.get("owner_user_id") == current_user.id
                   or (d.get("domain_name") or "").lower() in my_domains]

    results.sort(key=lambda x: (x.get("domain_name") or "").lower())
    total = len(results)
    start = (page - 1) * size
    return {"items": results[start:start + size], "total": total, "page": page, "size": size}


@router.get("/departments/{dept_id}/systems")
def get_dept_systems(
    dept_id: int, page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
    search: str = Query(""), fill_type: str = Query(""), claimed: str = Query(""),
    db: Session = Depends(get_db), current_user=Depends(get_current_user),
):
    """按部门获取信息系统列表。dept_id=0 返回未关联部门的系统。"""
    from app.models.info_system import InfoSystem
    q = db.query(InfoSystem)
    from app.models.user import User as _U
    # 按 RBAC 数据权限（info_systems）过滤：本人 / 本部门 / 本单位 / 全校；
    # 同时识别系统所属部门与管理员/创建人/认领人所属部门，并按所选组织节点取交集
    scope = get_data_scope(db, current_user, "info_systems") or "self"
    uid_str = str(current_user.gh or current_user.id)
    if dept_id == 0:
        q = q.filter((InfoSystem.dept_id == None) | (InfoSystem.dept_id == 0))
        if scope == "self":
            q = q.filter(or_(
                InfoSystem.manager_gh == uid_str,
                InfoSystem.manager_gh == None,
                InfoSystem.manager_gh == "",
                InfoSystem.created_by == current_user.id,
                InfoSystem.claimed_by == current_user.id,
            ))
    else:
        if scope == "all":
            allowed_depts = set(_get_sub_dept_ids(db, dept_id)) if dept_id > 0 else None
        else:
            allowed_depts = get_scope_visible_dept_ids(db, current_user, scope) or set()
            if dept_id > 0:
                allowed_depts = allowed_depts & set(_get_sub_dept_ids(db, dept_id))
        if allowed_depts is not None:
            if not allowed_depts:
                q = q.filter(InfoSystem.id == -1)
            else:
                urows = db.query(_U.gh, _U.id).filter(_U.department_id.in_(list(allowed_depts))).all()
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
        if scope == "self":
            q = q.filter(or_(
                InfoSystem.manager_gh == uid_str,
                InfoSystem.manager_gh == None,
                InfoSystem.manager_gh == "",
                InfoSystem.created_by == current_user.id,
                InfoSystem.claimed_by == current_user.id,
            ))
    if search:
        q = q.filter(
            InfoSystem.system_name.contains(search) |
            InfoSystem.ip_address.contains(search) |
            InfoSystem.domain.contains(search) |
            InfoSystem.manager_name.contains(search) |
            InfoSystem.owner_name.contains(search) |
            InfoSystem.vendor_name.contains(search) |
            InfoSystem.sub_type.contains(search)
        )
    if fill_type:
        q = q.filter(InfoSystem.fill_type == fill_type)
    if claimed == "yes":
        q = q.filter(InfoSystem.manager_gh.isnot(None), InfoSystem.manager_gh != "")
    elif claimed == "no":
        q = q.filter((InfoSystem.manager_gh == None) | (InfoSystem.manager_gh == ""))
    total = q.count()
    items = q.order_by(InfoSystem.system_name).offset((page - 1) * size).limit(size).all()
    # 批量查询部门名称
    dept_ids = {r.dept_id for r in items if r.dept_id}
    dept_map = {}
    if dept_ids:
        depts = db.query(Department).filter(Department.id.in_(dept_ids)).all()
        dept_map = {d.id: d.dwmc for d in depts}
    return {"items": [{
        "id": r.id, "asset_id": r.asset_id, "system_name": r.system_name,
        "system_type": r.system_type, "sub_type": r.sub_type,
        "ip_address": r.ip_address, "domain": r.domain,
        "entry_url": r.entry_url, "org_name": r.org_name,
        "manager_name": r.manager_name, "owner_name": r.owner_name,
        "fill_type": r.fill_type, "url_status": r.url_status,
        "dept_id": r.dept_id, "dept_name": dept_map.get(r.dept_id, ""),
        "djdj_status": r.djdj_status, "djdj_level": r.djdj_level,
        "remark": r.remark,
    } for r in items], "total": total}


@router.get("/search")
def search_assets(
    keyword: str = Query("", max_length=256),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    results = []
    kw = keyword.strip()
    if not kw:
        return {"items": results}

    is_admin = _is_admin_user(current_user)
    visible = _get_visible_dept_ids(db, current_user)

    vm_q = db.execute(text(
        "SELECT v.id, v.vm_name, v.ip_address, v.mac_address, v.vm_folder, "
        "v.claim_status, v.department_id, d.dwmc as dept_name "
        "FROM vm_inventory v LEFT JOIN departments d ON v.department_id = d.id "
        "WHERE v.vm_name LIKE :kw OR v.ip_address LIKE :kw OR v.mac_address LIKE :kw"
    ), {"kw": f"%{kw}%"})
    for r in vm_q.fetchall():
        if visible is not None and r.department_id not in visible:
            continue
        results.append({"asset_type": "vm", "id": r.id, "name": r.vm_name,
                        "ip_address": r.ip_address, "mac_address": r.mac_address,
                        "vm_folder": r.vm_folder, "department_name": r.dept_name,
                        "claim_status": r.claim_status or "unlinked"})

    zdns_q = db.execute(text(
        "SELECT domain_name, ip_address, record_type FROM zdns_domain_map "
        "WHERE domain_name LIKE :kw OR ip_address LIKE :kw"
    ), {"kw": f"%{kw}%"})
    for r in zdns_q.fetchall():
        results.append({"asset_type": "domain", "id": None, "name": r.domain_name,
                        "ip_address": r.ip_address, "mac_address": None,
                        "vm_folder": None, "department_name": None, "claim_status": None})

    f5_q = db.execute(text(
        "SELECT domain_name, vs_ip FROM f5_application_map "
        "WHERE domain_name LIKE :kw AND domain_name IS NOT NULL AND domain_name != ''"
    ), {"kw": f"%{kw}%"})
    for r in f5_q.fetchall():
        results.append({"asset_type": "domain", "id": None, "name": r.domain_name,
                        "ip_address": r.vs_ip, "mac_address": None,
                        "vm_folder": None, "department_name": None, "claim_status": None})

    return {"items": results[:100]}
