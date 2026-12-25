"""DNS 运维 — 域名台账查询（所属单位、管理员、填报状态、待处理优先排序）。"""
from math import ceil

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session, aliased

from app.database import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.models.department import Department
from app.models.domain_inventory import DomainInventory
from app.services.rbac_service import get_data_scope, get_scope_visible_dept_ids

router = APIRouter(prefix="/ops/dns", tags=["DNS运维"])

_STATUS_LABELS = {
    "申请注销": "申请注销",
    "注销": "注销",
    "manual": "手动",
    "auto": "自动",
    "unlinked": "未分组",
    "": "未填报",
}
_SOURCE_TYPE_LABELS = {
    "is": "关联信息系统",
    "vm": "关联虚拟机",
    "phys": "物理机",
}


def _normalize_claim_status(value) -> str:
    return (value or "").strip()


def _scope_filter(q, db: Session, user: User, scope: str, owner_alias):
    """按 dns_ops 数据范围过滤域名：全校 / 本单位 / 本部门 / 本人。"""
    if scope == "all":
        return q
    if scope == "self":
        return q.filter(DomainInventory.owner_user_id == user.id)
    dept_ids = get_scope_visible_dept_ids(db, user, scope) or set()
    if not dept_ids:
        return q.filter(DomainInventory.id < 0)
    ids = list(dept_ids)
    return q.filter(or_(
        DomainInventory.department_id.in_(ids),
        owner_alias.department_id.in_(ids),
    ))


@router.get("/domains")
def list_dns_domains(
    search: str = Query("", max_length=255),
    claim_status: str = Query("", max_length=32, description="填报状态：申请注销/注销/manual/auto/unlinked/empty"),
    department_id: int = Query(None, description="所属单位部门ID"),
    record_type: str = Query("", max_length=32),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """DNS 运维域名清单：默认按「待处理 > 未分组/未填报 > 手动 > 自动」排序，支持查询与筛选。"""
    scope = get_data_scope(db, current_user, "dns_ops") or "self"
    owner_user = aliased(User)

    def base_query():
        q = db.query(
            DomainInventory,
            Department.dwmc.label("department_name"),
            owner_user.gh.label("owner_gh"),
            owner_user.name.label("owner_real_name"),
            owner_user.username.label("owner_username"),
            owner_user.phone.label("owner_phone"),
            owner_user.mobile.label("owner_mobile"),
        ).outerjoin(
            Department, Department.id == DomainInventory.department_id,
        ).outerjoin(
            owner_user, owner_user.id == DomainInventory.owner_user_id,
        )
        return _scope_filter(q, db, current_user, scope, owner_user)

    # 筛选下拉选项（当前数据范围内的全部单位与记录类型）
    scope_q = base_query()
    dept_rows = scope_q.with_entities(DomainInventory.department_id, Department.dwmc).filter(
        DomainInventory.department_id.isnot(None)
    ).distinct().order_by(Department.dwmc).all()
    dept_options = [
        {"id": r[0], "name": r[1] or f"部门{r[0]}"}
        for r in dept_rows if r[0] is not None
    ]
    type_rows = scope_q.with_entities(DomainInventory.record_type).filter(
        DomainInventory.record_type.isnot(None), DomainInventory.record_type != ""
    ).distinct().order_by(DomainInventory.record_type).all()
    record_types = [r[0] for r in type_rows if r[0]]

    q = base_query()
    if search:
        kw = f"%{search.strip()}%"
        q = q.filter(or_(
            DomainInventory.domain_name.like(kw),
            DomainInventory.ip_address.like(kw),
            DomainInventory.owner_name.like(kw),
            DomainInventory.vm_name.like(kw),
            Department.dwmc.like(kw),
            owner_user.name.like(kw),
            owner_user.username.like(kw),
            owner_user.gh.like(kw),
        ))
    if department_id is not None:
        q = q.filter(DomainInventory.department_id == department_id)
    if record_type:
        q = q.filter(DomainInventory.record_type == record_type)

    # 状态统计（在应用填报状态筛选之前，便于前端显示各状态数量）
    count_rows = q.with_entities(
        DomainInventory.claim_status, func.count(DomainInventory.id)
    ).group_by(DomainInventory.claim_status).all()
    counts: dict[str, int] = {}
    for st, cnt in count_rows:
        key = _normalize_claim_status(st) or "empty"
        counts[key] = counts.get(key, 0) + int(cnt)
    summary = {
        "total": sum(counts.values()),
        "pending": counts.get("申请注销", 0),
        "unlinked": counts.get("unlinked", 0),
        "empty": counts.get("empty", 0),
        "unfinished": counts.get("unlinked", 0) + counts.get("empty", 0),
        "manual": counts.get("manual", 0),
        "auto": counts.get("auto", 0),
    }

    if claim_status:
        cs = claim_status.strip()
        if cs == "empty":
            q = q.filter(or_(DomainInventory.claim_status.is_(None), DomainInventory.claim_status == ""))
        elif cs == "unfinished":
            q = q.filter(or_(
                DomainInventory.claim_status == "unlinked",
                DomainInventory.claim_status.is_(None),
                DomainInventory.claim_status == "",
            ))
        else:
            q = q.filter(DomainInventory.claim_status == cs)

    total = q.count()
    pages = ceil(total / size) if total > 0 else 0

    # 待处理优先：申请注销 > 注销 > 未分组/未填报 > 手动 > 自动 > 其他
    priority = case(
        (DomainInventory.claim_status == "申请注销", 0),
        (DomainInventory.claim_status == "注销", 1),
        (DomainInventory.claim_status == "unlinked", 2),
        (or_(DomainInventory.claim_status.is_(None), DomainInventory.claim_status == ""), 2),
        (DomainInventory.claim_status == "manual", 3),
        (DomainInventory.claim_status == "auto", 4),
        else_=5,
    )
    rows = q.order_by(
        priority.asc(),
        DomainInventory.updated_at.desc(),
        DomainInventory.id.desc(),
    ).offset((page - 1) * size).limit(size).all()

    items = []
    for di, dept_name, owner_gh, owner_real_name, owner_username, owner_phone, owner_mobile in rows:
        st = _normalize_claim_status(di.claim_status)
        owner_name = (di.owner_name or "").strip() or (owner_real_name or owner_username or "").strip()
        item = {
            "id": di.id,
            "domain_name": di.domain_name or "",
            "record_type": di.record_type or "",
            "ip_address": di.ip_address or "",
            "source": di.source or "ZDNS",
            "source_type": di.source_type or "",
            "source_type_label": _SOURCE_TYPE_LABELS.get(di.source_type or "", "未关联"),
            "vm_name": di.vm_name or "",
            "department_id": di.department_id,
            "department_name": dept_name or "",
            "owner_user_id": di.owner_user_id,
            "owner_name": owner_name,
            "owner_gh": owner_gh or "",
            "owner_phone": owner_phone or owner_mobile or "",
            "claim_status": st,
            "claim_status_label": _STATUS_LABELS.get(st, st or "未填报"),
            "is_pending": st in ("申请注销", "注销"),
            "updated_at": di.updated_at.isoformat() if di.updated_at else None,
        }
        items.append(item)

    return {
        "items": items,
        "total": total,
        "page": page,
        "size": size,
        "pages": pages,
        "summary": summary,
        "department_options": dept_options,
        "record_types": record_types,
        "data_scope": scope,
    }
