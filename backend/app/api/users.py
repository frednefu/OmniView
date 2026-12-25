"""用户管理 API — 仅管理员可操作。"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from math import ceil

from app.database import get_db
from app.models.user import User
from app.models.department import Department
from app.models.staff_info import StaffInfo
from app.models.rbac import Role, RolePermission
from app.schemas.user import UserCreate, UserUpdate, UserOut, PasswordChange
from app.utils.security import hash_password, generate_random_password
from app.api.deps import require_admin, require_admin_or_dept
from app.services.rbac_service import (
    user_rbac_payload, set_user_roles, clear_permission_cache,
    get_data_scope, get_unit_dept_ids, get_dept_subtree_ids, get_user_roles,
)

router = APIRouter(prefix="/users", tags=["用户管理"])

# 账号管理数据范围：本人 / 本部门 / 本单位（二级单位及下级） / 全校
_ACCOUNTS_SCOPE_RANK = {"self": 1, "dept": 2, "unit": 3, "all": 4}
_ACCOUNTS_SCOPE_LABEL = {"self": "本人", "dept": "本部门", "unit": "本单位", "all": "全校"}


def _accounts_scope(db: Session, user: User) -> str:
    return get_data_scope(db, user, "accounts") or "self"


def _accounts_dept_ids(db: Session, user: User, scope: str) -> set[int] | None:
    """账号管理数据范围 → 允许管理的部门 ID 集合；all 返回 None 表示不限。"""
    if scope == "all":
        return None
    if scope == "unit":
        return get_unit_dept_ids(db, user)
    if scope == "dept":
        return get_dept_subtree_ids(db, user)
    return set()


def _role_max_scope_rank(db: Session, role: Role) -> int:
    """角色所包含权限的最大数据范围等级（admin 视为最高）。"""
    if role.code == "admin":
        return 99
    rows = db.query(RolePermission.data_scope).filter(RolePermission.role_id == role.id).all()
    if not rows:
        return 0
    return max(_ACCOUNTS_SCOPE_RANK.get((r[0] or "self"), 1) for r in rows)


def _user_max_scope_rank(db: Session, user: User) -> int:
    roles = get_user_roles(db, user)
    if not roles:
        return 1
    return max((_role_max_scope_rank(db, r) for r in roles), default=0)


def _user_in_accounts_scope(db: Session, actor: User, target: User, scope: str) -> bool:
    """目标账号是否在当前账号管理的数据范围内。"""
    if scope == "all":
        return True
    if scope == "self":
        return target.id == actor.id
    dept_ids = _accounts_dept_ids(db, actor, scope) or set()
    return target.department_id in dept_ids


def _can_manage_target(db: Session, actor: User, target: User, scope: str) -> bool:
    """能否对目标账号执行编辑/删除/禁用/重置密码等管理操作。

    - 非全校范围：目标必须在数据范围内，且目标账号的权限等级不能高于当前账号管理范围；
    - 本人范围：仅可管理本人账号（用于查看/基础资料维护），不允许新增账号。
    """
    if not _user_in_accounts_scope(db, actor, target, scope):
        return False
    if scope == "all":
        return True
    if scope == "self":
        return target.id == actor.id
    return _user_max_scope_rank(db, target) <= _ACCOUNTS_SCOPE_RANK.get(scope, 1)


def _validate_assignable_roles(db: Session, actor: User, scope: str, role_ids=None, role_codes=None) -> list[Role]:
    """校验当前账号管理者是否可以分配指定角色，防止越级创建/提权。"""
    roles: list[Role] = []
    if role_ids:
        ids = []
        for i in role_ids:
            try:
                ids.append(int(i))
            except Exception:
                raise HTTPException(status_code=400, detail="角色参数格式不正确")
        roles = db.query(Role).filter(Role.id.in_(ids)).all()
        if len(roles) != len(set(ids)):
            raise HTTPException(status_code=400, detail="包含不存在的角色")
    elif role_codes:
        codes = [str(c) for c in role_codes if c]
        roles = db.query(Role).filter(Role.code.in_(codes)).all()
        if len(roles) != len(set(codes)):
            raise HTTPException(status_code=400, detail="包含不存在的角色")
    if scope == "all":
        return roles
    max_rank = _ACCOUNTS_SCOPE_RANK.get(scope, 1)
    if scope == "self":
        own_ids = {r.id for r in get_user_roles(db, actor)}
        for r in roles:
            if r.id not in own_ids:
                raise HTTPException(status_code=403, detail=f"当前账号管理范围为本人，无权分配角色「{r.name}」")
        return roles
    for r in roles:
        if r.code == "admin" or _role_max_scope_rank(db, r) > max_rank:
            raise HTTPException(
                status_code=403,
                detail=f"当前账号管理范围为{_ACCOUNTS_SCOPE_LABEL.get(scope, scope)}，无权分配角色「{r.name}」",
            )
    return roles


def _filter_accounts_scope(q, db: Session, actor: User, scope: str):
    if scope == "all":
        return q
    if scope == "self":
        return q.filter(User.id == actor.id)
    dept_ids = _accounts_dept_ids(db, actor, scope) or set()
    if not dept_ids:
        return q.filter(User.id == -1)
    return q.filter(User.department_id.in_(list(dept_ids)))


def _user_out(user: User, db: Session = None) -> UserOut:
    rbac = user_rbac_payload(db, user) if db is not None else {
        "roles": [], "permissions": {}, "scope_options": ["self"], "default_scope": "self",
        "active_role_id": None, "active_role_code": None, "active_role_name": None, "default_role_id": None,
    }
    data = {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role.value if hasattr(user.role, "value") else user.role,
        "avatar_url": user.avatar_url,
        "is_active": user.is_active,
        "gh": user.gh,
        "name": user.name,
        "department_id": user.department_id,
        "department_name": user.department.dwmc if user.department else None,
        "phone": user.phone,
        "mobile": user.mobile,
        "gender": user.gender or "",
        "user_type": user.user_type or "internal",
        "company": user.company,
        "contact_person": user.contact_person,
        "notes": user.notes,
        "roles": rbac["roles"],
        "permissions": rbac["permissions"],
        "scope_options": rbac.get("scope_options", []),
        "default_scope": rbac.get("default_scope", "self"),
        "active_role_id": rbac.get("active_role_id"),
        "active_role_code": rbac.get("active_role_code"),
        "active_role_name": rbac.get("active_role_name"),
        "default_role_id": rbac.get("default_role_id"),
        "created_at": user.created_at,
        "updated_at": user.updated_at,
    }
    return UserOut(**data)


@router.get("")
def list_users(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    search: str = Query("", max_length=128),
    department_id: int = Query(None, description="按部门筛选"),
    db: Session = Depends(get_db),
    admin=Depends(require_admin_or_dept),
):
    scope = _accounts_scope(db, admin)
    q = _filter_accounts_scope(db.query(User), db, admin, scope)
    if search:
        q = q.filter(
            (User.username.contains(search))
            | (User.email.contains(search))
            | (User.gh.contains(search))
            | (User.name.contains(search))
        )
    if department_id is not None:
        q = q.filter(User.department_id == department_id)
    total = q.count()
    pages = ceil(total / size) if total > 0 else 0
    items = q.order_by(User.id).offset((page - 1) * size).limit(size).all()
    return {
        "items": [_user_out(u, db) for u in items],
        "total": total, "page": page, "size": size, "pages": pages,
    }


@router.get("/account-scope")
def get_account_scope(db: Session = Depends(get_db), current_user: User = Depends(require_admin_or_dept)):
    """返回当前账号的账号管理数据范围、可管理部门及可分配角色，供前端限制筛选与表单。"""
    scope = _accounts_scope(db, current_user)
    dept_ids = _accounts_dept_ids(db, current_user, scope)
    if scope == "all":
        assignable_role_ids = None
    elif scope == "self":
        assignable_role_ids = [r.id for r in get_user_roles(db, current_user)]
    else:
        max_rank = _ACCOUNTS_SCOPE_RANK.get(scope, 1)
        assignable_role_ids = [
            r.id for r in db.query(Role).order_by(Role.sort_order, Role.id).all()
            if r.code != "admin" and _role_max_scope_rank(db, r) <= max_rank
        ]
    return {
        "scope": scope,
        "scope_label": _ACCOUNTS_SCOPE_LABEL.get(scope, scope),
        "dept_ids": None if dept_ids is None else sorted(dept_ids),
        "can_create": scope in ("dept", "unit", "all"),
        "assignable_role_ids": assignable_role_ids,
        "user_department_id": current_user.department_id,
    }


@router.post("", response_model=UserOut)
def create_user(body: UserCreate, db: Session = Depends(get_db), admin=Depends(require_admin)):
    scope = _accounts_scope(db, admin)
    if scope == "self":
        raise HTTPException(status_code=403, detail="当前账号管理范围为本人，不允许新增账号")
    target_dept_id = body.department_id
    if scope in ("dept", "unit"):
        label = _ACCOUNTS_SCOPE_LABEL.get(scope, scope)
        allowed_depts = _accounts_dept_ids(db, admin, scope) or set()
        if target_dept_id is None:
            target_dept_id = admin.department_id
        if target_dept_id is None or target_dept_id not in allowed_depts:
            raise HTTPException(status_code=403, detail=f"只能添加{label}范围内的账号")
    role_codes = [body.role] if (not body.role_ids and body.role) else None
    _validate_assignable_roles(db, admin, scope, role_ids=body.role_ids, role_codes=role_codes)
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="用户名已存在")
    email = body.email
    phone = body.phone
    mobile = body.mobile
    name = body.name
    # 从 StaffInfo 自动填充联系方式
    if body.gh:
        staff = db.query(StaffInfo).filter(StaffInfo.gh == body.gh).first()
        if staff:
            if not email:
                email = staff.dzyx
            if not phone:
                phone = staff.bgdh
            if not mobile:
                mobile = staff.yddh
            if not name:
                name = staff.xm
    # 未填写密码时生成高强度随机密码，禁止使用工号/用户名作为默认密码
    password = body.password or generate_random_password()
    if email and db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="邮箱已存在")
    user = User(
        username=body.username,
        password_hash=hash_password(password),
        role=body.role,
        email=email,
        gh=body.gh,
        name=name,
        department_id=target_dept_id,
        phone=phone,
        mobile=mobile,
        gender=body.gender,
        user_type=body.user_type or "internal",
        company=body.company,
        contact_person=body.contact_person,
        notes=body.notes,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    # 多角色设置：优先 role_ids，兼容旧 role 字段
    set_user_roles(db, user, role_ids=body.role_ids, role_codes=[body.role] if not body.role_ids and body.role else None)
    db.refresh(user)
    return _user_out(user, db)


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, db: Session = Depends(get_db), admin=Depends(require_admin_or_dept)):
    user = db.query(User).get(user_id)
    scope = _accounts_scope(db, admin)
    if not user or not _user_in_accounts_scope(db, admin, user, scope):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    return _user_out(user, db)


@router.put("/{user_id}", response_model=UserOut)
def update_user(user_id: int, body: UserUpdate, db: Session = Depends(get_db), admin=Depends(require_admin)):
    user = db.query(User).get(user_id)
    scope = _accounts_scope(db, admin)
    if not user or not _user_in_accounts_scope(db, admin, user, scope):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    if scope == "self":
        # 本人范围：只能维护本人基础资料，不允许修改角色、部门或禁用自身
        if body.role_ids is not None:
            existing_ids = {r.id for r in get_user_roles(db, user)}
            try:
                new_ids = {int(i) for i in body.role_ids}
            except Exception:
                raise HTTPException(status_code=400, detail="角色参数格式不正确")
            if new_ids != existing_ids:
                raise HTTPException(status_code=403, detail="当前账号管理范围为本人，不允许修改角色")
        if body.role is not None:
            legacy = user.role.value if hasattr(user.role, "value") else str(user.role or "")
            if body.role != legacy:
                raise HTTPException(status_code=403, detail="当前账号管理范围为本人，不允许修改角色")
        if body.department_id is not None and body.department_id != user.department_id:
            raise HTTPException(status_code=403, detail="当前账号管理范围为本人，不允许调整所属部门")
        if body.is_active is False:
            raise HTTPException(status_code=403, detail="当前账号管理范围为本人，不允许禁用本人账号")
    else:
        if not _can_manage_target(db, admin, user, scope):
            raise HTTPException(status_code=403, detail="无权管理该账号（目标账号权限等级高于当前账号管理范围）")
        if body.department_id is not None and scope != "all":
            allowed_depts = _accounts_dept_ids(db, admin, scope) or set()
            if body.department_id not in allowed_depts:
                raise HTTPException(
                    status_code=403,
                    detail=f"只能将账号调整到{_ACCOUNTS_SCOPE_LABEL.get(scope, scope)}范围内",
                )
        role_codes = [body.role] if (body.role is not None and body.role_ids is None) else None
        if body.role_ids is not None or role_codes:
            _validate_assignable_roles(db, admin, scope, role_ids=body.role_ids, role_codes=role_codes)
    if body.email is not None:
        existing = db.query(User).filter(User.email == body.email, User.id != user_id).first()
        if existing:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="邮箱已被其他用户使用")
        user.email = body.email
    role_changed = False
    if body.role_ids is not None:
        role_changed = True
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.gh is not None:
        user.gh = body.gh
    if body.name is not None:
        user.name = body.name
    if body.department_id is not None:
        user.department_id = body.department_id
    if body.phone is not None:
        user.phone = body.phone
    if body.mobile is not None:
        user.mobile = body.mobile
    if body.gender is not None:
        user.gender = body.gender
    if body.user_type is not None:
        user.user_type = body.user_type
    if body.company is not None:
        user.company = body.company
    if body.contact_person is not None:
        user.contact_person = body.contact_person
    if body.notes is not None:
        user.notes = body.notes
    db.commit()
    if role_changed:
        set_user_roles(db, user, role_ids=body.role_ids)
    elif body.role is not None:
        set_user_roles(db, user, role_codes=[body.role])
    db.refresh(user)
    return _user_out(user, db)


@router.delete("/{user_id}")
def delete_user(user_id: int, db: Session = Depends(get_db), admin=Depends(require_admin)):
    user = db.query(User).get(user_id)
    scope = _accounts_scope(db, admin)
    if not user or not _user_in_accounts_scope(db, admin, user, scope):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    if not _can_manage_target(db, admin, user, scope):
        raise HTTPException(status_code=403, detail="无权删除该账号（超出当前账号管理范围或目标账号权限更高）")
    if scope == "self":
        raise HTTPException(status_code=403, detail="当前账号管理范围为本人，不允许删除账号")
    try:
        db.delete(user)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该用户有关联的业务数据，无法删除。请先禁用该用户，或将其关联数据转移后再删除。",
        )
    return {"message": "用户已删除"}


@router.post("/batch-delete")
def batch_delete_users(
    body: dict,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    """批量删除用户。"""
    ids = body.get("ids", [])
    if not ids:
        raise HTTPException(status_code=400, detail="请选择要删除的用户")
    scope = _accounts_scope(db, admin)
    deleted = 0
    errors = []
    for uid in ids:
        try:
            user = db.query(User).get(uid)
            if not user:
                continue
            if not _user_in_accounts_scope(db, admin, user, scope):
                errors.append(f"ID={uid}: 超出当前账号数据范围")
                continue
            if not _can_manage_target(db, admin, user, scope) or scope == "self":
                errors.append(f"{user.username}: 无权删除该账号")
                continue
            if user.id != admin.id:
                db.delete(user)
                db.commit()
                deleted += 1
            else:
                errors.append(f"{user.username}: 不能删除自己")
        except IntegrityError:
            db.rollback()
            errors.append(f"ID={uid}: 有关联数据无法删除")
    return {"message": f"成功删除 {deleted} 个用户", "deleted": deleted, "errors": errors}


@router.post("/batch-disable")
def batch_disable_users(
    body: dict,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    """批量禁用/启用用户。"""
    ids = body.get("ids", [])
    action = body.get("action", "disable")  # disable or enable
    if not ids:
        raise HTTPException(status_code=400, detail="请选择用户")
    new_state = 0 if action == "disable" else 1
    scope = _accounts_scope(db, admin)
    updated = 0
    errors = []
    for uid in ids:
        user = db.query(User).get(uid)
        if not user:
            continue
        if not _user_in_accounts_scope(db, admin, user, scope):
            errors.append(f"ID={uid}: 超出当前账号数据范围")
            continue
        if not _can_manage_target(db, admin, user, scope):
            errors.append(f"{user.username}: 无权管理该账号")
            continue
        if user.id != admin.id:
            user.is_active = bool(new_state)
            updated += 1
    db.commit()
    return {"message": f"成功{action} {updated} 个用户", "updated": updated, "errors": errors}


@router.put("/{user_id}/reset-password")
def reset_password(user_id: int, body: PasswordChange, db: Session = Depends(get_db), admin=Depends(require_admin)):
    """管理员重置其他用户的密码。"""
    user = db.query(User).get(user_id)
    scope = _accounts_scope(db, admin)
    if not user or not _user_in_accounts_scope(db, admin, user, scope):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    if not _can_manage_target(db, admin, user, scope):
        raise HTTPException(status_code=403, detail="无权重置该账号密码（目标账号权限等级高于当前账号管理范围）")
    if scope == "self":
        raise HTTPException(status_code=403, detail="当前账号管理范围为本人，请通过个人设置修改密码")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return {"message": "密码已重置"}
