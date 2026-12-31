"""虚拟机申请办事流程服务。

包含：
- 虚拟机申请参数配置（CPU/内存/存储容量/操作系统）
- 供应链公司 + 联系人 + 填报人组合数据
- 我的申请：发起申请、保存业务系统/供应链关联、待推送办事大厅数据
- 虚拟机运维：流程进度维护、分配新建虚拟机并完成认领
"""
from __future__ import annotations

import json
import re
import uuid
from collections import defaultdict
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.department import Department
from app.models.info_system import InfoSystem, SupplyChain
from app.models.system_setting import SystemSetting
from app.models.user import User
from app.models.vm_application import SupplyChainContact, VMApplication, VMApplicationLog
from app.models.vm_backup_request import VMBackupRequest
from app.models.vm_inventory import VMInventory
from app.models.asset_inventory import AssetInventory
from app.services.alert_sms_service import expand_department_ids
from app.services.rbac_service import get_unit_dept_ids, get_data_scope, get_scope_visible_dept_ids

KEY_VM_APPLY_CONFIG = "vm_apply_config"
DEFAULT_APPLY_VM_URL = "https://my.nefu.edu.cn/default/index.html#/itemDetail?wid=1366715242959224832"

DEFAULT_VM_APPLY_CONFIG = {
    "cpu_options": [1, 2, 4, 8, 16],
    "memory_options": [1, 2, 4, 8, 16],
    "storage_options": [10, 20, 50, 100, 500],
    "os_options": ["openEuler（欧拉）", "Anolis（龙蜥）", "Windows Server 2016"],
}
ROLE_OPTIONS = ["前端", "中间件", "数据库", "负载均衡", "存储", "安全", "备份", "监控", "其他"]

STATUS_LABELS = {
    "submitted": "发起申请",
    "hall_created": "办事大厅创建流程",
    "approving": "审批中",
    "approved": "审批通过",
    "completed": "已办结",
    "rejected": "已驳回",
    "withdrawn": "已撤销",
}
STATUS_ORDER = ["submitted", "hall_created", "approving", "approved", "completed"]
STATUS_ACTIONS = {
    "submitted": "发起申请",
    "hall_created": "办事大厅创建流程",
    "approving": "进入审批",
    "approved": "审批通过",
    "completed": "办结",
    "rejected": "审批驳回",
    "withdrawn": "撤销申请",
}


def _iso(dt) -> str | None:
    return dt.isoformat() if dt else None


def _read_setting(db: Session, key: str) -> str:
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    return (row.value or "") if row else ""


def _write_setting(db: Session, key: str, value: str):
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    if row:
        row.value = value
    else:
        db.add(SystemSetting(key=key, value=value))


# ── 申请参数配置 ──

def _clean_int_options(values, lo: int, hi: int, label: str) -> list[int]:
    out = []
    for item in values or []:
        try:
            n = int(item)
        except (TypeError, ValueError):
            raise ValueError(f"{label}选项必须为整数")
        if n < lo or n > hi:
            raise ValueError(f"{label}选项需在 {lo}-{hi} 之间")
        if n not in out:
            out.append(n)
    if not out:
        raise ValueError(f"{label}选项不能为空")
    out.sort()
    return out


def get_vm_apply_config(db: Session) -> dict:
    raw = _read_setting(db, KEY_VM_APPLY_CONFIG)
    data = {}
    if raw:
        try:
            data = json.loads(raw)
        except Exception:
            data = {}
    cfg = {}
    for key in ("cpu_options", "memory_options", "storage_options"):
        vals = data.get(key)
        try:
            cleaned = _clean_int_options(vals, 1, 100000, key) if vals else DEFAULT_VM_APPLY_CONFIG[key]
        except ValueError:
            cleaned = DEFAULT_VM_APPLY_CONFIG[key]
        cfg[key] = cleaned
    os_opts = data.get("os_options")
    if isinstance(os_opts, list):
        cleaned_os = []
        for item in os_opts:
            text = str(item or "").strip()
            if text and len(text) <= 100 and text not in cleaned_os:
                cleaned_os.append(text)
        cfg["os_options"] = cleaned_os or list(DEFAULT_VM_APPLY_CONFIG["os_options"])
    else:
        cfg["os_options"] = list(DEFAULT_VM_APPLY_CONFIG["os_options"])
    cfg["role_options"] = list(ROLE_OPTIONS)
    return cfg


def save_vm_apply_config(db: Session, body: dict) -> dict:
    cpu_options = _clean_int_options(body.get("cpu_options"), 1, 512, "CPU核数")
    memory_options = _clean_int_options(body.get("memory_options"), 1, 4096, "内存大小")
    storage_options = _clean_int_options(body.get("storage_options"), 1, 1000000, "存储容量")
    raw_os = body.get("os_options") or []
    os_options = []
    if not isinstance(raw_os, list):
        raise ValueError("操作系统选项格式不正确")
    for item in raw_os:
        text = str(item or "").strip()
        if not text:
            continue
        if len(text) > 100:
            raise ValueError("操作系统名称过长（最多 100 个字符）")
        if text not in os_options:
            os_options.append(text)
    if not os_options:
        raise ValueError("操作系统选项不能为空")
    if len(os_options) > 30 or len(cpu_options) > 30 or len(memory_options) > 30 or len(storage_options) > 30:
        raise ValueError("每个配置项最多 30 个选项")
    cfg = {
        "cpu_options": cpu_options,
        "memory_options": memory_options,
        "storage_options": storage_options,
        "os_options": os_options,
    }
    _write_setting(db, KEY_VM_APPLY_CONFIG, json.dumps(cfg, ensure_ascii=False))
    db.commit()
    return get_vm_apply_config(db)


# ── 供应链联系人（公司-联系人-填报人） ──

def _user_name_map(db: Session, ids: set[int]) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: (u.name or u.username or "") for u in db.query(User).filter(User.id.in_(ids)).all()}


def _make_combo(company: SupplyChain, contact: SupplyChainContact | None, filer_name: str) -> dict:
    if contact is not None:
        contact_id = contact.id
        contact_name = contact.contact_name or ""
        contact_phone = contact.contact_phone or ""
        contact_dept = contact.contact_dept or ""
        filer_user_id = contact.filer_user_id
        filer_name = contact.filer_name or filer_name
        source = "contact"
    else:
        contact_id = None
        contact_name = company.security_contact or ""
        contact_phone = company.security_phone or ""
        contact_dept = ""
        filer_user_id = company.created_by
        source = "legacy"
    label = company.company_name
    if contact_name:
        label += f" - {contact_name}"
    if contact_phone:
        label += f"（{contact_phone}）"
    else:
        label += "（暂无联系电话）"
    return {
        "company_id": company.id,
        "company_name": company.company_name,
        "contact_id": contact_id,
        "contact_name": contact_name,
        "contact_phone": contact_phone,
        "contact_dept": contact_dept,
        "filer_user_id": filer_user_id,
        "filer_name": filer_name or "",
        "source": source,
        "display": label,
    }


def get_supply_chain_combos(db: Session) -> list[dict]:
    companies = db.query(SupplyChain).order_by(SupplyChain.company_name.asc(), SupplyChain.id.asc()).all()
    child_rows = db.query(SupplyChainContact).order_by(SupplyChainContact.id.asc()).all()
    by_company_id = defaultdict(list)
    by_company_name = defaultdict(list)
    for c in child_rows:
        if c.supply_chain_id:
            by_company_id[c.supply_chain_id].append(c)
        if c.company_name:
            by_company_name[c.company_name.strip()].append(c)
    creator_ids = {c.created_by for c in companies if c.created_by} | {c.claimed_by for c in companies if c.claimed_by}
    creator_names = _user_name_map(db, creator_ids)
    combos = []
    for company in companies:
        contacts = by_company_id.get(company.id) or by_company_name.get((company.company_name or "").strip()) or []
        for ct in contacts:
            filer = ct.filer_name or creator_names.get(ct.filer_user_id, "")
            combos.append(_make_combo(company, ct, filer))
        legacy_contact = (company.security_contact or "").strip()
        legacy_phone = (company.security_phone or "").strip()
        if legacy_contact or legacy_phone:
            # 保留历史主联系人（若尚未被同联系人/电话的子表记录覆盖）
            duplicated = any(
                (ct.contact_name or "").strip() == legacy_contact
                and (ct.contact_phone or "").strip() == legacy_phone
                for ct in contacts
            )
            if not duplicated:
                filer = creator_names.get(company.created_by) or creator_names.get(company.claimed_by, "")
                combos.append(_make_combo(company, None, filer))
    combos.sort(key=lambda x: ((x.get("company_name") or "").lower(), (x.get("contact_name") or "").lower(), x.get("contact_id") or 0))
    return combos


def get_supply_chain_companies(db: Session) -> list[dict]:
    companies = db.query(SupplyChain).order_by(SupplyChain.company_name.asc()).all()
    child_counts = defaultdict(int)
    for c in db.query(SupplyChainContact.supply_chain_id).all():
        if c[0]:
            child_counts[c[0]] += 1
    out = []
    for c in companies:
        out.append({
            "id": c.id,
            "company_name": c.company_name,
            "contact_count": child_counts.get(c.id, 0),
        })
    return out


def add_supply_chain_contact(db: Session, user: User, body: dict) -> dict:
    contact_name = str(body.get("contact_name") or "").strip()
    contact_phone = str(body.get("contact_phone") or "").strip()
    contact_dept = str(body.get("contact_dept") or "").strip()
    remark = str(body.get("remark") or "").strip()
    company_id = body.get("company_id")
    company_name = str(body.get("company_name") or "").strip()
    if not contact_name:
        raise ValueError("请填写供应链联系人姓名")
    if len(contact_name) > 64:
        raise ValueError("联系人姓名过长（最多 64 个字符）")
    if contact_phone and len(contact_phone) > 32:
        raise ValueError("联系电话过长（最多 32 个字符）")
    company = None
    if company_id:
        try:
            company = db.query(SupplyChain).filter(SupplyChain.id == int(company_id)).first()
        except (TypeError, ValueError):
            company = None
    if company is None and company_name:
        company = db.query(SupplyChain).filter(SupplyChain.company_name == company_name).first()
    if company is None:
        if not company_name:
            raise ValueError("请选择或填写供应链单位名称")
        if len(company_name) > 256:
            raise ValueError("供应链单位名称过长")
        company = SupplyChain(
            company_name=company_name,
            security_contact=contact_name,
            security_phone=contact_phone,
            security_dept=contact_dept or None,
            remark=remark or None,
            created_by=user.id,
            claimed_by=user.id,
            claimed_at=datetime.now(),
        )
        db.add(company)
        db.flush()
    # 同一填报人、同一公司、同一联系人/电话视为重复，避免重复添加
    existing = db.query(SupplyChainContact).filter(
        SupplyChainContact.supply_chain_id == company.id,
        SupplyChainContact.contact_name == contact_name,
        SupplyChainContact.contact_phone == contact_phone,
        SupplyChainContact.filer_user_id == user.id,
    ).first()
    if existing:
        filer_name = existing.filer_name or user.name or user.username or ""
        combo = _make_combo(company, existing, filer_name)
        return {"contact": combo, "message": "该联系人已存在，无需重复添加", "existed": True}
    contact = SupplyChainContact(
        supply_chain_id=company.id,
        company_name=company.company_name,
        contact_name=contact_name,
        contact_phone=contact_phone,
        contact_dept=contact_dept,
        remark=remark,
        filer_user_id=user.id,
        filer_name=user.name or user.username or "",
        created_by=user.id,
    )
    db.add(contact)
    # 新公司或原公司无联系人信息时同步为默认主联系人（兼容供应链维护列表展示）
    if not (company.security_contact or "").strip():
        company.security_contact = contact_name
    if not (company.security_phone or "").strip():
        company.security_phone = contact_phone
    db.commit()
    db.refresh(contact)
    combo = _make_combo(company, contact, contact.filer_name or "")
    return {"contact": combo, "message": "供应链联系人已添加", "existed": False}


def _resolve_supply_chain(db: Session, body: dict) -> dict:
    """解析申请关联的供应链单位与联系人（支持子表联系人、历史主联系人）。"""
    contact_id = body.get("supply_chain_contact_id")
    company_id = body.get("supply_chain_id")
    vendor_name = str(body.get("vendor_name") or "").strip()
    vendor_contact = str(body.get("vendor_contact") or "").strip()
    vendor_phone = str(body.get("vendor_phone") or "").strip()
    company = None
    contact = None
    if contact_id:
        try:
            contact = db.query(SupplyChainContact).filter(SupplyChainContact.id == int(contact_id)).first()
        except (TypeError, ValueError):
            contact = None
        if contact:
            company = db.query(SupplyChain).filter(SupplyChain.id == contact.supply_chain_id).first()
            if not company:
                company = db.query(SupplyChain).filter(SupplyChain.company_name == contact.company_name).first()
            if not company:
                raise ValueError("供应链单位不存在")
            return {
                "company": company,
                "contact": contact,
                "vendor_name": company.company_name,
                "vendor_contact": contact.contact_name,
                "vendor_phone": contact.contact_phone or "",
                "filer_name": contact.filer_name or "",
            }
        # 原联系人可能因供应链维护编辑/替换而被删除，继续按单位 + 联系人信息重新匹配，避免直接报错
    if company_id:
        try:
            company = db.query(SupplyChain).filter(SupplyChain.id == int(company_id)).first()
        except (TypeError, ValueError):
            company = None
    if company is None and vendor_name:
        company = db.query(SupplyChain).filter(SupplyChain.company_name == vendor_name).first()
    if company is None:
        return None
    children = db.query(SupplyChainContact).filter(
        SupplyChainContact.supply_chain_id == company.id
    ).order_by(SupplyChainContact.id.asc()).all()
    matched = None
    if vendor_contact:
        matched = next(
            (c for c in children if (c.contact_name or "") == vendor_contact
             and (not vendor_phone or (c.contact_phone or "") == vendor_phone)), None
        )
        if matched is None:
            matched = next((c for c in children if (c.contact_name or "") == vendor_contact), None)
    if matched is not None:
        return {
            "company": company,
            "contact": matched,
            "vendor_name": company.company_name,
            "vendor_contact": matched.contact_name or vendor_contact,
            "vendor_phone": matched.contact_phone or vendor_phone or "",
            "filer_name": matched.filer_name or "",
        }
    # 无子表联系人或原联系人已变更：兼容历史主联系人
    legacy_contact = (company.security_contact or "").strip()
    legacy_phone = (company.security_phone or "").strip()
    if vendor_contact and legacy_contact and vendor_contact == legacy_contact:
        return {
            "company": company,
            "contact": None,
            "vendor_name": company.company_name,
            "vendor_contact": legacy_contact,
            "vendor_phone": vendor_phone or legacy_phone,
            "filer_name": "",
        }
    if not vendor_contact:
        if children:
            first = children[0]
            return {
                "company": company,
                "contact": first,
                "vendor_name": company.company_name,
                "vendor_contact": first.contact_name or "",
                "vendor_phone": first.contact_phone or "",
                "filer_name": first.filer_name or "",
            }
        vendor_contact = legacy_contact
        vendor_phone = vendor_phone or legacy_phone
    if not vendor_contact:
        raise ValueError("请选择或填写供应链联系人")
    return {
        "company": company,
        "contact": None,
        "vendor_name": company.company_name,
        "vendor_contact": vendor_contact,
        "vendor_phone": vendor_phone or "",
        "filer_name": "",
    }


# ── 信息系统 ──

def _user_dept_ids(db: Session, user: User) -> set[int]:
    """用户可选择的业务系统部门范围：本人所在部门子树 + 所属二级单位（与信息系统维护新增默认归属一致）。"""
    if not getattr(user, "department_id", None):
        return set()
    dept_ids = expand_department_ids(db, [user.department_id]) or {user.department_id}
    try:
        unit_ids = get_unit_dept_ids(db, user) or set()
        dept_ids |= unit_ids
    except Exception:
        pass
    return dept_ids


def get_department_systems(db: Session, user: User) -> list[dict]:
    """当前用户所在部门（含下级部门）的全部信息系统。"""
    dept_ids = _user_dept_ids(db, user)
    gh = str(user.gh or user.id)
    q = db.query(InfoSystem)
    if dept_ids:
        from sqlalchemy import or_
        q = q.filter(or_(
            InfoSystem.dept_id.in_(list(dept_ids)),
            InfoSystem.manager_gh == gh,
        ))
    else:
        from sqlalchemy import or_
        q = q.filter(or_(
            InfoSystem.manager_gh == gh,
            InfoSystem.created_by == user.id,
            InfoSystem.claimed_by == user.id,
        ))
    rows = q.order_by(InfoSystem.system_name.asc(), InfoSystem.id.asc()).all()
    depts = {d.id: d.dwmc for d in db.query(Department).filter(Department.id.in_(list(dept_ids))).all()} if dept_ids else {}
    return [{
        "id": r.id,
        "system_name": r.system_name or "",
        "system_type": r.system_type or "",
        "sub_type": r.sub_type or "",
        "dept_id": r.dept_id,
        "dept_name": depts.get(r.dept_id, "") or r.dept_name or "",
        "vendor_name": r.vendor_name or "",
        "vendor_contact": r.vendor_contact or "",
        "vendor_phone": r.vendor_phone or "",
        "product_name": r.product_name or "",
        "product_version": r.product_version or "",
        "manager_name": r.manager_name or "",
        "manager_gh": r.manager_gh or "",
        "domain": r.domain or "",
        "ip_address": r.ip_address or "",
    } for r in rows]


def _system_belongs_to_user(db: Session, user: User, system: InfoSystem) -> bool:
    dept_ids = _user_dept_ids(db, user)
    gh = str(user.gh or user.id)
    if system.dept_id in dept_ids:
        return True
    if str(system.manager_gh or "") == gh:
        return True
    return bool(system.created_by == user.id or system.claimed_by == user.id)


def create_application_system(db: Session, user: User, body: dict) -> dict:
    system_name = str(body.get("system_name") or "").strip()
    if not system_name:
        raise ValueError("请填写信息系统名称")
    if len(system_name) > 256:
        raise ValueError("信息系统名称过长（最多 256 个字符）")
    dept = db.query(Department).get(user.department_id) if user.department_id else None
    dept_id = user.department_id
    dup = db.query(InfoSystem).filter(InfoSystem.system_name == system_name)
    if dept_id:
        dup = dup.filter(InfoSystem.dept_id == dept_id)
    if dup.first():
        raise ValueError("本部门已存在同名信息系统，请直接选择")

    sc = _resolve_supply_chain(db, body)
    if not sc:
        raise ValueError("请选择信息系统对应的供应链单位及联系人；如不存在请先添加供应链信息")
    vendor_name = sc["vendor_name"]
    vendor_contact = sc["vendor_contact"]
    vendor_phone = sc["vendor_phone"]

    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    asset_id = f"IS-{ts}-{uuid.uuid4().hex[:8]}"
    while db.query(InfoSystem).filter(InfoSystem.asset_id == asset_id).first():
        asset_id = f"IS-{ts}-{uuid.uuid4().hex[:8]}"
    gh = str(user.gh or user.id)
    sys = InfoSystem(
        asset_id=asset_id,
        system_name=system_name,
        system_type=str(body.get("system_type") or "").strip() or "业务系统",
        sub_type=str(body.get("sub_type") or "").strip() or None,
        org_name="东北林业大学",
        dept_id=dept_id,
        dept_name=dept.dwmc if dept else "",
        contact=user.name or user.username or "",
        contact_phone=user.phone or user.mobile or "",
        manager_name=user.name or user.username or "",
        manager_gh=gh,
        owner_name=user.name or user.username or "",
        owner_gh=gh,
        vendor_name=vendor_name,
        vendor_contact=vendor_contact,
        vendor_phone=vendor_phone,
        product_name=str(body.get("product_name") or "").strip() or None,
        product_version=str(body.get("product_version") or "").strip() or None,
        source_type="虚拟机申请",
        fill_type="手动",
        remark=str(body.get("remark") or "").strip() or "由虚拟机申请流程创建",
        created_by=user.id,
        claimed_by=user.id,
        claimed_at=datetime.now(),
    )
    db.add(sys)
    db.commit()
    db.refresh(sys)
    return {
        "id": sys.id,
        "system_name": sys.system_name,
        "dept_id": sys.dept_id,
        "dept_name": dept.dwmc if dept else "",
        "vendor_name": vendor_name,
        "vendor_contact": vendor_contact,
        "vendor_phone": vendor_phone,
        "manager_name": sys.manager_name or "",
        "manager_gh": sys.manager_gh or "",
    }


# ── 申请单序列化 ──

def _load_json(text, default):
    if not text:
        return default
    try:
        return json.loads(text)
    except Exception:
        return default


def serialize_log(log: VMApplicationLog) -> dict:
    return {
        "id": log.id,
        "application_id": log.application_id,
        "status": log.status or "",
        "status_label": STATUS_LABELS.get(log.status or "", log.status or ""),
        "action": log.action or "",
        "remark": log.remark or "",
        "operator_id": log.operator_id,
        "operator_name": log.operator_name or "",
        "created_at": _iso(log.created_at),
    }


def serialize_application(app: VMApplication, include_logs: bool = False) -> dict:
    data = {
        "id": app.id,
        "application_no": app.application_no,
        "applicant_id": app.applicant_id,
        "applicant_name": app.applicant_name or "",
        "applicant_gh": app.applicant_gh or "",
        "applicant_phone": app.applicant_phone or "",
        "applicant_dept_id": app.applicant_dept_id,
        "applicant_dept_name": app.applicant_dept_name or "",
        "purpose": app.purpose or "",
        "system_id": app.system_id,
        "system_name": app.system_name or "",
        "system_newly_created": (app.system_newly_created or "") == "1",
        "system_snapshot": _load_json(app.system_snapshot, {}),
        "supply_chain_id": app.supply_chain_id,
        "supply_chain_contact_id": app.supply_chain_contact_id,
        "vendor_name": app.vendor_name or "",
        "vendor_contact": app.vendor_contact or "",
        "vendor_phone": app.vendor_phone or "",
        "supply_chain_snapshot": _load_json(app.supply_chain_snapshot, {}),
        "vm_role": app.vm_role or "",
        "cpu_cores": app.cpu_cores,
        "memory_gb": app.memory_gb,
        "storage": _load_json(app.storage_json, []),
        "os_name": app.os_name or "",
        "status": app.status or "submitted",
        "status_label": STATUS_LABELS.get(app.status or "submitted", app.status or ""),
        "status_note": app.status_note or "",
        "hall_url": app.hall_url or "",
        "hall_sent_at": _iso(app.hall_sent_at),
        "hall_created_at": _iso(app.hall_created_at),
        "approved_at": _iso(app.approved_at),
        "rejected_at": _iso(app.rejected_at),
        "completed_at": _iso(app.completed_at),
        "vm_id": app.vm_id,
        "vm_name": app.vm_name or "",
        "assigned_at": _iso(app.assigned_at),
        "assigned_by_name": app.assigned_by_name or "",
        "created_at": _iso(app.created_at),
        "updated_at": _iso(app.updated_at),
    }
    if include_logs:
        logs = db_logs = None
        try:
            logs = [serialize_log(l) for l in app.logs]
        except Exception:
            logs = []
        data["logs"] = logs
    return data


def _add_log(db: Session, app: VMApplication, status: str, action: str, remark: str,
             operator_id: int | None = None, operator_name: str = ""):
    db.add(VMApplicationLog(
        application_id=app.id,
        status=status,
        action=action,
        remark=remark,
        operator_id=operator_id,
        operator_name=operator_name or "",
    ))


def get_apply_vm_url(db: Session) -> str:
    val = _read_setting(db, "apply_vm_url").strip()
    return val or DEFAULT_APPLY_VM_URL


# ── 发起申请 / 我的申请 ──

def _validate_vm_application_payload(db: Session, user: User, body: dict) -> dict:
    cfg = get_vm_apply_config(db)
    purpose = str(body.get("purpose") or "").strip()
    if not purpose:
        raise ValueError("请填写虚拟机用途描述")
    if len(purpose) > 2000:
        raise ValueError("虚拟机用途描述过长（最多 2000 个字符）")

    system_id = body.get("system_id")
    if not system_id:
        raise ValueError("请选择虚拟机运行的业务系统")
    try:
        system = db.query(InfoSystem).filter(InfoSystem.id == int(system_id)).first()
    except (TypeError, ValueError):
        system = None
    if not system:
        raise ValueError("业务系统不存在")
    if not _system_belongs_to_user(db, user, system):
        raise ValueError("只能选择本部门的信息系统")

    sc = _resolve_supply_chain(db, body)
    if not sc:
        sc = _resolve_supply_chain(db, {
            "vendor_name": system.vendor_name,
            "vendor_contact": system.vendor_contact,
            "vendor_phone": system.vendor_phone,
        })
    if not sc:
        raise ValueError("业务系统缺少供应链信息，请选择或添加供应链单位及联系人")
    if not sc.get("vendor_contact"):
        raise ValueError("请补充供应链联系人信息")
    # 校验联系人与公司匹配（选择组合时）
    company = sc["company"]
    vendor_name = sc["vendor_name"]
    vendor_contact = sc["vendor_contact"]
    vendor_phone = sc["vendor_phone"]

    raw_role = body.get("vm_role")
    if isinstance(raw_role, list):
        roles = [str(x).strip() for x in raw_role if str(x).strip()]
    else:
        roles = [x.strip() for x in re.split(r"[,，、]", str(raw_role or "")) if x.strip()]
    invalid_roles = [r for r in roles if r not in ROLE_OPTIONS]
    if not roles:
        raise ValueError("请选择虚拟机在业务系统中的角色")
    if invalid_roles:
        raise ValueError(f"不支持的虚拟机角色：{'、'.join(invalid_roles)}")
    vm_role = "、".join(dict.fromkeys(roles))

    try:
        cpu_cores = int(body.get("cpu_cores"))
    except (TypeError, ValueError):
        raise ValueError("请选择 CPU 核数")
    if cpu_cores not in cfg["cpu_options"]:
        raise ValueError("CPU 核数不在可选范围内")
    try:
        memory_gb = int(body.get("memory_gb"))
    except (TypeError, ValueError):
        raise ValueError("请选择内存大小")
    if memory_gb not in cfg["memory_options"]:
        raise ValueError("内存大小不在可选范围内")

    storage_raw = body.get("storage")
    if not isinstance(storage_raw, list) or not storage_raw:
        raise ValueError("请至少填写一条存储配置（挂载点+容量）")
    storage = []
    for item in storage_raw:
        if not isinstance(item, dict):
            raise ValueError("存储配置格式不正确")
        mount_point = str(item.get("mount_point") or "").strip()
        if not mount_point:
            raise ValueError("请填写存储挂载点")
        if len(mount_point) > 64:
            raise ValueError("存储挂载点过长（最多 64 个字符）")
        try:
            cap = int(item.get("capacity_gb"))
        except (TypeError, ValueError):
            raise ValueError("请选择存储容量")
        if cap not in cfg["storage_options"]:
            raise ValueError("存储容量不在可选范围内")
        storage.append({"mount_point": mount_point, "capacity_gb": cap})
    if len(storage) > 20:
        raise ValueError("存储配置最多 20 条")

    os_name = str(body.get("os_name") or "").strip()
    if not os_name:
        raise ValueError("请选择操作系统")
    if os_name not in cfg["os_options"]:
        raise ValueError("操作系统不在可选范围内")

    return {
        "purpose": purpose,
        "system": system,
        "company": company,
        "sc": sc,
        "vendor_name": vendor_name,
        "vendor_contact": vendor_contact,
        "vendor_phone": vendor_phone,
        "vm_role": vm_role,
        "cpu_cores": cpu_cores,
        "memory_gb": memory_gb,
        "storage": storage,
        "os_name": os_name,
    }


def _snapshot_values(vals: dict) -> tuple[dict, dict]:
    system = vals["system"]
    company = vals["company"]
    sc = vals["sc"]
    system_snapshot = {
        "id": system.id,
        "system_name": system.system_name or "",
        "dept_id": system.dept_id,
        "dept_name": system.dept_name or "",
        "vendor_name": system.vendor_name or "",
        "vendor_contact": system.vendor_contact or "",
        "vendor_phone": system.vendor_phone or "",
        "manager_name": system.manager_name or "",
        "manager_gh": system.manager_gh or "",
    }
    sc_snapshot = {
        "company_id": company.id if company else None,
        "company_name": vals["vendor_name"],
        "contact_id": sc["contact"].id if sc.get("contact") else None,
        "contact_name": vals["vendor_contact"],
        "contact_phone": vals["vendor_phone"],
        "filer_name": sc.get("filer_name") or "",
    }
    return system_snapshot, sc_snapshot


def create_vm_application(db: Session, user: User, body: dict) -> dict:
    vals = _validate_vm_application_payload(db, user, body)
    purpose = vals["purpose"]
    system = vals["system"]
    company = vals["company"]
    sc = vals["sc"]
    system_snapshot, sc_snapshot = _snapshot_values(vals)
    dept = db.query(Department).get(user.department_id) if user.department_id else None
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    app_no = f"VMAPP-{ts}-{uuid.uuid4().hex[:4].upper()}"
    while db.query(VMApplication).filter(VMApplication.application_no == app_no).first():
        app_no = f"VMAPP-{ts}-{uuid.uuid4().hex[:4].upper()}"
    hall_payload = {
        "application_no": app_no,
        "applicant": {"id": user.id, "name": user.name or user.username or "", "gh": user.gh or "",
                      "phone": user.mobile or user.phone or "", "dept": dept.dwmc if dept else ""},
        "purpose": purpose,
        "system": system_snapshot,
        "supply_chain": sc_snapshot,
        "vm_role": vals["vm_role"],
        "cpu_cores": vals["cpu_cores"],
        "memory_gb": vals["memory_gb"],
        "storage": vals["storage"],
        "os_name": vals["os_name"],
    }
    app = VMApplication(
        application_no=app_no,
        applicant_id=user.id,
        applicant_name=user.name or user.username or "",
        applicant_gh=str(user.gh or ""),
        applicant_phone=user.mobile or user.phone or "",
        applicant_dept_id=user.department_id,
        applicant_dept_name=dept.dwmc if dept else "",
        purpose=purpose,
        system_id=system.id,
        system_name=system.system_name or "",
        system_newly_created="1" if system.source_type == "虚拟机申请" else "0",
        system_snapshot=json.dumps(system_snapshot, ensure_ascii=False),
        supply_chain_id=company.id if company else None,
        supply_chain_contact_id=sc["contact"].id if sc.get("contact") else None,
        vendor_name=vals["vendor_name"],
        vendor_contact=vals["vendor_contact"],
        vendor_phone=vals["vendor_phone"],
        supply_chain_snapshot=json.dumps(sc_snapshot, ensure_ascii=False),
        vm_role=vals["vm_role"],
        cpu_cores=vals["cpu_cores"],
        memory_gb=vals["memory_gb"],
        storage_json=json.dumps(vals["storage"], ensure_ascii=False),
        os_name=vals["os_name"],
        status="submitted",
        status_note="申请已发起，等待发送至办事大厅",
        hall_url=get_apply_vm_url(db),
        hall_payload=json.dumps(hall_payload, ensure_ascii=False),
    )
    db.add(app)
    db.flush()
    _add_log(db, app, "submitted", "发起申请", "用户提交虚拟机申请信息", user.id, user.name or user.username or "")
    db.commit()
    db.refresh(app)
    return serialize_application(app, include_logs=True)


def resubmit_vm_application(db: Session, user: User, app_id: int, body: dict) -> dict:
    """被驳回的虚拟机申请修改信息后重新提交。"""
    app = db.query(VMApplication).filter(VMApplication.id == app_id).first()
    scope = get_data_scope(db, user, "my_applications") or "self"
    if not app or not _application_visible(db, user, app, scope):
        raise LookupError("申请不存在或无权操作")
    if (app.status or "") != "rejected":
        raise ValueError("只有已驳回的申请可以修改后重新提交")
    vals = _validate_vm_application_payload(db, user, body)
    system = vals["system"]
    company = vals["company"]
    sc = vals["sc"]
    system_snapshot, sc_snapshot = _snapshot_values(vals)
    app.purpose = vals["purpose"]
    app.system_id = system.id
    app.system_name = system.system_name or ""
    app.system_newly_created = "1" if system.source_type == "虚拟机申请" else "0"
    app.system_snapshot = json.dumps(system_snapshot, ensure_ascii=False)
    app.supply_chain_id = company.id if company else None
    app.supply_chain_contact_id = sc["contact"].id if sc.get("contact") else None
    app.vendor_name = vals["vendor_name"]
    app.vendor_contact = vals["vendor_contact"]
    app.vendor_phone = vals["vendor_phone"]
    app.supply_chain_snapshot = json.dumps(sc_snapshot, ensure_ascii=False)
    app.vm_role = vals["vm_role"]
    app.cpu_cores = vals["cpu_cores"]
    app.memory_gb = vals["memory_gb"]
    app.storage_json = json.dumps(vals["storage"], ensure_ascii=False)
    app.os_name = vals["os_name"]
    app.status = "submitted"
    app.status_note = "申请已驳回后修改并重新提交，等待发送至办事大厅"
    app.hall_url = get_apply_vm_url(db)
    app.hall_sent_at = None
    app.hall_created_at = None
    app.approved_at = None
    app.rejected_at = None
    app.completed_at = None
    hall_payload = {
        "application_no": app.application_no,
        "applicant": {
            "id": app.applicant_id, "name": app.applicant_name or "",
            "gh": app.applicant_gh or "", "phone": app.applicant_phone or "",
            "dept": app.applicant_dept_name or "",
        },
        "purpose": app.purpose,
        "system": system_snapshot,
        "supply_chain": sc_snapshot,
        "vm_role": app.vm_role,
        "cpu_cores": app.cpu_cores,
        "memory_gb": app.memory_gb,
        "storage": vals["storage"],
        "os_name": app.os_name,
    }
    app.hall_payload = json.dumps(hall_payload, ensure_ascii=False)
    _add_log(db, app, "submitted", "修改并重新提交", "申请人修改被驳回申请的信息后重新提交",
             user.id, user.name or user.username or "")
    db.commit()
    db.refresh(app)
    return serialize_application(app, include_logs=True)


def _scope_user_ids(db: Session, user: User, scope: str) -> set[int] | None:
    """返回数据范围覆盖的用户 ID 集合；None 表示全校不限。"""
    if scope == "all":
        return None
    if scope == "self":
        return {user.id}
    dept_ids = get_scope_visible_dept_ids(db, user, scope) or set()
    if not dept_ids:
        return set()
    return {r[0] for r in db.query(User.id).filter(User.department_id.in_(list(dept_ids))).all()}


def _filter_applications_for_scope(db: Session, user: User, apps: list[VMApplication], scope: str) -> list[VMApplication]:
    if scope == "all":
        return apps
    if scope == "self":
        return [a for a in apps if a.applicant_id == user.id]
    allowed_depts = get_scope_visible_dept_ids(db, user, scope) or set()
    uids = _scope_user_ids(db, user, scope) or set()
    out = []
    for a in apps:
        if a.applicant_dept_id in allowed_depts or a.applicant_id in uids:
            out.append(a)
    return out


def _application_visible(db: Session, user: User, app: VMApplication, scope: str) -> bool:
    if scope == "all":
        return True
    if scope == "self":
        return app.applicant_id == user.id
    allowed_depts = get_scope_visible_dept_ids(db, user, scope) or set()
    if app.applicant_dept_id in allowed_depts:
        return True
    uids = _scope_user_ids(db, user, scope) or set()
    return app.applicant_id in uids


def list_my_vm_applications(db: Session, user: User, page: int = 1, size: int = 20,
                            status: str = "", search: str = "") -> dict:
    scope = get_data_scope(db, user, "my_applications") or "self"
    q = db.query(VMApplication)
    all_apps = _filter_applications_for_scope(
        db, user, q.order_by(VMApplication.created_at.desc(), VMApplication.id.desc()).all(), scope
    )
    counts = {k: 0 for k in STATUS_LABELS}
    for a in all_apps:
        counts[a.status or "submitted"] = counts.get(a.status or "submitted", 0) + 1
    rows = all_apps
    if status:
        rows = [a for a in rows if (a.status or "") == status]
    if search:
        kw = search.strip().lower()
        rows = [a for a in rows if kw in " ".join(str(x or "") for x in (
            a.application_no, a.system_name, a.purpose, a.vendor_name, a.vendor_contact,
            a.vm_name, a.status_note,
        )).lower()]
    total = len(rows)
    start = (page - 1) * size
    items = [serialize_application(a) for a in rows[start:start + size]]
    return {
        "items": items,
        "total": total,
        "page": page,
        "size": size,
        "pages": (total + size - 1) // size if total > 0 else 0,
        "summary": {
            "total": len(all_apps), **counts,
            "pending": len(all_apps) - counts.get("completed", 0) - counts.get("rejected", 0) - counts.get("withdrawn", 0),
            "data_scope": scope,
        },
    }


def get_my_vm_application(db: Session, user: User, app_id: int) -> dict | None:
    app = db.query(VMApplication).filter(VMApplication.id == app_id).first()
    if not app:
        return None
    scope = get_data_scope(db, user, "my_applications") or "self"
    if not _application_visible(db, user, app, scope):
        return None
    return serialize_application(app, include_logs=True)


def withdraw_vm_application(db: Session, user: User, app_id: int) -> dict:
    """申请人撤销尚未进入后续流程（仅发起申请状态）的申请。"""
    app = db.query(VMApplication).filter(VMApplication.id == app_id).first()
    scope = get_data_scope(db, user, "my_applications") or "self"
    if not app or not _application_visible(db, user, app, scope):
        raise LookupError("申请不存在或无权操作")
    if (app.status or "submitted") != "submitted":
        raise ValueError("申请已进入办事大厅或后续流程，不能撤销")
    app.status = "withdrawn"
    app.status_note = "申请人已撤销申请"
    _add_log(db, app, "withdrawn", "撤销申请", "申请人在进入后续办理流程前撤销了申请",
             user.id, user.name or user.username or "")
    db.commit()
    db.refresh(app)
    return serialize_application(app, include_logs=True)


def delete_vm_application(db: Session, user: User, app_id: int) -> dict:
    """申请人删除尚未进入后续流程的申请（发起申请/已撤销状态可删除）。"""
    app = db.query(VMApplication).filter(VMApplication.id == app_id).first()
    scope = get_data_scope(db, user, "my_applications") or "self"
    if not app or not _application_visible(db, user, app, scope):
        raise LookupError("申请不存在或无权操作")
    if (app.status or "submitted") not in ("submitted", "withdrawn", "rejected"):
        raise ValueError("申请已进入办事大厅或后续办理流程，不能删除")
    no = app.application_no
    db.delete(app)
    db.commit()
    return {"message": f"申请 {no} 已删除", "id": app_id}


def send_application_to_hall(db: Session, user: User, app_id: int) -> dict:
    app = db.query(VMApplication).filter(VMApplication.id == app_id).first()
    scope = get_data_scope(db, user, "my_applications") or "self"
    if not app or not _application_visible(db, user, app, scope):
        raise LookupError("申请不存在或无权操作")
    hall_url = get_apply_vm_url(db)
    app.hall_url = hall_url
    if app.status == "submitted":
        now = datetime.now()
        app.status = "hall_created"
        app.status_note = "已发送至办事大厅，等待创建办事流程"
        app.hall_sent_at = now
        app.hall_created_at = now
        _add_log(db, app, "hall_created", "办事大厅创建流程",
                 "已对待办任务虚拟机申请入口地址发送申请数据（当前为入口地址对接，后续升级为 API 自动推送）",
                 user.id, user.name or user.username or "")
        db.commit()
        db.refresh(app)
        return {"message": "申请已发送至办事大厅入口", "hall_url": hall_url,
                "application": serialize_application(app, include_logs=True)}
    if app.status == "rejected":
        raise ValueError("申请已被驳回，无法发送至办事大厅")
    return {"message": "申请已发送至办事大厅，无需重复发送", "hall_url": hall_url,
            "application": serialize_application(app, include_logs=True)}


def list_my_backup_requests(db: Session, user: User) -> dict:
    scope = get_data_scope(db, user, "my_applications") or "self"
    q = db.query(VMBackupRequest)
    if scope != "all":
        uids = _scope_user_ids(db, user, scope) or set()
        if not uids:
            q = q.filter(VMBackupRequest.id < 0)
        else:
            q = q.filter(VMBackupRequest.requested_by.in_(list(uids)))
    rows = q.order_by(VMBackupRequest.requested_at.desc(), VMBackupRequest.id.desc()).all()
    items = []
    for r in rows:
        items.append({
            "id": r.id,
            "vm_name": r.vm_name or "",
            "requested_at": _iso(r.requested_at),
            "requested_by_name": r.requested_by_name or "",
            "status": r.status or "pending",
            "status_label": "待处理" if r.status == "pending" else ("已撤销" if r.status == "revoked" else (r.status or "")),
            "revoked_at": _iso(r.revoked_at),
        })
    return {"items": items, "total": len(items)}


# ── 虚拟机运维 ──

def list_ops_applications(db: Session, page: int = 1, size: int = 20, status: str = "", search: str = "") -> dict:
    rows = db.query(VMApplication).order_by(VMApplication.created_at.desc(), VMApplication.id.desc()).all()
    counts = {k: 0 for k in STATUS_LABELS}
    for a in rows:
        counts[a.status or "submitted"] = counts.get(a.status or "submitted", 0) + 1
    filtered = rows
    if status:
        filtered = [a for a in filtered if (a.status or "") == status]
    if search:
        kw = search.strip().lower()
        filtered = [a for a in filtered if kw in " ".join(str(x or "") for x in (
            a.application_no, a.applicant_name, a.applicant_gh, a.applicant_dept_name,
            a.system_name, a.purpose, a.vendor_name, a.vendor_contact, a.vm_name, a.os_name,
        )).lower()]
    total = len(filtered)
    start = (page - 1) * size
    items = [serialize_application(a) for a in filtered[start:start + size]]
    return {
        "items": items,
        "total": total,
        "page": page,
        "size": size,
        "pages": (total + size - 1) // size if total > 0 else 0,
        "summary": {
            "total": len(rows),
            **counts,
            "pending": len(rows) - counts.get("completed", 0) - counts.get("rejected", 0) - counts.get("withdrawn", 0),
            "pending_assign": sum(1 for a in rows if a.status in ("submitted", "hall_created", "approving", "approved") and not a.vm_name),
        },
    }


def get_ops_application(db: Session, app_id: int) -> dict | None:
    app = db.query(VMApplication).filter(VMApplication.id == app_id).first()
    if not app:
        return None
    return serialize_application(app, include_logs=True)


def update_application_status(db: Session, app_id: int, status: str, remark: str, operator: User) -> dict:
    app = db.query(VMApplication).filter(VMApplication.id == app_id).first()
    if not app:
        raise LookupError("申请不存在")
    if status not in STATUS_LABELS:
        raise ValueError("不支持的流程状态")
    current = app.status or "submitted"
    if current == "completed":
        raise ValueError("申请已办结，不能再修改流程状态")
    if current == "withdrawn":
        raise ValueError("申请已撤销，不能继续办理")
    if current == "rejected" and status not in ("approving", "approved"):
        raise ValueError("已驳回申请只能重新进入审批或审批通过")
    if status != "rejected":
        if current in STATUS_ORDER and status in STATUS_ORDER:
            if STATUS_ORDER.index(status) < STATUS_ORDER.index(current):
                raise ValueError("流程状态不能回退")
        if status == "completed" and not app.vm_name:
            raise ValueError("请先为申请人分配虚拟机，再办结申请")
    elif current == "completed":
        raise ValueError("已办结申请不能驳回")
    now = datetime.now()
    app.status = status
    note = (remark or "").strip()
    if status == "hall_created":
        app.hall_created_at = app.hall_created_at or now
        app.status_note = note or "办事大厅已创建流程"
    elif status == "approving":
        app.status_note = note or "审批处理中"
    elif status == "approved":
        app.approved_at = now
        app.status_note = note or "审批通过"
    elif status == "completed":
        app.completed_at = now
        app.status_note = note or "申请已办结"
    elif status == "rejected":
        app.rejected_at = now
        app.status_note = note or "审批驳回"
    _add_log(db, app, status, STATUS_ACTIONS.get(status, status), note or STATUS_LABELS.get(status, status),
             operator.id, operator.name or operator.username or "")
    db.commit()
    db.refresh(app)
    return serialize_application(app, include_logs=True)


def list_assignable_vms(db: Session, page: int = 1, size: int = 20, search: str = "") -> dict:
    q = db.query(VMInventory, AssetInventory, Department, User).outerjoin(
        AssetInventory, AssetInventory.vm_name == VMInventory.vm_name
    ).outerjoin(
        Department, Department.id == AssetInventory.department_id
    ).outerjoin(
        User, User.id == AssetInventory.owner_user_id
    ).filter(
        (VMInventory.source_status.is_(None)) | (VMInventory.source_status == "active")
    )
    rows = q.order_by(VMInventory.vm_name.asc()).all()
    items = []
    for vm, asset, dept, owner in rows:
        if search:
            kw = search.strip().lower()
            hay = " ".join(str(x or "") for x in (
                vm.vm_name, vm.ip_address, vm.os_name, vm.vm_folder,
                dept.dwmc if dept else "", owner.name if owner else "",
            )).lower()
            if kw not in hay:
                continue
        items.append({
            "vm_id": vm.id,
            "vm_name": vm.vm_name,
            "ip_address": vm.ip_address or "",
            "power_state": vm.power_state or "",
            "os_name": vm.os_name or "",
            "vm_folder": vm.vm_folder or "",
            "department_id": asset.department_id if asset else None,
            "department_name": dept.dwmc if dept else "",
            "owner_user_id": asset.owner_user_id if asset else None,
            "owner_name": (owner.name or owner.username) if owner else "",
            "claim_status": (asset.claim_status if asset else "unlinked") or "unlinked",
        })
    total = len(items)
    start = (page - 1) * size
    return {
        "items": items[start:start + size],
        "total": total, "page": page, "size": size,
        "pages": (total + size - 1) // size if total > 0 else 0,
    }


def assign_vm_to_application(db: Session, app_id: int, vm_id: int, operator: User, remark: str = "") -> dict:
    app = db.query(VMApplication).filter(VMApplication.id == app_id).first()
    if not app:
        raise LookupError("申请不存在")
    if app.status == "rejected":
        raise ValueError("已驳回申请不能分配虚拟机")
    if app.status == "withdrawn":
        raise ValueError("已撤销申请不能分配虚拟机")
    if app.status == "completed" and app.vm_name:
        raise ValueError("该申请已办结，不能重复分配虚拟机")
    vm = db.query(VMInventory).filter(VMInventory.id == vm_id).first()
    if not vm:
        raise ValueError("虚拟机不存在")
    if (vm.source_status or "active") != "active":
        raise ValueError("只能分配 vCenter 中正常存在的虚拟机")
    now = datetime.now()
    applicant = db.query(User).get(app.applicant_id)
    applicant_dept_id = app.applicant_dept_id or (applicant.department_id if applicant else None)

    asset = db.query(AssetInventory).filter(AssetInventory.vm_name == vm.vm_name).first()
    if asset:
        asset.owner_user_id = app.applicant_id
        asset.department_id = applicant_dept_id or asset.department_id
        asset.claim_status = "manual"
        asset.claimed_by = app.applicant_id
        asset.claimed_at = now
    else:
        db.add(AssetInventory(
            vm_name=vm.vm_name,
            department_id=applicant_dept_id,
            owner_user_id=app.applicant_id,
            claim_status="manual",
            claimed_by=app.applicant_id,
            claimed_at=now,
        ))
    vm.owner_user_id = app.applicant_id
    if applicant_dept_id is not None:
        vm.department_id = applicant_dept_id
    vm.claim_status = "manual"
    vm.claimed_by = app.applicant_id
    vm.claimed_at = now

    app.vm_id = vm.id
    app.vm_name = vm.vm_name
    app.assigned_at = now
    app.assigned_by = operator.id
    app.assigned_by_name = operator.name or operator.username or ""
    app.status = "completed"
    app.completed_at = now
    app.status_note = (remark or "").strip() or f"已分配虚拟机「{vm.vm_name}」并办结"
    _add_log(db, app, "completed", "分配虚拟机并办结",
             f"已将虚拟机「{vm.vm_name}」分配给申请人 {app.applicant_name}，并完成虚拟机认领",
             operator.id, operator.name or operator.username or "")
    db.commit()
    db.refresh(app)
    return serialize_application(app, include_logs=True)
