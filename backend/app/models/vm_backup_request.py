"""虚拟机备份申请模型：记录“我的虚拟机”页面发起的备份申请与撤销。"""
from sqlalchemy import Column, Integer, String, DateTime, func
from app.database import Base


class VMBackupRequest(Base):
    __tablename__ = "vm_backup_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    vm_name = Column(String(255), unique=True, nullable=False, index=True, comment="虚拟机名称")
    requested_by = Column(Integer, nullable=True, index=True, comment="申请人")
    requested_by_name = Column(String(128), default="", comment="申请人姓名")
    requested_at = Column(DateTime, server_default=func.now(), nullable=False, comment="申请时间")
    status = Column(String(16), nullable=False, default="pending", index=True, comment="pending/revoked")
    revoked_by = Column(Integer, nullable=True, comment="撤销人")
    revoked_at = Column(DateTime, nullable=True, comment="撤销时间")
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
