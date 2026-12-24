"""用户个人偏好配置表（按用户保存界面配置，如虚拟机清单显示字段）。"""
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, UniqueConstraint, func
from app.database import Base


class UserPreference(Base):
    __tablename__ = "user_preferences"
    __table_args__ = (
        UniqueConstraint("user_id", "key", name="uq_user_pref_user_key"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    key = Column(String(64), nullable=False, index=True, comment="配置键")
    value = Column(Text, nullable=True, comment="JSON 字符串")
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
