"""备份运维服务 — 鼎甲备份信息汇总、虚拟机备份状态评估与筛选规则。

规则默认：仅开机运行的虚拟机需要备份；最近一次成功备份超过 N 天视为备份超时。
规则保存在 system_settings 中。
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime

from sqlalchemy.orm import Session

from app.api.security_ops import _SecurityContext, _split_tokens
from app.models.department import Department
from app.models.dingjia import DingJiaDevice, DingJiaBackupRecord
from app.models.system_setting import SystemSetting
from app.models.vm_inventory import VMInventory
from app.models.vm_backup_request import VMBackupRequest
from app.models.vm_backup_exemption import VMBackupExemption
from app.services.alert_sms_service import expand_department_ids

KEY_REQUIRE_POWER_ON = "backup_ops_require_power_on_only"
KEY_OVERDUE_DAYS = "backup_ops_overdue_days"
KEY_EXCLUDE_DEPTS = "backup_ops_exclude_dept_ids"
KEY_EXCLUDE_KEYWORDS = "backup_ops_exclude_keywords"
RULE_KEYS = [KEY_REQUIRE_POWER_ON, KEY_OVERDUE_DAYS, KEY_EXCLUDE_DEPTS, KEY_EXCLUDE_KEYWORDS]

DEFAULT_OVERDUE_DAYS = 7
SUCCESS_RESULTS = {"completed", "complete", "success", "succeeded", "ok", "done"}
FAILURE_RESULTS = {"failed", "failure", "error", "aborted", "cancelled", "canceled", "partial"}

STATUS_LABELS = {
    "normal": "正常",
    "no_backup": "未备份",
    "overdue": "备份超时",
    "failed": "备份失败",
    "no_need": "无需备份",
    "not_required": "无需备份",
}
EXEMPTION_STATUS_LABELS = {"pending": "待处理", "processed": "已撤销备份", "cancelled": "已取消"}
BACKUP_TYPE_LABELS = {"full": "全量", "incremental": "增量"}
STATUS_SORT = {"failed": 0, "no_backup": 1, "overdue": 2, "normal": 3, "no_need": 4, "not_required": 5}


def _iso(dt) -> str | None:
    return dt.isoformat() if dt else None


def _read_settings(db: Session) -> dict[str, str]:
    rows = db.query(SystemSetting.key, SystemSetting.value).filter(SystemSetting.key.in_(RULE_KEYS)).all()
    return {r[0]: (r[1] or "") for r in rows}


def _write_setting(db: Session, key: str, value: str):
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    if row:
        row.value = value
    else:
        db.add(SystemSetting(key=key, value=value))


def _parse_int(value, default: int, lo: int, hi: int) -> int:
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return n if lo <= n <= hi else default


def _parse_json_int_list(raw: str) -> list[int]:
    try:
        data = json.loads(raw or "[]")
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        try:
            n = int(item)
        except (TypeError, ValueError):
            continue
        if n > 0 and n not in out:
            out.append(n)
    return out


def get_rules(db: Session) -> dict:
    vals = _read_settings(db)
    return {
        "require_power_on_only": vals.get(KEY_REQUIRE_POWER_ON, "1") != "0",
        "overdue_days": _parse_int(vals.get(KEY_OVERDUE_DAYS), DEFAULT_OVERDUE_DAYS, 1, 365),
        "exclude_dept_ids": _parse_json_int_list(vals.get(KEY_EXCLUDE_DEPTS, "[]")),
        "exclude_keywords": (vals.get(KEY_EXCLUDE_KEYWORDS, "") or "").strip(),
    }


def save_rules(db: Session, body: dict) -> dict:
    current = get_rules(db)
    require_power_on_only = bool(body.get("require_power_on_only", current["require_power_on_only"]))
    overdue_days = int(body.get("overdue_days", current["overdue_days"]))
    if not 1 <= overdue_days <= 365:
        raise ValueError("备份超时天数需在 1-365 之间")
    dept_ids = body.get("exclude_dept_ids", current["exclude_dept_ids"]) or []
    clean_dept_ids = []
    for item in dept_ids:
        try:
            n = int(item)
        except (TypeError, ValueError):
            continue
        if n > 0 and n not in clean_dept_ids:
            clean_dept_ids.append(n)
    if clean_dept_ids:
        exists = {r[0] for r in db.query(Department.id).filter(Department.id.in_(clean_dept_ids)).all()}
        clean_dept_ids = [i for i in clean_dept_ids if i in exists]
    keywords = str(body.get("exclude_keywords", current["exclude_keywords"]) or "").strip()
    if len(keywords) > 500:
        raise ValueError("排除关键字过长（最多 500 个字符）")
    _write_setting(db, KEY_REQUIRE_POWER_ON, "1" if require_power_on_only else "0")
    _write_setting(db, KEY_OVERDUE_DAYS, str(overdue_days))
    _write_setting(db, KEY_EXCLUDE_DEPTS, json.dumps(clean_dept_ids))
    _write_setting(db, KEY_EXCLUDE_KEYWORDS, keywords)
    db.commit()
    return get_rules(db)


def _split_keywords(text: str) -> list[str]:
    if not text:
        return []
    parts = re.split(r"[,，;；\n\r]+", text)
    out = []
    for p in parts:
        p = p.strip().lower()
        if p and p not in out:
            out.append(p)
    return out


def _is_success_result(result: str | None, state: str | None) -> bool:
    res = (result or "").strip().lower()
    st = (state or "").strip().lower()
    if res:
        return res in SUCCESS_RESULTS
    return st in SUCCESS_RESULTS


def _parse_versions(detail) -> list[dict]:
    if not detail:
        return []
    arr = detail
    if isinstance(detail, str):
        try:
            arr = json.loads(detail)
        except Exception:
            return []
    if not isinstance(arr, list):
        return []
    out = []
    for item in arr:
        if not isinstance(item, dict):
            continue
        size = item.get("size_gb")
        try:
            size_gb = round(float(size), 2) if size not in (None, "") else None
        except (TypeError, ValueError):
            size_gb = None
        dur = item.get("duration_seconds")
        try:
            dur_sec = int(dur) if dur not in (None, "") else None
        except (TypeError, ValueError):
            dur_sec = None
        vtype = str(item.get("type") or "").strip()
        out.append({
            "time": item.get("time") or item.get("start_time") or "",
            "end_time": item.get("end_time") or "",
            "duration_seconds": dur_sec,
            "type": vtype,
            "type_label": BACKUP_TYPE_LABELS.get(vtype, vtype or "-"),
            "subtype": item.get("subtype") or "",
            "size_gb": size_gb,
        })
    out.sort(key=lambda x: x.get("time") or "", reverse=True)
    return out


class _BackupContext:
    """一次性加载 VM 资产、联系人、部门、信息系统、鼎甲备份记录与版本。"""

    def __init__(self, db: Session):
        self.db = db
        self.sec = _SecurityContext(db)
        self.users = self.sec.users
        self.depts = self.sec.depts
        self.assets = self.sec.assets

        # 操作系统全局规则：优先使用椒图服务器操作系统，其次 vCenter 采集值
        qax_os_by_vm = {}
        for srv in self.sec.servers.values():
            vm = self.sec.match_vm(srv)
            if vm and (srv.operation_system or "").strip() and vm["vm_name"] not in qax_os_by_vm:
                qax_os_by_vm[vm["vm_name"]] = srv.operation_system.strip()

        self.vms = {}
        rows = db.query(
            VMInventory.id, VMInventory.vm_name, VMInventory.power_state, VMInventory.ip_address,
            VMInventory.os_name, VMInventory.vm_folder, VMInventory.cluster, VMInventory.esxi_host,
            VMInventory.resource_pool, VMInventory.provisioned_gb, VMInventory.used_gb,
            VMInventory.department_id, VMInventory.owner_user_id, VMInventory.claim_status,
            VMInventory.source_status, VMInventory.remark,
        ).all()
        for v in rows:
            vm_name = (v.vm_name or "").strip()
            if not vm_name:
                continue
            asset = self.assets.get(vm_name, {})
            owner_id = asset.get("owner_user_id") or v.owner_user_id
            dept_id = asset.get("department_id") or v.department_id
            owner = self.users.get(owner_id)
            systems = self.sec.vm_systems.get(vm_name, [])
            sys_names, managers, sys_owners = [], [], []
            sys_list = []
            for s in systems:
                name = (s.get("system_name") or "").strip()
                if name and name not in sys_names:
                    sys_names.append(name)
                mgr = (s.get("manager_name") or "").strip()
                if mgr and mgr not in managers:
                    managers.append(mgr)
                own = (s.get("owner_name") or "").strip()
                if own and own not in sys_owners:
                    sys_owners.append(own)
                sys_list.append({
                    "id": s.get("id"),
                    "system_name": name,
                    "manager_name": mgr,
                    "manager_gh": (s.get("manager_gh") or "").strip(),
                    "owner_name": own,
                    "owner_gh": (s.get("owner_gh") or "").strip(),
                })
            qax_os = qax_os_by_vm.get(vm_name, "")
            os_name = qax_os or (v.os_name or "")
            self.vms[vm_name] = {
                "vm_id": v.id,
                "vm_name": vm_name,
                "power_state": v.power_state or "",
                "ip_address": v.ip_address or "",
                "os_name": os_name,
                "os_source": "qax" if qax_os else ("vcenter" if v.os_name else ""),
                "vm_folder": v.vm_folder or "",
                "cluster": v.cluster or "",
                "esxi_host": v.esxi_host or "",
                "resource_pool": v.resource_pool or "",
                "provisioned_gb": round(float(v.provisioned_gb), 2) if v.provisioned_gb is not None else None,
                "used_gb": round(float(v.used_gb), 2) if v.used_gb is not None else None,
                "department_id": dept_id,
                "department_name": self.depts.get(dept_id, ""),
                "owner_user_id": owner_id,
                "owner_name": owner["name"] if owner else "",
                "owner_gh": owner["gh"] if owner else "",
                "claim_status": asset.get("claim_status") or v.claim_status or "",
                "source_status": v.source_status or "active",
                "remark": v.remark or "",
                "systems": sys_list,
                "system_names": "、".join(sys_names),
                "system_managers": "、".join(managers),
                "system_owners": "、".join(sys_owners),
            }
        self.vm_by_name = self.vms
        name_lower = defaultdict(list)
        for name, vm in self.vms.items():
            name_lower[name.lower()].append(vm)
        self.vm_by_lower = {k: v[0] for k, v in name_lower.items() if len(v) == 1}
        ip_map = defaultdict(set)
        for name, vm in self.vms.items():
            for ip in _split_tokens(vm["ip_address"]):
                ip_map[ip].add(name)
        self.unique_ip_to_vm = {
            ip: self.vms[next(iter(names))] for ip, names in ip_map.items() if len(names) == 1
        }
        self.active_vms = [vm for vm in self.vms.values() if (vm.get("source_status") or "active") == "active"]

        self.devices = {d.id: d for d in db.query(DingJiaDevice).all()}
        self.records = []
        raw_records = db.query(DingJiaBackupRecord).all()
        for r in raw_records:
            vm, match_method = self.find_vm_for_record(r)
            versions = _parse_versions(r.backup_versions_detail)
            version_count = len(versions) if versions else int(r.backup_versions or 0)
            versions_size_gb = round(sum(v.get("size_gb") or 0 for v in versions), 2)
            dev = self.devices.get(r.device_id)
            self.records.append({
                "id": r.id,
                "device_id": r.device_id,
                "device_name": dev.name if dev else "",
                "job_id": r.job_id or "",
                "job_name": r.job_name or "",
                "host_id": r.host_id or "",
                "host_name": r.host_name or "",
                "host_ip": r.host_ip or "",
                "vm_uuid": r.vm_uuid or "",
                "vm_name": (r.vm_name or "").strip(),
                "backup_type": r.backup_type or "",
                "backup_type_label": BACKUP_TYPE_LABELS.get(r.backup_type or "", r.backup_type or "-"),
                "backup_subtype": r.backup_subtype or "",
                "agent": r.agent or "",
                "state": r.state or "",
                "last_run_result": r.last_run_result or "",
                "success": _is_success_result(r.last_run_result, r.state),
                "last_run_time": r.last_run_time,
                "last_completed_time": r.last_completed_time,
                "next_run_time": r.next_run_time,
                "duration_seconds": r.duration_seconds,
                "backup_versions": version_count,
                "vm_size_gb": round(float(r.vm_size_gb), 2) if r.vm_size_gb is not None else None,
                "versions": versions,
                "versions_size_gb": versions_size_gb,
                "scanned_at": r.scanned_at,
                "_vm": vm,
                "match_method": match_method,
            })
        self.records_by_vm_name = {}
        for rec in self.records:
            vm = rec["_vm"]
            if not vm:
                continue
            prev = self.records_by_vm_name.get(vm["vm_name"])
            if prev is None or self._record_sort_key(rec) > self._record_sort_key(prev):
                self.records_by_vm_name[vm["vm_name"]] = rec
        # 用户发起的待处理备份申请
        self.backup_requests_by_vm = {}
        for req in db.query(VMBackupRequest).filter(VMBackupRequest.status == "pending").all():
            name = (req.vm_name or "").strip()
            if not name:
                continue
            prev = self.backup_requests_by_vm.get(name)
            if prev is None or (req.requested_at and prev.requested_at and req.requested_at > prev.requested_at):
                self.backup_requests_by_vm[name] = req
        # 用户标记的无需备份（待处理 / 备份管理员已撤销备份）
        self.exemptions_by_vm = {}
        self.exemptions = []
        for ex in db.query(VMBackupExemption).filter(
            VMBackupExemption.status.in_(["pending", "processed"])
        ).order_by(VMBackupExemption.id.desc()).all():
            name = (ex.vm_name or "").strip()
            if name:
                self.exemptions_by_vm[name] = ex
                self.exemptions.append(ex)

    @staticmethod
    def _record_sort_key(rec):
        return (rec.get("last_run_time") or rec.get("last_completed_time") or datetime.min, rec.get("id") or 0)

    def find_vm_for_record(self, rec: DingJiaBackupRecord):
        name = (rec.vm_name or "").strip()
        if name:
            if name in self.vm_by_name:
                return self.vm_by_name[name], "name"
            if name.lower() in self.vm_by_lower:
                return self.vm_by_lower[name.lower()], "name_ci"
        if rec.host_ip:
            for ip in _split_tokens(rec.host_ip):
                vm = self.unique_ip_to_vm.get(ip)
                if vm:
                    return vm, "ip"
        return None, ""

    def _asset_info(self, vm: dict | None) -> dict:
        if not vm:
            return {
                "asset_matched": False, "vm_id": None, "vm_ip_address": "", "power_state": "",
                "os_name": "", "os_source": "", "department_id": None, "department_name": "",
                "owner_user_id": None, "owner_name": "", "owner_gh": "", "claim_status": "",
                "system_names": "", "system_managers": "", "system_owners": "", "systems": [],
            }
        return {
            "asset_matched": True,
            "vm_id": vm["vm_id"],
            "vm_ip_address": vm["ip_address"],
            "power_state": vm["power_state"],
            "os_name": vm["os_name"],
            "os_source": vm["os_source"],
            "department_id": vm["department_id"],
            "department_name": vm["department_name"],
            "owner_user_id": vm["owner_user_id"],
            "owner_name": vm["owner_name"],
            "owner_gh": vm["owner_gh"],
            "claim_status": vm["claim_status"],
            "system_names": vm["system_names"],
            "system_managers": vm["system_managers"],
            "system_owners": vm["system_owners"],
            "systems": vm["systems"],
        }

    def serialize_record(self, rec: dict, include_versions: bool = True) -> dict:
        asset = self._asset_info(rec["_vm"])
        data = {
            "id": rec["id"],
            "device_id": rec["device_id"],
            "device_name": rec["device_name"],
            "job_id": rec["job_id"],
            "job_name": rec["job_name"],
            "host_id": rec["host_id"],
            "host_name": rec["host_name"],
            "host_ip": rec["host_ip"],
            "vm_uuid": rec["vm_uuid"],
            "vm_name": rec["vm_name"],
            "backup_type": rec["backup_type"],
            "backup_type_label": rec["backup_type_label"],
            "backup_subtype": rec["backup_subtype"],
            "agent": rec["agent"],
            "state": rec["state"],
            "last_run_result": rec["last_run_result"],
            "result_success": rec["success"],
            "result_label": "成功" if rec["success"] else (rec["last_run_result"] or rec["state"] or "失败"),
            "last_run_time": _iso(rec["last_run_time"]),
            "last_completed_time": _iso(rec["last_completed_time"]),
            "next_run_time": _iso(rec["next_run_time"]),
            "duration_seconds": rec["duration_seconds"],
            "backup_versions": rec["backup_versions"],
            "vm_size_gb": rec["vm_size_gb"],
            "versions_size_gb": rec["versions_size_gb"],
            "scanned_at": _iso(rec["scanned_at"]),
            "asset_matched": asset["asset_matched"],
            "match_method": rec["match_method"],
            **{k: v for k, v in asset.items() if k != "asset_matched"},
        }
        if include_versions:
            data["versions"] = rec["versions"]
        return data

    def evaluate_vms(self, rules: dict, now: datetime | None = None) -> list[dict]:
        now = now or datetime.now()
        excluded_dept_ids = expand_department_ids(self.db, rules["exclude_dept_ids"]) or set()
        keywords = _split_keywords(rules["exclude_keywords"])
        overdue_days = rules["overdue_days"]
        result = []
        for vm in self.active_vms:
            required = True
            not_reason = ""
            if rules["require_power_on_only"] and vm["power_state"] != "poweredOn":
                required = False
                not_reason = "虚拟机未开机（规则仅要求开机运行虚拟机备份）"
            if required and excluded_dept_ids and vm["department_id"] in excluded_dept_ids:
                required = False
                not_reason = "所属部门已排除"
            if required and keywords:
                haystack = f"{vm['vm_name']} {vm['vm_folder']}".lower()
                hit = next((k for k in keywords if k in haystack), None)
                if hit:
                    required = False
                    not_reason = f"命中排除关键字：{hit}"

            rec = self.records_by_vm_name.get(vm["vm_name"])
            ex = self.exemptions_by_vm.get(vm["vm_name"])
            last_dt = None
            days_since = None
            if not required:
                status = "not_required"
                reason = not_reason
            elif ex is not None and ex.status == "processed":
                status = "no_need"
                reason = "用户已标记无需备份，备份管理员已撤销备份"
            elif not rec:
                status = "no_backup"
                reason = "未找到备份记录"
            elif not rec["success"]:
                status = "failed"
                reason = f"最近备份结果：{rec['last_run_result'] or rec['state'] or '异常'}"
            else:
                last_dt = rec["last_completed_time"] or rec["last_run_time"]
                if not last_dt:
                    status = "overdue"
                    reason = "无最近成功备份时间"
                else:
                    days_since = round((now - last_dt).total_seconds() / 86400, 1)
                    if days_since > overdue_days:
                        status = "overdue"
                        reason = f"最近成功备份于 {last_dt.strftime('%Y-%m-%d %H:%M')}，已超过 {overdue_days} 天"
                    else:
                        status = "normal"
                        reason = ""

            req = self.backup_requests_by_vm.get(vm["vm_name"])
            item = {
                **vm,
                "required_backup": required,
                "backup_status": status,
                "status_label": STATUS_LABELS.get(status, status),
                "status_reason": reason,
                "backup_requested": bool(req),
                "backup_requested_at": _iso(req.requested_at) if req else None,
                "backup_requested_by": req.requested_by if req else None,
                "backup_requested_by_name": (req.requested_by_name or "") if req else "",
                "backup_exemption_status": ex.status if ex else "",
                "backup_exempted": bool(ex),
                "backup_exemption_pending": bool(ex and ex.status == "pending"),
                "backup_exemption_processed": bool(ex and ex.status == "processed"),
                "backup_exemption_marked_at": _iso(ex.marked_at) if ex else None,
                "backup_exemption_marked_by_name": (ex.marked_by_name or "") if ex else "",
                "backup_exemption_processed_at": _iso(ex.processed_at) if ex else None,
                "backup_exemption_processed_by_name": (ex.processed_by_name or "") if ex else "",
                "has_backup": bool(rec),
                "record_id": rec["id"] if rec else None,
                "job_name": rec["job_name"] if rec else "",
                "device_id": rec["device_id"] if rec else None,
                "device_name": rec["device_name"] if rec else "",
                "last_run_result": rec["last_run_result"] if rec else "",
                "last_run_time": _iso(rec["last_run_time"]) if rec else None,
                "last_completed_time": _iso(rec["last_completed_time"]) if rec else None,
                "duration_seconds": rec["duration_seconds"] if rec else None,
                "backup_type": rec["backup_type"] if rec else "",
                "backup_type_label": rec["backup_type_label"] if rec else "",
                "backup_versions": rec["backup_versions"] if rec else 0,
                "vm_size_gb": rec["vm_size_gb"] if rec else None,
                "versions_size_gb": rec["versions_size_gb"] if rec else 0,
                "days_since_last_backup": days_since,
            }
            result.append(item)
        return result

    def summary(self, evaluated: list[dict], rules: dict) -> dict:
        counts = {k: 0 for k in STATUS_LABELS}
        for item in evaluated:
            counts[item["backup_status"]] = counts.get(item["backup_status"], 0) + 1
        required_total = len(evaluated) - counts["not_required"] - counts.get("no_need", 0)
        active_names = {vm["vm_name"] for vm in self.active_vms}
        backup_vm_names = {(r["vm_name"] or "").strip() for r in self.records if (r["vm_name"] or "").strip()}
        matched_active_names = {
            r["_vm"]["vm_name"] for r in self.records
            if r["_vm"] and r["_vm"]["vm_name"] in active_names
        }
        # 按备份 VM 去重统计容量与版本（同一 VM 多条记录取最近一条的容量）
        latest_by_name = {}
        for rec in self.records:
            key = (rec["vm_name"] or "").strip().lower()
            if not key:
                continue
            prev = latest_by_name.get(key)
            if prev is None or self._record_sort_key(rec) > self._record_sort_key(prev):
                latest_by_name[key] = rec
        total_gb = 0.0
        for rec in latest_by_name.values():
            size = rec["vm_size_gb"]
            if size is None:
                sizes = [v.get("size_gb") or 0 for v in rec["versions"]]
                size = max(sizes) if sizes else 0
            total_gb += float(size or 0)
        last_times = [
            r["last_completed_time"] or r["last_run_time"]
            for r in self.records if (r["last_completed_time"] or r["last_run_time"])
        ]
        version_count_total = sum(r["backup_versions"] for r in self.records)
        versions_size_total = round(sum(r["versions_size_gb"] for r in self.records), 2)
        return {
            "asset_vm_total": len(evaluated),
            "required_vm_total": required_total,
            "not_required_vm_total": counts["not_required"],
            "normal_vm_total": counts["normal"],
            "no_backup_total": counts["no_backup"],
            "overdue_total": counts["overdue"],
            "failed_total": counts["failed"],
            "no_need_total": counts.get("no_need", 0),
            "backup_exemption_pending_total": sum(1 for x in evaluated if x.get("backup_exemption_pending")),
            "backup_exemption_processed_total": sum(1 for x in evaluated if x.get("backup_exemption_processed")),
            "issue_vm_total": counts["no_backup"] + counts["overdue"] + counts["failed"],
            "backup_requested_total": sum(1 for x in evaluated if x.get("backup_requested")),
            "backup_vm_total": len(backup_vm_names),
            "backup_matched_vm_total": len(matched_active_names),
            "backup_records_total": len(self.records),
            "backup_versions_total": int(version_count_total),
            "backup_total_gb": round(total_gb, 2),
            "backup_versions_size_gb": versions_size_total,
            "overdue_days": rules["overdue_days"],
            "last_backup_time": _iso(max(last_times)) if last_times else None,
        }

    def devices_summary(self) -> list[dict]:
        record_counts = defaultdict(int)
        for rec in self.records:
            record_counts[rec["device_id"]] += 1
        out = []
        for d in self.devices.values():
            out.append({
                "id": d.id,
                "name": d.name,
                "host": d.host,
                "is_active": bool(d.is_active),
                "last_scan_status": d.last_scan_status or "",
                "last_scan_time": _iso(d.last_scan_time),
                "last_scan_error": d.last_scan_error or "",
                "record_count": record_counts.get(d.id, 0),
            })
        return out


def get_overview(db: Session) -> dict:
    ctx = _BackupContext(db)
    rules = get_rules(db)
    evaluated = ctx.evaluate_vms(rules)
    return {
        "summary": ctx.summary(evaluated, rules),
        "rules": rules,
        "devices": ctx.devices_summary(),
    }


def list_vms(db: Session, page: int, size: int, search: str = "", status: str = "",
             power_state: str = "", department_id: int | None = None) -> dict:
    ctx = _BackupContext(db)
    rules = get_rules(db)
    items = ctx.evaluate_vms(rules)
    if search:
        kw = search.strip().lower()
        items = [
            x for x in items if kw in " ".join(str(x.get(k) or "") for k in (
                "vm_name", "ip_address", "os_name", "vm_folder", "cluster", "esxi_host",
                "department_name", "owner_name", "owner_gh", "system_names",
                "system_managers", "system_owners", "remark", "backup_requested_by_name",
            )).lower()
        ]
    if power_state:
        items = [x for x in items if x.get("power_state") == power_state]
    if department_id is not None:
        dept_ids = expand_department_ids(db, [department_id]) or {department_id}
        items = [x for x in items if x.get("department_id") in dept_ids]
    if status:
        if status == "issue":
            items = [x for x in items if x["backup_status"] in ("failed", "no_backup", "overdue")]
        elif status == "required":
            items = [x for x in items if x["required_backup"]]
        elif status in ("backup_requested", "requested"):
            items = [x for x in items if x.get("backup_requested")]
        elif status in ("backup_exemption", "backup_exempted"):
            items = [x for x in items if x.get("backup_exempted")]
        else:
            items = [x for x in items if x["backup_status"] == status]
    # 用户申请备份的虚拟机排在最前，申请时间新的优先；其余按问题优先排序
    requested_items = [x for x in items if x.get("backup_requested")]
    normal_items = [x for x in items if not x.get("backup_requested")]
    requested_items.sort(key=lambda x: (x.get("backup_requested_at") or "", (x.get("vm_name") or "").lower()), reverse=True)
    normal_items.sort(key=lambda x: (
        STATUS_SORT.get(x["backup_status"], 9),
        -(x.get("days_since_last_backup") or 0),
        (x.get("vm_name") or "").lower(),
    ))
    items = requested_items + normal_items
    total = len(items)
    start = (page - 1) * size
    return {
        "items": [{k: v for k, v in x.items() if k != "systems"} | {"systems": x.get("systems", [])}
                  for x in items[start:start + size]],
        "total": total,
        "page": page,
        "size": size,
        "pages": (total + size - 1) // size if total > 0 else 0,
        "summary": ctx.summary(ctx.evaluate_vms(rules), rules),
        "rules": rules,
    }


def list_backup_requests(db: Session, page: int, size: int, search: str = "") -> dict:
    """用户备份申请清单：直接以 vm_backup_requests 表为数据源，确保展示的就是申请备份的虚拟机。"""
    ctx = _BackupContext(db)
    rules = get_rules(db)
    evaluated = ctx.evaluate_vms(rules)
    eval_by_name = {x["vm_name"]: x for x in evaluated}
    reqs = db.query(VMBackupRequest).filter(
        VMBackupRequest.status == "pending"
    ).order_by(VMBackupRequest.requested_at.desc(), VMBackupRequest.id.desc()).all()
    items = []
    for req in reqs:
        vm_name = (req.vm_name or "").strip()
        if not vm_name:
            continue
        vm_item = eval_by_name.get(vm_name)
        if vm_item:
            item = dict(vm_item)
        else:
            vm = ctx.vms.get(vm_name)
            if vm:
                item = {
                    **vm,
                    "backup_status": "no_backup", "status_label": "未备份",
                    "status_reason": "虚拟机不在当前备份统计范围或已删除",
                    "has_backup": False, "backup_versions": 0,
                }
            else:
                item = {
                    "vm_id": None, "vm_name": vm_name, "power_state": "", "ip_address": "",
                    "os_name": "", "vm_folder": "", "department_name": "",
                    "owner_name": "", "owner_gh": "", "system_names": "",
                    "system_managers": "", "system_owners": "", "systems": [],
                    "backup_status": "no_backup", "status_label": "未备份",
                    "status_reason": "未找到虚拟机资产信息",
                    "has_backup": False, "backup_versions": 0,
                }
        item["request_id"] = req.id
        item["backup_requested"] = True
        item["backup_requested_at"] = _iso(req.requested_at)
        item["backup_requested_by"] = req.requested_by
        item["backup_requested_by_name"] = req.requested_by_name or ""
        items.append(item)
    if search:
        kw = search.strip().lower()
        items = [
            x for x in items if kw in " ".join(str(x.get(k) or "") for k in (
                "vm_name", "ip_address", "os_name", "vm_folder", "department_name",
                "owner_name", "owner_gh", "system_names", "system_managers",
                "system_owners", "backup_requested_by_name", "remark",
            )).lower()
        ]
    total = len(items)
    start = (page - 1) * size
    summary = ctx.summary(evaluated, rules)
    # 申请数直接以当前申请表 pending 数量为准
    summary["backup_requested_total"] = len(reqs)
    return {
        "items": [{k: v for k, v in x.items() if k != "systems"} | {"systems": x.get("systems", [])}
                  for x in items[start:start + size]],
        "total": total,
        "page": page,
        "size": size,
        "pages": (total + size - 1) // size if total > 0 else 0,
        "summary": summary,
        "rules": rules,
    }


def list_backup_exemptions(db: Session, page: int = 1, size: int = 20,
                           search: str = "", status: str = "") -> dict:
    """备份运维 · 用户标记的无需备份清单（待处理优先，供备份管理员撤销备份）。"""
    ctx = _BackupContext(db)
    rules = get_rules(db)
    evaluated = ctx.evaluate_vms(rules)
    eval_by_name = {x["vm_name"]: x for x in evaluated}
    q = db.query(VMBackupExemption).filter(VMBackupExemption.status.in_(["pending", "processed"]))
    if status:
        q = q.filter(VMBackupExemption.status == status)
    exs = q.all()
    all_counts = {"pending": 0, "processed": 0}
    for ex in db.query(VMBackupExemption.status).filter(VMBackupExemption.status.in_(["pending", "processed"])).all():
        if ex[0] in all_counts:
            all_counts[ex[0]] += 1
    items = []
    for ex in exs:
        name = (ex.vm_name or "").strip()
        vm_item = eval_by_name.get(name)
        if not vm_item:
            vm = ctx.vms.get(name)
            if vm:
                vm_item = {
                    **vm, "backup_status": "no_backup", "status_label": "未备份",
                    "status_reason": "虚拟机不在当前备份统计范围或已删除",
                    "has_backup": False, "backup_versions": 0,
                    "backup_exemption_pending": False,
                    "backup_exemption_processed": False,
                }
            else:
                vm_item = {
                    "vm_id": None, "vm_name": name, "power_state": "", "ip_address": "",
                    "os_name": "", "vm_folder": "", "department_name": "",
                    "owner_name": "", "owner_gh": "", "system_names": "",
                    "system_managers": "", "system_owners": "", "systems": [],
                    "backup_status": "no_backup", "status_label": "未备份",
                    "status_reason": "未找到虚拟机资产信息",
                    "has_backup": False, "backup_versions": 0,
                }
        item = dict(vm_item)
        item.update({
            "exemption_id": ex.id,
            "exemption_vm_name": name,
            "exemption_status": ex.status,
            "exemption_status_label": EXEMPTION_STATUS_LABELS.get(ex.status, ex.status),
            "marked_by": ex.marked_by,
            "marked_by_name": ex.marked_by_name or "",
            "marked_at": _iso(ex.marked_at),
            "processed_by": ex.processed_by,
            "processed_by_name": ex.processed_by_name or "",
            "processed_at": _iso(ex.processed_at),
            "exemption_remark": ex.remark or "",
        })
        items.append(item)
    if search:
        kw = search.strip().lower()
        items = [x for x in items if kw in " ".join(str(x.get(k) or "") for k in (
            "vm_name", "ip_address", "os_name", "vm_folder", "department_name",
            "owner_name", "owner_gh", "system_names", "system_managers",
            "system_owners", "marked_by_name", "processed_by_name", "exemption_remark",
        )).lower()]
    items.sort(key=lambda x: (
        0 if x.get("exemption_status") == "pending" else 1,
        -(datetime.fromisoformat(x["marked_at"]).timestamp() if x.get("marked_at") else 0),
        x.get("vm_name") or "",
    ))
    total = len(items)
    start = (page - 1) * size
    summary = ctx.summary(evaluated, rules)
    summary["exemption_pending_total"] = all_counts["pending"]
    summary["exemption_processed_total"] = all_counts["processed"]
    return {
        "items": [{k: v for k, v in x.items() if k != "systems"} | {"systems": x.get("systems", [])}
                  for x in items[start:start + size]],
        "total": total,
        "page": page,
        "size": size,
        "pages": (total + size - 1) // size if total > 0 else 0,
        "summary": summary,
        "rules": rules,
    }


def revoke_backup_for_exemption(db: Session, exemption_id: int, operator) -> dict:
    """备份管理员处理无需备份标记：撤销备份并将虚拟机标记为无需备份。"""
    ex = db.query(VMBackupExemption).filter(VMBackupExemption.id == exemption_id).first()
    if not ex:
        raise LookupError("无需备份申请不存在")
    if ex.status != "pending":
        raise ValueError("该无需备份申请已处理或已取消")
    ex.status = "processed"
    ex.processed_by = operator.id
    ex.processed_by_name = operator.name or operator.username or ""
    ex.processed_at = datetime.now()
    ex.remark = "备份管理员已撤销备份，虚拟机标记为无需备份（请同步在鼎甲备份系统中撤销实际备份任务）"
    db.commit()
    db.refresh(ex)
    return {
        "id": ex.id,
        "vm_name": ex.vm_name,
        "status": ex.status,
        "status_label": EXEMPTION_STATUS_LABELS.get(ex.status, ex.status),
        "processed_by_name": ex.processed_by_name or "",
        "processed_at": _iso(ex.processed_at),
        "message": f"已撤销「{ex.vm_name}」的备份并标记为无需备份",
    }


def get_vm_detail(db: Session, vm_id: int) -> dict | None:
    ctx = _BackupContext(db)
    rules = get_rules(db)
    items = ctx.evaluate_vms(rules)
    target = next((x for x in items if x["vm_id"] == vm_id), None)
    if not target:
        return None
    rec = ctx.records_by_vm_name.get(target["vm_name"])
    data = dict(target)
    data["versions"] = rec["versions"] if rec else []
    if rec:
        data["record"] = ctx.serialize_record(rec, include_versions=False)
    else:
        data["record"] = None
    return data


def list_records(db: Session, page: int, size: int, search: str = "", result: str = "",
                 backup_type: str = "", device_id: int | None = None) -> dict:
    ctx = _BackupContext(db)
    rows = ctx.records
    if device_id is not None:
        rows = [r for r in rows if r["device_id"] == device_id]
    if result == "success":
        rows = [r for r in rows if r["success"]]
    elif result == "failed":
        rows = [r for r in rows if not r["success"]]
    if backup_type:
        rows = [r for r in rows if (r["backup_type"] or "") == backup_type]
    if search:
        kw = search.strip().lower()
        filtered = []
        for r in rows:
            vm = r["_vm"]
            texts = [
                r["vm_name"], r["job_name"], r["host_name"], r["host_ip"], r["device_name"],
                r["last_run_result"], r["state"], r["backup_type"],
            ]
            if vm:
                texts.extend([
                    vm["ip_address"], vm["os_name"], vm["department_name"], vm["owner_name"],
                    vm["owner_gh"], vm["system_names"], vm["system_managers"], vm["system_owners"],
                ])
            if kw in " ".join(str(t or "") for t in texts).lower():
                filtered.append(r)
        rows = filtered
    rows = sorted(rows, key=lambda r: (
        r.get("last_run_time") or r.get("last_completed_time") or datetime.min,
        r.get("id") or 0,
    ), reverse=True)
    total = len(rows)
    start = (page - 1) * size
    items = [ctx.serialize_record(r, include_versions=True) for r in rows[start:start + size]]
    return {
        "items": items,
        "total": total,
        "page": page,
        "size": size,
        "pages": (total + size - 1) // size if total > 0 else 0,
    }


def list_versions(db: Session, page: int, size: int, search: str = "", version_type: str = "") -> dict:
    ctx = _BackupContext(db)
    flattened = []
    for rec in ctx.records:
        vm = rec["_vm"]
        asset = ctx._asset_info(vm) if vm else None
        for idx, v in enumerate(rec["versions"]):
            vtype = v.get("type") or ""
            if version_type and vtype != version_type:
                continue
            item = {
                "record_id": rec["id"],
                "device_id": rec["device_id"],
                "device_name": rec["device_name"],
                "job_name": rec["job_name"],
                "host_ip": rec["host_ip"],
                "vm_name": rec["vm_name"],
                "start_time": v.get("time") or "",
                "end_time": v.get("end_time") or "",
                "duration_seconds": v.get("duration_seconds"),
                "type": vtype,
                "type_label": v.get("type_label") or vtype or "-",
                "subtype": v.get("subtype") or "",
                "size_gb": v.get("size_gb"),
                "asset_matched": bool(vm),
                "department_name": asset["department_name"] if asset else "",
                "owner_name": asset["owner_name"] if asset else "",
                "owner_gh": asset["owner_gh"] if asset else "",
                "system_names": asset["system_names"] if asset else "",
                "system_managers": asset["system_managers"] if asset else "",
                "system_owners": asset["system_owners"] if asset else "",
            }
            if search:
                kw = search.strip().lower()
                hay = " ".join(str(item.get(k) or "") for k in (
                    "vm_name", "job_name", "host_ip", "device_name", "department_name",
                    "owner_name", "owner_gh", "system_names", "system_managers", "system_owners",
                    "type", "type_label",
                )).lower()
                if kw not in hay:
                    continue
            flattened.append(item)
    flattened.sort(key=lambda x: (x.get("start_time") or "", x.get("record_id") or 0), reverse=True)
    total = len(flattened)
    total_size_gb = round(sum(float(x.get("size_gb") or 0) for x in flattened), 2)
    start = (page - 1) * size
    return {
        "items": flattened[start:start + size],
        "total": total,
        "total_size_gb": total_size_gb,
        "page": page,
        "size": size,
        "pages": (total + size - 1) // size if total > 0 else 0,
    }
