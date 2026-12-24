"""CAS 统一身份认证路由。"""
from urllib.parse import urlencode, quote

from fastapi import APIRouter, Query, Depends, HTTPException, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.utils.security import create_access_token
from app.services import cas_service
from app.config import settings

router = APIRouter(prefix="/auth/cas", tags=["CAS 认证"])


@router.get("/login")
def cas_login():
    """重定向到 CAS 服务器登录页面（service 固定为系统配置，防止开放重定向/票据劫持）。"""
    url = cas_service.get_login_url()
    return RedirectResponse(url=url)


@router.get("/callback")
def cas_callback(
    ticket: str = Query(None),
    db: Session = Depends(get_db),
):
    """CAS 回调：验证 ticket，签发 JWT，重定向到前端。"""
    frontend_url = settings.cas_service_url.rsplit("/api", 1)[0]

    if not ticket:
        return RedirectResponse(url=f"{frontend_url}/login?error=no_ticket")

    # 验证票据
    cas_username = cas_service.verify_ticket(ticket)
    if not cas_username:
        return RedirectResponse(url=f"{frontend_url}/login?error=cas_failed")

    # 查找用户：仅按 username 或工号 gh 精确匹配，禁止按姓名匹配（避免重名账号被冒用）
    user = db.query(User).filter(User.username == cas_username).first()
    if not user:
        user = db.query(User).filter(User.gh == cas_username).first()

    safe_user = quote(cas_username or "", safe="")
    if not user:
        return RedirectResponse(url=f"{frontend_url}/login?error=cas_unauthorized&user={safe_user}")
    if not user.is_active:
        return RedirectResponse(url=f"{frontend_url}/login?error=cas_disabled&user={safe_user}")

    # 签发 JWT
    token = create_access_token(data={"sub": str(user.id)})
    return RedirectResponse(url=f"{frontend_url}/?cas_token={token}")


@router.get("/logout")
def cas_logout():
    """重定向到 CAS 服务器登出页面（不接收任意外部跳转地址）。"""
    url = cas_service.get_logout_url()
    return RedirectResponse(url=url)
