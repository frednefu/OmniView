"""虚拟机无需备份标记：用户对已备份虚拟机标记无需备份，由备份管理员处理撤销备份。"""
from sqlalchemy import Column, Integer, String, DateTime, func
from app.database import Base


class VMBackupExemption(Base):
    __tablename__ = "vm_backup_exemptions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    vm_name = Column(String(255), unique=True, nullable=False, index=True, comment="虚拟机名称")
    status = Column(String(16), nullable=False, default="pending", index=True,
                    comment="pending待处理/processed已撤销备份/cancelled已取消")
    marked_by = Column(Integer, nullable=True, index=True, comment="标记人")
    marked_by_name = Column(String(128), default="", comment="标记人姓名")
    marked_at = Column(DateTime, server_default=func.now(), nullable=False, comment="标记时间")
    processed_by = Column(Integer, nullable=True, comment="处理人")
    processed_by_name = Column(String(128), default="", comment="处理人姓名")
    processed_at = Column(DateTime, nullable=True, comment="处理时间")
    remark = Column(String(512), default="", comment="说明")
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
