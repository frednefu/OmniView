"""系统运维 — 告警短信（规则、事件、发送记录与手动发送）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.api.deps import get_current_user
from app.models.alert_sms import AlertSmsRecord
from app.services.alert_sms_service import (
    AliyunSmsError,
    get_event_detail,
    get_overview,
    get_rules_public,
    list_events,
    list_records,
    manual_send_record,
    save_rules,
    serialize_record,
)

router = APIRouter(prefix="/ops/alert-sms", tags=["告警短信"])


class RulesBody(BaseModel):
    enabled: bool | None = None
    daily_count: int | None = None
    start_hour: int | None = None
    end_hour: int | None = None
    department_ids: list[int] | None = None
    send_to_manager: bool | None = None
    send_to_owner: bool | None = None
    template_content: str | None = None


@router.get("/overview")
def alert_sms_overview(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """告警短信概览：事件/发送数量、规则与调度时间、短信配置状态。"""
    return get_overview(db)


@router.get("/rules")
def alert_sms_rules(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return {"rules": get_rules_public(db)}


@router.put("/rules")
def update_alert_sms_rules(
    body: RulesBody,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """保存告警短信发送规则（开关、每天次数、时段、部门范围、接收人范围）。"""
    try:
        save_rules(db, body.model_dump(exclude_unset=True, exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"message": "告警短信发送规则已保存", "rules": get_rules_public(db)}


@router.get("/events")
def alert_sms_events(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    status: str = Query("", max_length=24),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """告警短信事件列表（每个发送时段的新告警汇总）。"""
    return list_events(db, page, size, status)


@router.get("/events/{event_id}")
def alert_sms_event_detail(
    event_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    data = get_event_detail(db, event_id)
    if not data:
        raise HTTPException(status_code=404, detail="发送事件不存在")
    return data


@router.get("/records")
def alert_sms_records(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    status: str = Query("", max_length=16),
    event_id: int | None = Query(None),
    search: str = Query("", max_length=256),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """告警短信发送记录列表。"""
    return list_records(db, page, size, status, event_id, search)


@router.get("/records/{record_id}")
def alert_sms_record_detail(
    record_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    record = db.query(AlertSmsRecord).filter(AlertSmsRecord.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="发送记录不存在")
    return serialize_record(record)


@router.post("/records/{record_id}/send")
def send_alert_sms_record(
    record_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """手动发送指定发送记录（总开关关闭时也可手动发送，已发送记录不重复发送）。"""
    try:
        record = manual_send_record(db, record_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except AliyunSmsError as exc:
        raise HTTPException(status_code=502, detail=f"短信发送失败：{exc}")
    return {"message": "短信已发送", "record": record}
