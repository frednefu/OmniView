from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.database import get_db
from app.models.subnet import Subnet
from app.models.subnet_subscription import SubnetSubscription
from app.models.subnet_hidden import SubnetHidden
from app.models.route_table import RouteTable
from app.schemas.subnet import SubnetCreate, SubnetUpdate, SubnetOut
from app.api.deps import get_current_user, require_admin
from app.services.rbac_service import get_data_scope, get_scope_visible_dept_ids

router = APIRouter(prefix="/subnets", tags=["地址段"])


def _is_admin(u):
    from app.services.rbac_service import is_active_admin
    return is_active_admin(u)


def _is_dept_admin_or_admin(u):
    from app.services.rbac_service import is_active_admin_or_dept
    return is_active_admin_or_dept(u)


def _subnet_view_creator_ids(db: Session, current_user, scope: str):
    """地址段（直接数据源）数据范围 → 可查看的创建人用户 ID 集合；None 表示不限。"""
    if scope == "all":
        return None
    if scope == "self":
        ids = {current_user.id}
        subs = db.query(SubnetSubscription.target_user_id).filter(
            SubnetSubscription.subscriber_id == current_user.id
        ).all()
        ids.update(s.target_user_id for s in subs)
        return ids
    dept_ids = get_scope_visible_dept_ids(db, current_user, scope) or set()
    if not dept_ids:
        return set()
    from app.models.user import User
    return {r[0] for r in db.query(User.id).filter(User.department_id.in_(list(dept_ids))).all()}


def _subnet_edit_creator_ids(db: Session, current_user, scope: str):
    """地址段编辑/删除范围：本人仅本人创建；部门/单位范围为本范围用户创建。"""
    if scope == "all":
        return None
    if scope == "self":
        return {current_user.id}
    return _subnet_view_creator_ids(db, current_user, scope) or set()


@router.get("/creators")
def get_subnet_creators(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    """获取当前数据范围内有地址段数据的用户列表（用于维护账号筛选）。"""
    scope = get_data_scope(db, current_user, "network_subnets") or "self"
    allowed = _subnet_view_creator_ids(db, current_user, scope)
    q = db.query(Subnet.created_by).filter(Subnet.created_by.isnot(None)).distinct()
    if allowed is not None:
        q = q.filter(Subnet.created_by.in_(list(allowed) or [-1]))
    creator_ids = {r[0] for r in q.all()}
    if not creator_ids:
        return {"items": []}
    from app.models.user import User
    users = db.query(User).filter(User.id.in_(creator_ids)).all()
    items = [{"id": u.id, "name": u.name or u.username or f"用户{u.id}"} for u in users]
    items.sort(key=lambda x: x["name"])
    return {"items": items}


@router.get("/route-cidrs")
def get_route_cidrs(db: Session = Depends(get_db), _=Depends(get_current_user)):
    """获取路由表中去重后的 CIDR 列表（用于自动补全）。"""
    rows = db.execute(text(
        "SELECT cidr, MAX(gateway) as gateway, MAX(interface_name) as vlan "
        "FROM route_tables WHERE cidr IS NOT NULL AND cidr != '' "
        "AND cidr != '0.0.0.0/0' "
        "GROUP BY cidr ORDER BY cidr"
    )).fetchall()
    return {"items": [{"cidr": r.cidr, "gateway": r.gateway or "", "vlan": r.vlan or ""} for r in rows]}


# ── 订阅管理 ──

@router.get("/subscriptions")
def list_subscriptions(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    """获取当前用户的订阅列表。"""
    subs = db.query(SubnetSubscription).filter(
        SubnetSubscription.subscriber_id == current_user.id
    ).all()
    if not subs:
        return {"items": []}
    from app.models.user import User
    user_ids = {s.target_user_id for s in subs}
    users = db.query(User).filter(User.id.in_(user_ids)).all()
    user_map = {u.id: u for u in users}
    return {"items": [{
        "id": s.id, "target_user_id": s.target_user_id,
        "target_name": (user_map[s.target_user_id].name or user_map[s.target_user_id].username) if s.target_user_id in user_map else f"用户{s.target_user_id}",
        "show_in_dashboard": s.show_in_dashboard if s.show_in_dashboard is not None else True,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    } for s in subs]}


@router.post("/subscribe/{user_id}")
def subscribe_user(user_id: int, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    """订阅某用户的地址段。"""
    if user_id == current_user.id:
        raise HTTPException(400, "不能订阅自己")
    exist = db.query(SubnetSubscription).filter(
        SubnetSubscription.subscriber_id == current_user.id,
        SubnetSubscription.target_user_id == user_id,
    ).first()
    if exist:
        raise HTTPException(400, "已订阅该用户")
    from app.models.user import User
    target = db.query(User).get(user_id)
    if not target:
        raise HTTPException(404, "用户不存在")
    sub = SubnetSubscription(subscriber_id=current_user.id, target_user_id=user_id)
    db.add(sub)
    db.commit()
    return {"message": f"已订阅 {target.name or target.username}", "id": sub.id}


@router.delete("/subscribe/{user_id}")
def unsubscribe_user(user_id: int, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    """取消订阅某用户。"""
    sub = db.query(SubnetSubscription).filter(
        SubnetSubscription.subscriber_id == current_user.id,
        SubnetSubscription.target_user_id == user_id,
    ).first()
    if not sub:
        raise HTTPException(404, "未订阅该用户")
    db.delete(sub)
    db.commit()
    return {"message": "已取消订阅"}


@router.put("/hidden/{subnet_id}")
def toggle_subnet_hidden(subnet_id: int, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    """切换单条地址段的仪表盘展示/隐藏（个人视图设置，查看权限即可）。"""
    sn = db.query(Subnet).get(subnet_id)
    if not sn:
        raise HTTPException(status_code=404, detail="地址段不存在")
    scope = get_data_scope(db, current_user, "network_subnets") or "self"
    allowed = _subnet_view_creator_ids(db, current_user, scope)
    if allowed is not None and sn.created_by not in allowed:
        raise HTTPException(status_code=403, detail="无权操作该地址段")
    exist = db.query(SubnetHidden).filter(
        SubnetHidden.user_id == current_user.id,
        SubnetHidden.subnet_id == subnet_id,
    ).first()
    if exist:
        db.delete(exist)
        db.commit()
        return {"message": "已展示", "hidden": False}
    else:
        db.add(SubnetHidden(user_id=current_user.id, subnet_id=subnet_id))
        db.commit()
        return {"message": "已隐藏", "hidden": True}


@router.get("/users/search")
def search_subnet_users(
    q: str = Query("", max_length=64),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """订阅管理搜索用户（仅需地址段查看权限）。"""
    kw = (q or "").strip()
    if not kw:
        return {"items": []}
    from app.models.user import User
    users = db.query(User).filter(
        (User.name.contains(kw)) | (User.gh.contains(kw)) | (User.username.contains(kw))
    ).limit(15).all()
    return {"items": [{
        "id": u.id, "name": u.name or u.username or "", "gh": u.gh or "",
        "phone": u.phone or "", "mobile": u.mobile or "",
        "department_name": u.department.dwmc if u.department else "",
    } for u in users if u.id != current_user.id]}


@router.get("/{subnet_id}", response_model=SubnetOut)
def get_subnet(subnet_id: int, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    sn = db.query(Subnet).get(subnet_id)
    if not sn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="地址段不存在")
    scope = get_data_scope(db, current_user, "network_subnets") or "self"
    allowed = _subnet_view_creator_ids(db, current_user, scope)
    if allowed is not None and sn.created_by not in allowed:
        raise HTTPException(status_code=403, detail="无权访问该地址段")
    return SubnetOut.model_validate(sn)


_SORTABLE = {"id","name","subnet_cidr","gateway","vlan_id","description","is_managed","created_at"}

@router.get("")
def list_subnets(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                 search: str = Query(""), sort_field: str = Query(""), sort_order: str = Query("desc"),
                 created_by: int = Query(None),
                 db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    q = db.query(Subnet)
    scope = get_data_scope(db, current_user, "network_subnets") or "self"
    allowed_creators = _subnet_view_creator_ids(db, current_user, scope)
    if allowed_creators is not None:
        q = q.filter(Subnet.created_by.in_(list(allowed_creators) or [-1]))
    if created_by:
        if allowed_creators is None or created_by in allowed_creators:
            q = q.filter(Subnet.created_by == created_by)
        else:
            q = q.filter(Subnet.id < 0)
    if search:
        q = q.filter(Subnet.name.contains(search) | Subnet.subnet_cidr.contains(search) | Subnet.gateway.contains(search))
    total = q.count()
    # 排序
    if sort_field and sort_field in _SORTABLE:
        col = getattr(Subnet, sort_field, None)
        if col:
            q = q.order_by(col.desc()) if sort_order == "desc" else q.order_by(col.asc())
        else:
            q = q.order_by(Subnet.id.desc())
    else:
        q = q.order_by(Subnet.id.desc())
    items = q.offset((page - 1) * size).limit(size).all()
    # 批量查询创建人姓名
    user_ids = {s.created_by for s in items if s.created_by}
    user_map = {}
    if user_ids:
        from app.models.user import User
        users = db.query(User).filter(User.id.in_(user_ids)).all()
        user_map = {u.id: u.name or u.username for u in users}
    # 批量查询隐藏状态（仅当前用户）
    hidden_ids = set()
    if True:
        hidden_rows = db.query(SubnetHidden.subnet_id).filter(
            SubnetHidden.user_id == current_user.id,
            SubnetHidden.subnet_id.in_([s.id for s in items])
        ).all()
        hidden_ids = {r[0] for r in hidden_rows}
    return {"items": [{
        "id": s.id, "name": s.name, "subnet_cidr": s.subnet_cidr,
        "gateway": s.gateway, "vlan_id": s.vlan_id,
        "description": s.description, "is_managed": s.is_managed,
        "created_by": s.created_by, "created_by_name": user_map.get(s.created_by, ""),
        "hidden": s.id in hidden_ids,
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    } for s in items], "total": total}


@router.post("", response_model=SubnetOut)
def create_subnet(body: SubnetCreate, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    # CIDR 允许不同用户重复添加，同一用户不能重复
    existing = db.query(Subnet).filter(
        Subnet.subnet_cidr == body.subnet_cidr,
        Subnet.created_by == current_user.id
    ).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"您已添加过地址段 {body.subnet_cidr}，请勿重复添加")
    data = body.model_dump()
    data["created_by"] = current_user.id
    sn = Subnet(**data)
    db.add(sn)
    db.commit()
    db.refresh(sn)
    return SubnetOut.model_validate(sn)


@router.put("/{subnet_id}", response_model=SubnetOut)
def update_subnet(subnet_id: int, body: SubnetUpdate, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    sn = db.query(Subnet).get(subnet_id)
    if not sn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="地址段不存在")
    scope = get_data_scope(db, current_user, "network_subnets") or "self"
    allowed = _subnet_edit_creator_ids(db, current_user, scope)
    if allowed is not None and sn.created_by not in allowed:
        raise HTTPException(status_code=403, detail="无权编辑该地址段")
    for key, val in body.model_dump(exclude_unset=True).items():
        setattr(sn, key, val)
    db.commit()
    db.refresh(sn)
    return SubnetOut.model_validate(sn)


@router.delete("/{subnet_id}")
def delete_subnet(subnet_id: int, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    sn = db.query(Subnet).get(subnet_id)
    if not sn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="地址段不存在")
    scope = get_data_scope(db, current_user, "network_subnets") or "self"
    allowed = _subnet_edit_creator_ids(db, current_user, scope)
    if allowed is not None and sn.created_by not in allowed:
        raise HTTPException(status_code=403, detail="无权删除该地址段")
    db.delete(sn)
    db.commit()
    return {"message": "地址段已删除"}
