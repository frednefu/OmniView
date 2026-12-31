"""虚拟机申请流程模型：供应链联系人（多联系人/多填报人）、申请单与流程日志。"""
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, func
from sqlalchemy.orm import relationship
from app.database import Base


class SupplyChainContact(Base):
    """供应链联系人：一家公司可对应多个联系人，每个联系人与填报人绑定。"""
    __tablename__ = "supply_chain_contacts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    supply_chain_id = Column(Integer, ForeignKey("supply_chains.id", ondelete="CASCADE"), nullable=True, index=True)
    company_name = Column(String(256), nullable=False, index=True, comment="供应链单位名称")
    contact_name = Column(String(64), nullable=False, comment="联系人姓名")
    contact_phone = Column(String(32), default="", comment="联系人电话")
    contact_dept = Column(String(256), default="", comment="联系人部门")
    remark = Column(String(512), default="", comment="备注")
    filer_user_id = Column(Integer, nullable=True, index=True, comment="填报人用户ID")
    filer_name = Column(String(128), default="", comment="填报人姓名")
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    supply_chain = relationship("SupplyChain")


class VMApplication(Base):
    """虚拟机申请单。"""
    __tablename__ = "vm_applications"

    id = Column(Integer, primary_key=True, autoincrement=True)
    application_no = Column(String(64), unique=True, nullable=False, index=True, comment="申请编号")
    applicant_id = Column(Integer, nullable=False, index=True, comment="申请人ID")
    applicant_name = Column(String(128), default="")
    applicant_gh = Column(String(32), default="")
    applicant_phone = Column(String(32), default="")
    applicant_dept_id = Column(Integer, nullable=True)
    applicant_dept_name = Column(String(256), default="")

    purpose = Column(Text, nullable=True, comment="虚拟机用途描述")
    system_id = Column(Integer, nullable=True, index=True, comment="业务系统ID")
    system_name = Column(String(256), default="", comment="业务系统名称")
    system_newly_created = Column(String(8), default="", comment="是否本次新增系统")
    system_snapshot = Column(Text, nullable=True, comment="业务系统快照JSON")

    supply_chain_id = Column(Integer, nullable=True, index=True)
    supply_chain_contact_id = Column(Integer, nullable=True)
    vendor_name = Column(String(256), default="")
    vendor_contact = Column(String(128), default="")
    vendor_phone = Column(String(32), default="")
    supply_chain_snapshot = Column(Text, nullable=True, comment="供应链联系人快照JSON")

    vm_role = Column(String(128), default="", comment="虚拟机在业务系统中的角色")
    cpu_cores = Column(Integer, nullable=True)
    memory_gb = Column(Integer, nullable=True)
    storage_json = Column(Text, nullable=True, comment="存储配置JSON: [{mount_point, capacity_gb}]")
    os_name = Column(String(128), default="")

    status = Column(String(24), nullable=False, default="submitted", index=True,
                    comment="submitted/hall_created/approving/approved/completed/rejected")
    status_note = Column(String(1024), default="")
    hall_url = Column(String(512), default="")
    hall_payload = Column(Text, nullable=True, comment="待推送办事大厅的数据JSON")
    hall_sent_at = Column(DateTime, nullable=True)
    hall_created_at = Column(DateTime, nullable=True)
    approved_at = Column(DateTime, nullable=True)
    rejected_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    vm_id = Column(Integer, nullable=True)
    vm_name = Column(String(255), nullable=True)
    assigned_at = Column(DateTime, nullable=True)
    assigned_by = Column(Integer, nullable=True)
    assigned_by_name = Column(String(128), default="")

    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    logs = relationship("VMApplicationLog", back_populates="application", cascade="all, delete-orphan",
                        order_by="VMApplicationLog.id")


class VMApplicationLog(Base):
    """申请流程审批/进度日志。"""
    __tablename__ = "vm_application_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    application_id = Column(Integer, ForeignKey("vm_applications.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(24), default="", comment="对应申请状态")
    action = Column(String(64), default="", comment="操作名称")
    remark = Column(Text, nullable=True, comment="说明/审批意见")
    operator_id = Column(Integer, nullable=True)
    operator_name = Column(String(128), default="")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    application = relationship("VMApplication", back_populates="logs")
