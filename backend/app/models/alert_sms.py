"""告警短信模型：发送事件、事件关联告警、按接收人汇总的发送记录。"""
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, ForeignKey, Boolean, UniqueConstraint, func,
)
from sqlalchemy.orm import relationship
from app.database import Base


class AlertSmsEvent(Base):
    """一个发送时段内产生的新告警事件（即使总开关关闭也会生成）。"""
    __tablename__ = "alert_sms_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    period_key = Column(String(32), nullable=True, index=True, comment="发送时段标识，如 2026-12-29 12:00")
    trigger_type = Column(String(16), nullable=False, default="schedule", comment="schedule/manual")
    generated_at = Column(DateTime, server_default=func.now(), nullable=False, index=True)
    alert_count = Column(Integer, nullable=False, default=0)
    critical_count = Column(Integer, nullable=False, default=0)
    high_count = Column(Integer, nullable=False, default=0)
    middle_count = Column(Integer, nullable=False, default=0)
    low_count = Column(Integer, nullable=False, default=0)
    server_count = Column(Integer, nullable=False, default=0)
    recipient_count = Column(Integer, nullable=False, default=0)
    status = Column(String(24), nullable=False, default="pending", index=True)
    status_note = Column(String(512), default="")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    records = relationship("AlertSmsRecord", back_populates="event", cascade="all, delete-orphan")
    alerts = relationship("AlertSmsEventAlert", back_populates="event", cascade="all, delete-orphan")


class AlertSmsEventAlert(Base):
    """事件与告警关联表，唯一约束 alert_id 保证同一告警不会被重复统计/发送。"""
    __tablename__ = "alert_sms_event_alerts"
    __table_args__ = (
        UniqueConstraint("alert_id", name="uq_alert_sms_event_alert"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(Integer, ForeignKey("alert_sms_events.id", ondelete="CASCADE"), nullable=False, index=True)
    alert_id = Column(Integer, nullable=False)
    alert_uuid = Column(String(255), default="", index=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    event = relationship("AlertSmsEvent", back_populates="alerts")


class AlertSmsRecord(Base):
    """发送记录：同一事件内同一接收人只生成一条记录，可手动发送。"""
    __tablename__ = "alert_sms_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(Integer, ForeignKey("alert_sms_events.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    user_name = Column(String(128), default="")
    user_gh = Column(String(32), default="", index=True)
    mobile = Column(String(32), default="")
    department_id = Column(Integer, nullable=True)
    department_name = Column(String(256), default="")
    role_type = Column(String(64), default="", comment="管理员/负责人")
    server_count = Column(Integer, nullable=False, default=0)
    alert_count = Column(Integer, nullable=False, default=0)
    critical_count = Column(Integer, nullable=False, default=0)
    high_count = Column(Integer, nullable=False, default=0)
    middle_count = Column(Integer, nullable=False, default=0)
    low_count = Column(Integer, nullable=False, default=0)
    server_names = Column(Text, nullable=True)
    template_user = Column(String(64), default="")
    template_name = Column(String(128), default="")
    template_text = Column(String(128), default="")
    content_preview = Column(Text, nullable=True)
    status = Column(String(16), nullable=False, default="pending", index=True, comment="pending/sent/failed/skipped")
    status_reason = Column(String(512), default="")
    trigger_type = Column(String(16), nullable=False, default="pending", comment="auto/manual/pending")
    sent_at = Column(DateTime, nullable=True, index=True)
    request_id = Column(String(128), default="")
    biz_id = Column(String(128), default="")
    error_message = Column(String(1000), default="")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    event = relationship("AlertSmsEvent", back_populates="records")
