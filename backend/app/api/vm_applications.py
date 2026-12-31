"""我的申请与虚拟机申请流程 API。

- /my-applications：用户入口（权限 my_applications）
- /ops/vm：虚拟机运维（权限 vm_ops，虚拟机管理员处理申请）
- /ops/vm-apply-config：虚拟机申请参数配置（权限 vm_apply_config）
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.api.deps import get_current_user
from app.models.department import Department
from app.services.vm_application_service import (
    ROLE_OPTIONS,
    add_supply_chain_contact,
    assign_vm_to_application,
    create_application_system,
    create_vm_application,
    delete_vm_application,
    get_apply_vm_url,
    get_department_systems,
    get_my_vm_application,
    get_ops_application,
    get_supply_chain_combos,
    get_supply_chain_companies,
    get_vm_apply_config,
    list_assignable_vms,
    list_my_backup_requests,
    list_my_vm_applications,
    list_ops_applications,
    resubmit_vm_application,
    save_vm_apply_config,
    send_application_to_hall,
    update_application_status,
    withdraw_vm_application,
)

router = APIRouter(prefix="/my-applications", tags=["我的申请"])
vm_ops_router = APIRouter(prefix="/ops/vm", tags=["虚拟机运维"])
vm_config_router = APIRouter(prefix="/ops/vm-apply-config", tags=["虚拟机申请参数配置"])


@router.get("/options")
def my_application_options(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """虚拟机申请可选项：本部门信息系统、全校供应链公司+联系人组合、虚拟机参数配置。"""
    dept = db.query(Department).get(current_user.department_id) if current_user.department_id else None
    return {
        "systems": get_department_systems(db, current_user),
        "supply_chains": get_supply_chain_combos(db),
        "supply_companies": get_supply_chain_companies(db),
        "config": get_vm_apply_config(db),
        "role_options": list(ROLE_OPTIONS),
        "hall_url": get_apply_vm_url(db),
        "user": {
            "id": current_user.id,
            "name": current_user.name or current_user.username or "",
            "gh": current_user.gh or "",
            "phone": current_user.mobile or current_user.phone or "",
            "department_id": current_user.department_id,
            "department_name": dept.dwmc if dept else "",
        },
    }


@router.post("/systems")
def add_application_system(
    body: dict,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """在虚拟机申请流程中新增本部门信息系统（可关联供应链公司/联系人）。"""
    try:
        system = create_application_system(db, current_user, body or {})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"message": "信息系统已添加", "system": system}


@router.post("/supply-chain-contact")
def add_supply_chain_contact_api(
    body: dict,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """新增供应链联系人：支持同一公司多个联系人、多个填报人。填写人自动为当前登录用户。"""
    try:
        result = add_supply_chain_contact(db, current_user, body or {})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return result


@router.get("/vm")
def my_vm_applications(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    status: str = Query("", max_length=24),
    search: str = Query("", max_length=256),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """我的虚拟机申请列表与状态统计。"""
    return list_my_vm_applications(db, current_user, page, size, status, search)


@router.post("/vm")
def submit_vm_application(
    body: dict,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """提交虚拟机申请。"""
    try:
        app = create_vm_application(db, current_user, body or {})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"message": "虚拟机申请已提交", "application": app}


@router.put("/vm/{app_id}")
def update_and_resubmit_vm_application(
    app_id: int,
    body: dict,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """被驳回的虚拟机申请修改信息后重新提交。"""
    try:
        app = resubmit_vm_application(db, current_user, app_id, body or {})
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"message": "申请已修改并重新提交", "application": app}


@router.get("/vm/{app_id}")
def my_vm_application_detail(
    app_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    data = get_my_vm_application(db, current_user, app_id)
    if not data:
        raise HTTPException(status_code=404, detail="申请不存在")
    return data


@router.post("/vm/{app_id}/withdraw")
def withdraw_my_vm_application(
    app_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """申请人在尚未进入办事大厅/后续流程前撤销申请。"""
    try:
        app = withdraw_vm_application(db, current_user, app_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"message": "申请已撤销", "application": app}


@router.post("/vm/{app_id}/delete")
def delete_my_vm_application(
    app_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """申请人删除尚未进入后续流程的申请。"""
    try:
        result = delete_vm_application(db, current_user, app_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return result


@router.post("/vm/{app_id}/send-hall")
def send_vm_application_to_hall(
    app_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """将申请数据发送到办事大厅入口（暂以待办任务虚拟机申请入口地址对接）。"""
    try:
        result = send_application_to_hall(db, current_user, app_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return result


@router.get("/backup-requests")
def my_backup_requests(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """我的备份申请列表（只读，来源我的虚拟机页面发起的备份申请）。"""
    return list_my_backup_requests(db, current_user)


# ── 虚拟机运维（虚拟机管理员/管理员） ──

@vm_ops_router.get("/applications")
def ops_vm_applications(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    status: str = Query("", max_length=24),
    search: str = Query("", max_length=256),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """所有虚拟机申请及办事流程进度。"""
    return list_ops_applications(db, page, size, status, search)


@vm_ops_router.get("/applications/{app_id}")
def ops_vm_application_detail(
    app_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    data = get_ops_application(db, app_id)
    if not data:
        raise HTTPException(status_code=404, detail="申请不存在")
    return data


@vm_ops_router.put("/applications/{app_id}/status")
def ops_update_vm_application_status(
    app_id: int,
    body: dict,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """更新办事流程状态（办事大厅创建流程/审批中/审批通过/驳回/办结）。"""
    status = str((body or {}).get("status") or "").strip()
    remark = str((body or {}).get("remark") or "").strip()
    try:
        app = update_application_status(db, app_id, status, remark, current_user)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"message": "流程状态已更新", "application": app}


@vm_ops_router.post("/applications/{app_id}/assign-vm")
def ops_assign_vm(
    app_id: int,
    body: dict,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """将人工创建好的虚拟机分配给申请人并自动完成认领、办结申请。"""
    vm_id = (body or {}).get("vm_id")
    try:
        vm_id = int(vm_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="请选择要分配的虚拟机")
    remark = str((body or {}).get("remark") or "").strip()
    try:
        app = assign_vm_to_application(db, app_id, vm_id, current_user, remark)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"message": "虚拟机已分配并完成认领，申请已办结", "application": app}


@vm_ops_router.get("/vms")
def ops_assignable_vms(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    search: str = Query("", max_length=256),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """可供分配给申请人的虚拟机清单（vCenter 正常状态的虚拟机）。"""
    return list_assignable_vms(db, page, size, search)


# ── 虚拟机申请参数配置 ──

@vm_config_router.get("")
def get_vm_apply_config_api(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return {"config": get_vm_apply_config(db)}


@vm_config_router.put("")
def update_vm_apply_config_api(
    body: dict,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    try:
        cfg = save_vm_apply_config(db, body or {})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"message": "虚拟机申请参数配置已保存", "config": cfg}
