from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User, UserRole
from app.utils.security import decode_access_token
from app.services.rbac_service import is_active_admin, is_active_admin_or_dept

security_scheme = HTTPBearer()


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security_scheme),
    db: Session = Depends(get_db),
) -> User:
    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的认证令牌")
    user_id = payload.get("sub")
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的认证令牌")
    user = db.query(User).filter(User.id == int(user_id)).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在或已禁用")
    return user


def require_admin(request: Request, current_user: User = Depends(get_current_user)) -> User:
    # RBAC 中间件已按当前角色权限校验通过时放行；未配置权限的系统管理员仍按当前角色兜底
    if getattr(request.state, "rbac_allowed", False):
        return current_user
    if not is_active_admin(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限")
    return current_user


def is_admin_or_dept(user) -> bool:
    """判断当前生效角色是否为管理员或部门管理员。"""
    return is_active_admin_or_dept(user)


def require_admin_or_dept(request: Request, current_user: User = Depends(get_current_user)) -> User:
    """需要管理员、部门管理员权限，或已通过 RBAC 对应菜单/操作授权。"""
    if getattr(request.state, "rbac_allowed", False):
        return current_user
    if not is_admin_or_dept(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员或部门管理员权限")
    return current_user
