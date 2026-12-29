"""系统状态 API。"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.api.deps import require_admin
from app.database import get_db
from app.services.scheduler_service import get_scheduler_status, update_job_interval
from app.services.alert_sms_service import (
    AliyunSmsError,
    get_sms_public_settings,
    save_sms_config,
    send_test_sms,
)

router = APIRouter(prefix="/system", tags=["系统"])


class UpdateIntervalBody(BaseModel):
    job_id: str
    interval_secs: int


@router.get("/scheduler-status")
def scheduler_status(_=Depends(require_admin)):
    """返回 APScheduler 运行状态和任务列表。"""
    return get_scheduler_status()


@router.put("/scheduler-interval")
def set_job_interval(body: UpdateIntervalBody, _=Depends(require_admin)):
    """修改定时任务的运行周期。"""
    if body.interval_secs < 10:
        raise HTTPException(status_code=400, detail="周期不能小于10秒")
    ok = update_job_interval(body.job_id, body.interval_secs)
    if not ok:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"message": f"任务 {body.job_id} 周期已修改为 {body.interval_secs} 秒"}


class AlertSmsConfigBody(BaseModel):
    access_key_id: str | None = None
    access_key_secret: str | None = None
    sign_name: str | None = None
    template_code: str | None = None
    template_content: str | None = None
    endpoint: str | None = None
    region_id: str | None = None
    clear_credentials: bool = False


class AlertSmsTestBody(BaseModel):
    phone: str = ""
    name: str = "测试用户"


@router.get("/alert-sms/config")
def get_alert_sms_config(
    db: Session = Depends(get_db),
    _=Depends(require_admin),
):
    """获取告警短信配置（Secret 永不回传，AccessKey 仅返回掩码）。"""
    return {"config": get_sms_public_settings(db)}


@router.put("/alert-sms/config")
def update_alert_sms_config(
    body: AlertSmsConfigBody,
    db: Session = Depends(get_db),
    _=Depends(require_admin),
):
    """保存阿里云短信 AccessKey、签名、模板等必要配置，凭据加密存储。"""
    try:
        config = save_sms_config(db, body.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"保存短信配置失败：{exc}")
    return {"message": "告警短信配置已保存", "config": config}


@router.post("/alert-sms/test")
def test_alert_sms(
    body: AlertSmsTestBody,
    db: Session = Depends(get_db),
    _=Depends(require_admin),
):
    """使用已保存的配置发送测试短信（会产生短信费用）。"""
    try:
        result = send_test_sms(db, body.phone, body.name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except AliyunSmsError as exc:
        raise HTTPException(status_code=502, detail=f"测试短信发送失败：{exc}")
    return {"message": "测试短信已提交，请检查手机是否收到", **result}
