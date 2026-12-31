"""CAS 统一身份认证路由。"""
from urllib.parse import urlencode, quote

from fastapi import APIRouter, Query, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.utils.security import create_access_token
from app.services import cas_service
from app.config import settings

router = APIRouter(prefix="/auth/cas", tags=["CAS 认证"])
CAS_REDIRECT_COOKIE = "ov_cas_redirect"


def _safe_frontend_redirect(value: str | None) -> str:
    """仅允许站内相对路径，防止开放重定向。"""
    text = str(value or "").strip()
    if not text or len(text) > 2000:
        return ""
    if not text.startswith("/") or text.startswith("//") or text.startswith("/\\"):
        return ""
    if "\r" in text or "\n" in text or "\\" in text:
        return ""
    if "://" in text:
        return ""
    return text


@router.get("/login")
def cas_login(redirect: str = Query(None, max_length=2000)):
    """重定向到 CAS 服务器登录页面（service 固定为系统配置，防止开放重定向/票据劫持）。

    若携带站内 redirect 路径，则临时写入 HttpOnly Cookie，CAS 回调成功后跳回原页面。
    """
    url = cas_service.get_login_url()
    resp = RedirectResponse(url=url)
    target = _safe_frontend_redirect(redirect)
    if target:
        resp.set_cookie(
            key=CAS_REDIRECT_COOKIE,
            value=quote(target, safe=""),
            max_age=600,
            httponly=True,
            samesite="lax",
            secure=settings.cas_service_url.startswith("https://"),
            path="/",
        )
    else:
        resp.delete_cookie(CAS_REDIRECT_COOKIE, path="/")
    return resp


@router.get("/callback")
def cas_callback(
    request: Request,
    ticket: str = Query(None),
    db: Session = Depends(get_db),
):
    """CAS 回调：验证 ticket，签发 JWT，重定向到前端（支持回到原访问页面）。"""
    frontend_url = settings.cas_service_url.rsplit("/api", 1)[0]
    raw_redirect = request.cookies.get(CAS_REDIRECT_COOKIE, "")
    try:
        from urllib.parse import unquote
        target = _safe_frontend_redirect(unquote(raw_redirect)) if raw_redirect else ""
    except Exception:
        target = ""

    def _redirect(url: str) -> RedirectResponse:
        rr = RedirectResponse(url=url)
        if CAS_REDIRECT_COOKIE in request.cookies:
            rr.delete_cookie(CAS_REDIRECT_COOKIE, path="/")
        return rr

    if not ticket:
        return _redirect(f"{frontend_url}/login?error=no_ticket")

    # 验证票据
    cas_username = cas_service.verify_ticket(ticket)
    if not cas_username:
        return _redirect(f"{frontend_url}/login?error=cas_failed")

    # 查找用户：仅按 username 或工号 gh 精确匹配，禁止按姓名匹配（避免重名账号被冒用）
    user = db.query(User).filter(User.username == cas_username).first()
    if not user:
        user = db.query(User).filter(User.gh == cas_username).first()

    safe_user = quote(cas_username or "", safe="")
    if not user:
        return _redirect(f"{frontend_url}/login?error=cas_unauthorized&user={safe_user}")
    if not user.is_active:
        return _redirect(f"{frontend_url}/login?error=cas_disabled&user={safe_user}")

    # 签发 JWT；若存在原访问页面则通过 redirect 参数带回前端
    token = create_access_token(data={"sub": str(user.id)})
    url = f"{frontend_url}/?cas_token={token}"
    if target:
        url += f"&redirect={quote(target, safe='')}"
    return _redirect(url)


@router.get("/logout")
def cas_logout():
    """重定向到 CAS 服务器登出页面（不接收任意外部跳转地址）。"""
    url = cas_service.get_logout_url()
    return RedirectResponse(url=url)
