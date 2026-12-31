"""资产认领 + 管理员指派 — 写入 asset_inventory 表。"""
from datetime import datetime
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import bindparam, text

from app.database import get_db
from app.models.user import User
from app.models.vm_backup_request import VMBackupRequest
from app.models.vm_backup_exemption import VMBackupExemption
from app.models.dingjia import DingJiaBackupRecord
from app.api.deps import get_current_user, require_admin, require_admin_or_dept
from app.schemas.asset import ClaimRequest, AssignRequest
from app.services.rbac_service import can_manage_scoped_asset, is_active_admin

router = APIRouter(prefix="/assets", tags=["资产认领"])


@router.post("/claim")
def claim_assets(
    body: ClaimRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """认领资产到本部门。非管理员只能认领无主或自己已认领的资产。"""
    from app.services.rbac_service import is_active_admin
    is_admin = is_active_admin(current_user)
    dept_id = body.department_id if is_admin and body.department_id else current_user.department_id
    if not dept_id:
        raise HTTPException(status_code=400, detail="您没有所属部门")

    claimed = 0
    skipped = 0
    for vid in body.vm_ids:
        vm = db.execute(text("SELECT vm_name FROM vm_inventory WHERE id=:id"), {"id": vid}).fetchone()
        if not vm:
            skipped += 1
            continue
        # 检查资产是否已被其他人认领
        exist = db.execute(text(
            "SELECT owner_user_id FROM asset_inventory WHERE vm_name=:n AND owner_user_id IS NOT NULL"
        ), {"n": vm.vm_name}).fetchone()
        if exist and not is_admin and exist.owner_user_id != current_user.id:
            skipped += 1  # 已是他人资产，跳过
            continue
        db.execute(text(
            "INSERT INTO asset_inventory (vm_name, department_id, owner_user_id, claim_status, claimed_by, claimed_at) "
            "VALUES (:n, :d, :u, 'manual', :u, NOW()) "
            "ON DUPLICATE KEY UPDATE department_id=COALESCE(department_id,:d), owner_user_id=:u, claim_status='manual', claimed_by=:u, claimed_at=NOW()"
        ), {"n": vm.vm_name, "d": dept_id, "u": current_user.id})
        claimed += 1
    db.commit()
    if skipped and not claimed:
        raise HTTPException(status_code=403, detail=f"操作失败：{skipped} 个资产已被他人认领，您无权覆盖")
    suffix = f"，{skipped} 个已被他人认领已跳过" if skipped else ""
    return {"message": f"成功认领 {claimed} 个资产{suffix}", "claimed": claimed, "skipped": skipped}


@router.post("/assign")
def assign_assets(
    body: AssignRequest,
    db: Session = Depends(get_db),
    _=Depends(require_admin_or_dept),
):
    """管理员或部门管理员指派资产到部门或具体用户。"""
    if not body.vm_ids:
        raise HTTPException(status_code=400, detail="请选择资产")

    assigned = 0
    for vid in body.vm_ids:
        vm = db.execute(text("SELECT vm_name FROM vm_inventory WHERE id=:id"), {"id": vid}).fetchone()
        if not vm:
            continue
        updates = ["claim_status='manual'", "claimed_at=NOW()"]
        if body.department_id:
            updates.append("department_id=:d")
        if body.user_id:
            updates.append("owner_user_id=:u")
            updates.append("claimed_by=:u")
        set_clause = ", ".join(updates)
        db.execute(text(
            "INSERT INTO asset_inventory (vm_name, department_id, owner_user_id, claim_status, claimed_by, claimed_at) "
            "VALUES (:n, :d, :u, 'manual', :c, NOW()) "
            f"ON DUPLICATE KEY UPDATE {set_clause}"
        ), {"n": vm.vm_name, "d": body.department_id, "u": body.user_id, "c": body.user_id})
        assigned += 1
    db.commit()
    return {"message": f"成功指派 {assigned} 个资产", "assigned": assigned}


@router.post("/revoke")
def revoke_assets(
    body: ClaimRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """撤销认领：清空负责人。非管理员只能撤销自己认领的资产。"""
    if not body.vm_ids:
        raise HTTPException(status_code=400, detail="请选择资产")

    is_admin = is_active_admin(current_user)
    revoked = 0
    skipped = 0
    for vid in body.vm_ids:
        row = db.execute(text(
            "SELECT v.vm_name, a.owner_user_id, a.department_id "
            "FROM vm_inventory v LEFT JOIN asset_inventory a ON v.vm_name=a.vm_name WHERE v.id=:id"
        ), {"id": vid}).fetchone()
        if not row:
            skipped += 1
            continue
        if not is_admin and row.owner_user_id is not None and row.owner_user_id != current_user.id:
            if not can_manage_scoped_asset(db, current_user, row.department_id, row.owner_user_id, "assets", "my_vms"):
                skipped += 1
                continue
        db.execute(text(
            "UPDATE asset_inventory SET owner_user_id=NULL, claimed_by=NULL, claim_status='unlinked', claimed_at=NULL WHERE vm_name=:n"
        ), {"n": row.vm_name})
        db.execute(text("UPDATE vm_inventory SET claim_status='unlinked', claimed_by=NULL, claimed_at=NULL WHERE vm_name=:n"), {"n": row.vm_name})
        revoked += 1
    db.commit()
    if skipped and not revoked:
        raise HTTPException(status_code=403, detail=f"操作失败：{skipped} 个资产不是您认领的或不在数据范围内，无权撤销")
    suffix = f"，{skipped} 个非本人认领已跳过" if skipped else ""
    return {"message": f"成功撤销 {revoked} 个资产认领{suffix}", "revoked": revoked, "skipped": skipped}


class VMBackupRequestBody(BaseModel):
    vm_ids: List[int] = []


@router.post("/backup-request")
def request_vm_backup(
    body: VMBackupRequestBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """申请虚拟机备份（写入待处理备份申请，可撤销申请）。"""
    ids = sorted({int(i) for i in body.vm_ids if str(i).isdigit()})
    if not ids:
        raise HTTPException(status_code=400, detail="请选择虚拟机")
    rows = db.execute(
        text(
            "SELECT v.id, v.vm_name, a.owner_user_id, a.department_id "
            "FROM vm_inventory v LEFT JOIN asset_inventory a ON v.vm_name=a.vm_name "
            "WHERE v.id IN :ids"
        ).bindparams(bindparam("ids", expanding=True)),
        {"ids": ids},
    ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="虚拟机不存在")
    allowed_names = []
    denied = 0
    for r in rows:
        if can_manage_scoped_asset(db, current_user, r.department_id, r.owner_user_id, "assets", "my_vms"):
            allowed_names.append(r.vm_name)
        else:
            denied += 1
    if not allowed_names:
        raise HTTPException(status_code=403, detail="所选虚拟机不在您的数据范围内，无权申请备份")
    now = datetime.now()
    user_name = current_user.name or current_user.username or ""
    for name in allowed_names:
        req = db.query(VMBackupRequest).filter(VMBackupRequest.vm_name == name).first()
        if req:
            req.requested_by = current_user.id
            req.requested_by_name = user_name
            req.requested_at = now
            req.status = "pending"
            req.revoked_by = None
            req.revoked_at = None
        else:
            db.add(VMBackupRequest(
                vm_name=name, requested_by=current_user.id, requested_by_name=user_name,
                requested_at=now, status="pending",
            ))
    db.commit()
    suffix = f"，{denied} 台不在数据范围内已跳过" if denied else ""
    return {"message": f"已申请备份 {len(allowed_names)} 台虚拟机{suffix}", "requested": len(allowed_names), "skipped": denied}


@router.post("/backup-request/revoke")
def revoke_vm_backup_request(
    body: VMBackupRequestBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """撤销虚拟机备份申请。"""
    ids = sorted({int(i) for i in body.vm_ids if str(i).isdigit()})
    if not ids:
        raise HTTPException(status_code=400, detail="请选择虚拟机")
    rows = db.execute(
        text(
            "SELECT v.id, v.vm_name, a.owner_user_id, a.department_id "
            "FROM vm_inventory v LEFT JOIN asset_inventory a ON v.vm_name=a.vm_name "
            "WHERE v.id IN :ids"
        ).bindparams(bindparam("ids", expanding=True)),
        {"ids": ids},
    ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="虚拟机不存在")
    revoked = 0
    skipped = 0
    for r in rows:
        if not can_manage_scoped_asset(db, current_user, r.department_id, r.owner_user_id, "assets", "my_vms"):
            skipped += 1
            continue
        req = db.query(VMBackupRequest).filter(
            VMBackupRequest.vm_name == r.vm_name,
            VMBackupRequest.status == "pending",
        ).first()
        if not req:
            skipped += 1
            continue
        req.status = "revoked"
        req.revoked_by = current_user.id
        req.revoked_at = datetime.now()
        revoked += 1
    db.commit()
    if revoked == 0:
        raise HTTPException(status_code=400, detail="没有可撤销的备份申请（未申请或不在数据范围内）")
    suffix = f"，{skipped} 台无待处理申请或已跳过" if skipped else ""
    return {"message": f"已撤销备份申请 {revoked} 台{suffix}", "revoked": revoked, "skipped": skipped}


@router.post("/backup-exemption")
def mark_vm_backup_exemption(
    body: VMBackupRequestBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """将已备份的虚拟机标记为无需备份（待备份管理员在备份运维中处理撤销备份）。"""
    ids = sorted({int(i) for i in body.vm_ids if str(i).isdigit()})
    if not ids:
        raise HTTPException(status_code=400, detail="请选择虚拟机")
    rows = db.execute(
        text(
            "SELECT v.id, v.vm_name, a.owner_user_id, a.department_id "
            "FROM vm_inventory v LEFT JOIN asset_inventory a ON v.vm_name=a.vm_name "
            "WHERE v.id IN :ids"
        ).bindparams(bindparam("ids", expanding=True)),
        {"ids": ids},
    ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="虚拟机不存在")
    allowed = []
    denied = 0
    not_backed = 0
    for r in rows:
        if not can_manage_scoped_asset(db, current_user, r.department_id, r.owner_user_id, "assets", "my_vms"):
            denied += 1
            continue
        backed = db.query(DingJiaBackupRecord.id).filter(DingJiaBackupRecord.vm_name == r.vm_name).first()
        if not backed:
            not_backed += 1
            continue
        allowed.append(r.vm_name)
    if not allowed:
        if not_backed:
            raise HTTPException(status_code=400, detail="只有已经备份过的虚拟机可以标记为无需备份")
        raise HTTPException(status_code=403, detail="所选虚拟机不在您的数据范围内，无权操作")
    now = datetime.now()
    user_name = current_user.name or current_user.username or ""
    for name in allowed:
        rec = db.query(VMBackupExemption).filter(VMBackupExemption.vm_name == name).first()
        if rec:
            rec.status = "pending"
            rec.marked_by = current_user.id
            rec.marked_by_name = user_name
            rec.marked_at = now
            rec.processed_by = None
            rec.processed_by_name = ""
            rec.processed_at = None
        else:
            db.add(VMBackupExemption(
                vm_name=name, status="pending",
                marked_by=current_user.id, marked_by_name=user_name, marked_at=now,
            ))
    db.commit()
    extra = []
    if not_backed:
        extra.append(f"{not_backed} 台未备份已跳过")
    if denied:
        extra.append(f"{denied} 台不在数据范围内已跳过")
    suffix = ("；" + "，".join(extra)) if extra else ""
    return {"message": f"已标记无需备份 {len(allowed)} 台虚拟机{suffix}", "marked": len(allowed)}


@router.post("/backup-exemption/revoke")
def revoke_vm_backup_exemption(
    body: VMBackupRequestBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """申请人撤销尚未处理的“无需备份”标记。"""
    ids = sorted({int(i) for i in body.vm_ids if str(i).isdigit()})
    if not ids:
        raise HTTPException(status_code=400, detail="请选择虚拟机")
    rows = db.execute(
        text(
            "SELECT v.id, v.vm_name, a.owner_user_id, a.department_id "
            "FROM vm_inventory v LEFT JOIN asset_inventory a ON v.vm_name=a.vm_name "
            "WHERE v.id IN :ids"
        ).bindparams(bindparam("ids", expanding=True)),
        {"ids": ids},
    ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="虚拟机不存在")
    cancelled = 0
    skipped = 0
    for r in rows:
        if not can_manage_scoped_asset(db, current_user, r.department_id, r.owner_user_id, "assets", "my_vms"):
            skipped += 1
            continue
        rec = db.query(VMBackupExemption).filter(
            VMBackupExemption.vm_name == r.vm_name,
            VMBackupExemption.status == "pending",
        ).first()
        if not rec:
            skipped += 1
            continue
        rec.status = "cancelled"
        cancelled += 1
    db.commit()
    if cancelled == 0:
        raise HTTPException(status_code=400, detail="没有可撤销的无需备份标记（未标记或备份管理员已处理）")
    suffix = f"，{skipped} 台已跳过" if skipped else ""
    return {"message": f"已撤销无需备份标记 {cancelled} 台{suffix}", "cancelled": cancelled}


@router.post("/reset-all")
def reset_all_assets(
    db: Session = Depends(get_db),
    _=Depends(require_admin),
):
    """重置所有关联数据。"""
    result = db.execute(text("UPDATE asset_inventory SET department_id=NULL, owner_user_id=NULL, claim_status='unlinked', claimed_by=NULL, claimed_at=NULL"))
    db.commit()
    return {"message": f"已重置 {result.rowcount} 条资产关联数据", "count": result.rowcount}
