"""系统配置键值表（如待办任务快捷链接）。"""
from sqlalchemy import Column, String, Text, DateTime, func
from app.database import Base


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key = Column(String(64), primary_key=True)
    value = Column(Text, default="")
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
