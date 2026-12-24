"""用户个人偏好配置 API（每个用户独立保存，互不影响）。"""
import json
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.models.user_preference import UserPreference

router = APIRouter(prefix="/preferences", tags=["用户偏好"])

_KEY_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
_MAX_VALUE_LEN = 65535


def _check_key(key: str):
    if not _KEY_RE.match(key or ""):
        raise HTTPException(status_code=400, detail="配置键格式不合法")


class PreferenceBody(BaseModel):
    value: Any = None


@router.get("/{key}")
def get_preference(
    key: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """读取当前用户的指定偏好配置；未配置返回 value=None。"""
    _check_key(key)
    row = db.query(UserPreference).filter(
        UserPreference.user_id == current_user.id,
        UserPreference.key == key,
    ).first()
    if not row or not row.value:
        return {"key": key, "value": None}
    try:
        value = json.loads(row.value)
    except Exception:
        value = None
    return {"key": key, "value": value}


@router.put("/{key}")
def save_preference(
    key: str,
    body: PreferenceBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """保存当前用户的偏好配置（仅影响当前登录用户）。"""
    _check_key(key)
    raw = json.dumps(body.value, ensure_ascii=False)
    if len(raw) > _MAX_VALUE_LEN:
        raise HTTPException(status_code=400, detail="配置内容过大")
    row = db.query(UserPreference).filter(
        UserPreference.user_id == current_user.id,
        UserPreference.key == key,
    ).first()
    if row:
        row.value = raw
    else:
        db.add(UserPreference(user_id=current_user.id, key=key, value=raw))
    db.commit()
    return {"key": key, "value": body.value, "message": "配置已保存"}
