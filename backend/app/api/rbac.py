"""RBAC 角色管理与授权管理 API。"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.models.rbac import Role, RolePermission, UserRole
from app.services.rbac_service import (
    PERMISSION_CATALOG, PERMISSION_KEYS, SCOPES,
    has_permission, get_user_roles, clear_permission_cache,
)

router = APIRouter(prefix="/rbac", tags=["角色与授权"])


def _require(db: Session, user: User, key: str, action: str = "view"):
    if not has_permission(db, user, key, action):
        raise HTTPException(status_code=403, detail=f"无「{key}」权限（{action}）")


class RoleBody(BaseModel):
    code: str = ""
    name: str = ""
    description: str = ""


class PermissionItem(BaseModel):
    permission_key: str
    can_view: bool = False
    can_edit: bool = False
    can_delete: bool = False
    data_scope: str = "self"


class RolePermissionsBody(BaseModel):
    permissions: list[PermissionItem] = []


def _role_dict(r: Role, user_count: int | None = None) -> dict:
    d = {
        "id": r.id, "code": r.code, "name": r.name,
        "description": r.description or "", "is_builtin": bool(r.is_builtin),
        "sort_order": r.sort_order or 100,
    }
    if user_count is not None:
        d["user_count"] = user_count
    return d


@router.get("/catalog")
def get_permission_catalog(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not (has_permission(db, user, "permission_manage", "view") or has_permission(db, user, "role_manage", "view")):
        raise HTTPException(status_code=403, detail="无权限查看授权目录")
    return {"items": PERMISSION_CATALOG, "scopes": list(SCOPES)}


@router.get("/roles")
def list_roles(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """角色列表（所有已登录用户可读取用于账号角色选择）。"""
    roles = db.query(Role).order_by(Role.sort_order, Role.id).all()
    counts = {}
    for (rid,) in db.query(UserRole.role_id).all():
        counts[rid] = counts.get(rid, 0) + 1
    return {"items": [_role_dict(r, counts.get(r.id, 0)) for r in roles]}


@router.post("/roles")
def create_role(
    body: RoleBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require(db, user, "role_manage", "edit")
    code = (body.code or "").strip().lower()
    name = (body.name or "").strip()
    if not code or not name:
        raise HTTPException(400, "角色编码和名称不能为空")
    if not code.replace("_", "").replace("-", "").isalnum():
        raise HTTPException(400, "角色编码仅支持字母、数字、下划线和短横线")
    if db.query(Role).filter(Role.code == code).first():
        raise HTTPException(409, "角色编码已存在")
    role = Role(code=code, name=name, description=body.description or "", is_builtin=False, sort_order=100)
    db.add(role)
    db.commit()
    db.refresh(role)
    return _role_dict(role, 0)


@router.put("/roles/{role_id}")
def update_role(
    role_id: int,
    body: RoleBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require(db, user, "role_manage", "edit")
    role = db.query(Role).filter(Role.id == role_id).first()
    if not role:
        raise HTTPException(404, "角色不存在")
    name = (body.name or "").strip()
    if name:
        role.name = name
    role.description = body.description or ""
    db.commit()
    clear_permission_cache()
    return _role_dict(role)


@router.delete("/roles/{role_id}")
def delete_role(
    role_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require(db, user, "role_manage", "delete")
    role = db.query(Role).filter(Role.id == role_id).first()
    if not role:
        raise HTTPException(404, "角色不存在")
    if role.is_builtin:
        raise HTTPException(400, "内置角色不允许删除")
    db.query(UserRole).filter(UserRole.role_id == role.id).delete(synchronize_session=False)
    db.query(RolePermission).filter(RolePermission.role_id == role.id).delete(synchronize_session=False)
    db.delete(role)
    db.commit()
    clear_permission_cache()
    return {"message": "角色已删除"}


@router.get("/roles/{role_id}/permissions")
def get_role_permissions(
    role_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not (has_permission(db, user, "permission_manage", "view") or has_permission(db, user, "role_manage", "view")):
        raise HTTPException(status_code=403, detail="无权限查看授权信息")
    role = db.query(Role).filter(Role.id == role_id).first()
    if not role:
        raise HTTPException(404, "角色不存在")
    rows = db.query(RolePermission).filter(RolePermission.role_id == role_id).all()
    data = {}
    for rp in rows:
        data[rp.permission_key] = {
            "view": bool(rp.can_view), "edit": bool(rp.can_edit),
            "delete": bool(rp.can_delete), "data_scope": rp.data_scope or "self",
        }
    return {"role": _role_dict(role), "permissions": data}


@router.put("/roles/{role_id}/permissions")
def save_role_permissions(
    role_id: int,
    body: RolePermissionsBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require(db, user, "permission_manage", "edit")
    role = db.query(Role).filter(Role.id == role_id).first()
    if not role:
        raise HTTPException(404, "角色不存在")
    valid_keys = set(PERMISSION_KEYS)
    db.query(RolePermission).filter(RolePermission.role_id == role_id).delete(synchronize_session=False)
    seen = set()
    for p in body.permissions:
        key = (p.permission_key or "").strip()
        if key not in valid_keys or key in seen:
            continue
        seen.add(key)
        scope = p.data_scope if p.data_scope in SCOPES else "self"
        if not (p.can_view or p.can_edit or p.can_delete):
            continue
        # 查看/编辑/删除相互独立；编辑或删除自动包含查看，但删除不再自动附带编辑
        can_edit = bool(p.can_edit)
        can_delete = bool(p.can_delete)
        can_view = bool(p.can_view) or can_edit or can_delete
        db.add(RolePermission(
            role_id=role_id, permission_key=key,
            can_view=can_view, can_edit=can_edit, can_delete=can_delete,
            data_scope=scope,
        ))
    db.commit()
    clear_permission_cache()
    return {"message": "授权已保存"}


@router.get("/users/{user_id}/roles")
def get_user_roles_api(
    user_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if user.id != user_id and not has_permission(db, user, "accounts", "view"):
        raise HTTPException(403, "无权限查看用户角色")
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(404, "用户不存在")
    if user.id != user_id:
        from app.api.users import _accounts_scope, _user_in_accounts_scope
        scope = _accounts_scope(db, user)
        if not _user_in_accounts_scope(db, user, target, scope):
            raise HTTPException(404, "用户不存在")
    roles = get_user_roles(db, target)
    return {"items": [{"id": r.id, "code": r.code, "name": r.name} for r in roles]}


class UserRolesBody(BaseModel):
    role_ids: list[int] = []


@router.put("/users/{user_id}/roles")
def set_user_roles_api(
    user_id: int,
    body: UserRolesBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require(db, user, "accounts", "edit")
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(404, "用户不存在")
    from app.api.users import (
        _accounts_scope, _user_in_accounts_scope, _can_manage_target, _validate_assignable_roles,
    )
    scope = _accounts_scope(db, user)
    if not _user_in_accounts_scope(db, user, target, scope):
        raise HTTPException(404, "用户不存在")
    if not _can_manage_target(db, user, target, scope):
        raise HTTPException(403, "无权管理该账号（目标账号权限等级高于当前账号管理范围）")
    if scope == "self":
        raise HTTPException(403, "当前账号管理范围为本人，不允许修改角色")
    _validate_assignable_roles(db, user, scope, role_ids=body.role_ids)
    if user.id == user_id and target.role.value == "admin":
        raise HTTPException(400, "不能修改自己的角色，避免失去管理员权限")
    db.query(UserRole).filter(UserRole.user_id == user_id).delete(synchronize_session=False)
    roles = db.query(Role).filter(Role.id.in_([int(i) for i in body.role_ids])).all() if body.role_ids else []
    if not roles:
        default_role = db.query(Role).filter(Role.code == "user").first()
        roles = [default_role] if default_role else []
    for r in roles:
        db.add(UserRole(user_id=user_id, role_id=r.id))
    codes = [r.code for r in roles]
    from app.models.user import UserRole as LegacyUserRole
    if "admin" in codes:
        target.role = LegacyUserRole.admin
    elif "dept_admin" in codes:
        target.role = LegacyUserRole.dept_admin
    else:
        target.role = LegacyUserRole.user
    db.commit()
    clear_permission_cache()
    return {"message": "用户角色已更新", "roles": [{"id": r.id, "code": r.code, "name": r.name} for r in roles]}
