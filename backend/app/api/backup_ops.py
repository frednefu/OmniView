"""系统运维 — 备份运维（鼎甲备份记录/版本、虚拟机备份状态与筛选规则）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.api.deps import get_current_user
from app.services.backup_ops_service import (
    get_overview,
    get_rules,
    get_vm_detail,
    list_backup_exemptions,
    list_backup_requests,
    list_records,
    list_versions,
    list_vms,
    revoke_backup_for_exemption,
    save_rules,
)

router = APIRouter(prefix="/ops/backup", tags=["备份运维"])


class BackupRulesBody(BaseModel):
    require_power_on_only: bool | None = None
    overdue_days: int | None = None
    exclude_dept_ids: list[int] | None = None
    exclude_keywords: str | None = None


@router.get("/overview")
def backup_overview(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """备份运维概览：备份容量/虚拟机数量统计、规则与设备状态。"""
    return get_overview(db)


@router.get("/rules")
def backup_rules(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return {"rules": get_rules(db)}


@router.put("/rules")
def update_backup_rules(
    body: BackupRulesBody,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    try:
        rules = save_rules(db, body.model_dump(exclude_unset=True, exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"message": "备份筛选规则已保存", "rules": rules}


@router.get("/requests")
def backup_requests(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """用户备份申请清单（直接读取申请记录，按申请时间倒序）。"""
    return list_backup_requests(db, page, size, search)


@router.get("/exemptions")
def backup_exemptions(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    status: str = Query("", max_length=24),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """用户在「我的虚拟机」标记的无需备份清单（备份管理员处理）。"""
    return list_backup_exemptions(db, page, size, search, status)


@router.post("/exemptions/{exemption_id}/revoke-backup")
def backup_exemption_revoke_backup(
    exemption_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """备份管理员撤销备份并标记无需备份。"""
    try:
        result = revoke_backup_for_exemption(db, exemption_id, current_user)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return result


@router.get("/vms")
def backup_vms(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    status: str = Query("", max_length=32, description="normal/no_backup/overdue/failed/not_required/issue/required"),
    power_state: str = Query("", max_length=32),
    department_id: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """虚拟机备份状态清单（未备份/超时/失败优先），含系统、管理员、负责人、部门信息。"""
    return list_vms(db, page, size, search, status, power_state, department_id)


@router.get("/vms/{vm_id}")
def backup_vm_detail(
    vm_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    data = get_vm_detail(db, vm_id)
    if not data:
        raise HTTPException(status_code=404, detail="虚拟机不存在")
    return data


@router.get("/records")
def backup_records(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    result: str = Query("", max_length=16, description="success/failed"),
    backup_type: str = Query("", max_length=32),
    device_id: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """全部鼎甲备份信息（含每个备份的全部版本与虚拟机归属信息）。"""
    return list_records(db, page, size, search, result, backup_type, device_id)


@router.get("/versions")
def backup_versions(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str = Query("", max_length=256),
    version_type: str = Query("", max_length=32),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """展开后的全部备份版本清单（开始/结束时间、持续时间、类型、大小）。"""
    return list_versions(db, page, size, search, version_type)
