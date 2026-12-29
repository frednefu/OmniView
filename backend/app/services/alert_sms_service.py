"""告警短信通知服务。

- 阿里云短信发送（签名算法参考 MeetingHub 短信通知实现）
- 告警短信配置、发送规则、时段事件与发送记录
- 每天按配置时段汇总新增未处置告警，同一接收人同一时段仅生成一条记录
- 总开关关闭时仍生成待发送记录，供管理员在「告警短信」页面手动发送
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import time
import uuid
from collections import defaultdict
from datetime import datetime, time as dt_time, timedelta, timezone
from urllib.parse import quote, urlparse

import requests
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.alert_sms import AlertSmsEvent, AlertSmsEventAlert, AlertSmsRecord
from app.models.department import Department
from app.models.qax import QianXinAlert
from app.models.system_setting import SystemSetting
from app.models.user import User
from app.services.remark_crypto import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

TEMPLATE_CODE_DEFAULT = "SMS_512842566"
TEMPLATE_CONTENT = "管理员${user}您好，您管理的${vm}服务器，收到告警信息：${text}。请尽快处理，详细信息请登录信息资产管理系统查看。"
# 旧版本默认模板（${name} 变量），读取时自动兼容为新模板 ${vm}
LEGACY_TEMPLATE_CONTENT = "管理员${user}您好，您管理的${name}服务器，收到告警信息：${text}。请尽快处理，详细信息请登录信息资产管理系统查看。"
TEMPLATE_VARIABLES = ("user", "vm", "name", "text")
DEFAULT_ENDPOINT = "dysmsapi.aliyuncs.com"
DEFAULT_REGION = "cn-hangzhou"
ALIYUN_API_VERSION = "2017-05-25"

KEY_ACCESS_KEY_ID = "alert_sms_access_key_id_enc"
KEY_ACCESS_KEY_SECRET = "alert_sms_access_key_secret_enc"
KEY_SIGN_NAME = "alert_sms_sign_name"
KEY_TEMPLATE_CODE = "alert_sms_template_code"
KEY_TEMPLATE_CONTENT = "alert_sms_template_content"
KEY_ENDPOINT = "alert_sms_endpoint"
KEY_REGION_ID = "alert_sms_region_id"
KEY_ENABLED = "alert_sms_enabled"
KEY_DAILY_COUNT = "alert_sms_daily_count"
KEY_START_HOUR = "alert_sms_start_hour"
KEY_END_HOUR = "alert_sms_end_hour"
KEY_DEPARTMENT_IDS = "alert_sms_department_ids"
KEY_SEND_TO_MANAGER = "alert_sms_send_to_manager"
KEY_SEND_TO_OWNER = "alert_sms_send_to_owner"
KEY_LAST_SLOT = "alert_sms_last_slot"

CONFIG_KEYS = [
    KEY_ACCESS_KEY_ID, KEY_ACCESS_KEY_SECRET, KEY_SIGN_NAME, KEY_TEMPLATE_CODE,
    KEY_TEMPLATE_CONTENT, KEY_ENDPOINT, KEY_REGION_ID, KEY_ENABLED, KEY_DAILY_COUNT,
    KEY_START_HOUR, KEY_END_HOUR, KEY_DEPARTMENT_IDS, KEY_SEND_TO_MANAGER, KEY_SEND_TO_OWNER,
]

EVENT_STATUS_LABELS = {
    "pending": "待发送",
    "sent": "已发送",
    "partial": "部分发送",
    "failed": "发送失败",
    "skipped": "已跳过",
    "no_recipient": "暂无接收人",
}
RECORD_STATUS_LABELS = {
    "pending": "待发送",
    "sent": "已发送",
    "failed": "发送失败",
    "skipped": "已跳过",
}
TRIGGER_LABELS = {"auto": "自动发送", "manual": "手动发送", "pending": "待发送"}
EVENT_TRIGGER_LABELS = {"schedule": "定时生成", "manual": "手动生成"}


class AliyunSmsError(Exception):
    """阿里云短信接口返回错误或网络异常。"""

    def __init__(self, message: str, code: str = "", request_id: str = "", http_status: int = 0):
        super().__init__(message)
        self.code = code
        self.request_id = request_id
        self.http_status = http_status


# ── 系统设置读写 ──

def _read_settings(db: Session, keys: list[str]) -> dict[str, str]:
    rows = db.query(SystemSetting.key, SystemSetting.value).filter(SystemSetting.key.in_(keys)).all()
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


def _parse_department_ids(raw: str) -> list[int]:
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


def _template_variables(content: str) -> list[str]:
    return re.findall(r"\$\{([^}]+)\}", content or "")


def _validate_template_content(value) -> str:
    """校验短信模板内容；支持变量 user/vm/text（兼容旧模板 name）。"""
    content = str(value or "").replace("\r\n", "\n").strip()
    if not content:
        raise ValueError("短信模板内容不能为空")
    if len(content) > 500:
        raise ValueError("短信模板内容过长（最多 500 个字符）")
    variables = _template_variables(content)
    unknown = [v for v in variables if v not in TEMPLATE_VARIABLES]
    if unknown:
        raise ValueError(
            f"短信模板包含不支持的变量：{', '.join(dict.fromkeys(unknown))}（仅支持 user、vm、text，兼容 name）"
        )
    for required in ("user", "text"):
        if required not in variables:
            raise ValueError(f"短信模板必须包含变量 ${{{required}}}")
    if "vm" not in variables and "name" not in variables:
        raise ValueError("短信模板必须包含服务器变量 ${vm}")
    return content


def _build_template_params(template: str, user: str, server: str, text: str) -> dict:
    """按模板中实际出现的变量组装阿里云 TemplateParam，兼容 ${vm} 与旧 ${name}。"""
    variables = set(_template_variables(template)) or {"user", "vm", "text"}
    params = {}
    if "user" in variables:
        params["user"] = user
    if "text" in variables:
        params["text"] = text
    if "vm" in variables:
        params["vm"] = server
    if "name" in variables:
        params["name"] = server
    return params


def get_sms_config(db: Session) -> dict:
    """读取完整短信配置（含解密后的 AccessKey，仅供服务端使用）。"""
    vals = _read_settings(db, CONFIG_KEYS)
    access_key_id = ""
    access_key_secret = ""
    decrypt_error = ""
    try:
        access_key_id = decrypt_secret(vals.get(KEY_ACCESS_KEY_ID, ""))
        access_key_secret = decrypt_secret(vals.get(KEY_ACCESS_KEY_SECRET, ""))
    except Exception:
        decrypt_error = "已保存的短信 AccessKey 无法解密，请重新填写"
    sign_name = (vals.get(KEY_SIGN_NAME, "") or "").strip()
    template_code = (vals.get(KEY_TEMPLATE_CODE, "") or "").strip() or TEMPLATE_CODE_DEFAULT
    template_content = (vals.get(KEY_TEMPLATE_CONTENT, "") or "").strip()
    if not template_content or template_content == LEGACY_TEMPLATE_CONTENT:
        template_content = TEMPLATE_CONTENT
    endpoint = (vals.get(KEY_ENDPOINT, "") or "").strip() or DEFAULT_ENDPOINT
    region_id = (vals.get(KEY_REGION_ID, "") or "").strip() or DEFAULT_REGION
    configured = bool(access_key_id and access_key_secret and sign_name and template_code)
    return {
        "enabled": vals.get(KEY_ENABLED, "0") == "1",
        "access_key_id": access_key_id,
        "access_key_secret": access_key_secret,
        "sign_name": sign_name,
        "template_code": template_code,
        "template_content": template_content,
        "endpoint": endpoint,
        "region_id": region_id,
        "configured": configured,
        "decrypt_error": decrypt_error,
        "available": bool(vals.get(KEY_ENABLED, "0") == "1" and configured and not decrypt_error),
    }


def mask_access_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}{'*' * max(4, len(key) - 8)}{key[-4:]}"


def get_sms_public_settings(db: Session) -> dict:
    config = get_sms_config(db)
    return {
        "sign_name": config["sign_name"],
        "template_code": config["template_code"],
        "endpoint": config["endpoint"],
        "region_id": config["region_id"],
        "configured": config["configured"],
        "has_access_key_id": bool(config["access_key_id"]),
        "has_access_key_secret": bool(config["access_key_secret"]),
        "masked_access_key_id": mask_access_key(config["access_key_id"]),
        "decrypt_error": config["decrypt_error"],
        "available": config["available"],
        "template_content": config["template_content"],
    }


def _validate_endpoint(endpoint: str) -> str:
    value = (endpoint or DEFAULT_ENDPOINT).strip()
    if len(value) > 300:
        raise ValueError("短信 Endpoint 过长")
    url_value = value if re.match(r"^[a-z][a-z0-9+.-]*://", value, re.I) else f"https://{value}"
    parsed = urlparse(url_value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("阿里云 API Endpoint 格式不正确")
    value = value.rstrip("/")
    return value or DEFAULT_ENDPOINT


def save_sms_config(db: Session, body: dict) -> dict:
    """保存短信凭据/签名/模板配置，Secret 加密存储且接口不回传明文。"""
    existing = get_sms_config(db)
    if body.get("clear_credentials"):
        _write_setting(db, KEY_ACCESS_KEY_ID, "")
        _write_setting(db, KEY_ACCESS_KEY_SECRET, "")
    else:
        provided_id = str(body.get("access_key_id") or "").strip()
        provided_secret = str(body.get("access_key_secret") or "")
        if provided_id and (len(provided_id) < 8 or len(provided_id) > 128 or re.search(r"\s", provided_id)):
            raise ValueError("短信 AccessKey ID 格式不正确")
        if provided_secret and (len(provided_secret) < 10 or len(provided_secret) > 256 or re.search(r"\s", provided_secret)):
            raise ValueError("短信 AccessKey Secret 格式不正确")
        final_id = provided_id or existing["access_key_id"]
        final_secret = provided_secret or existing["access_key_secret"]
        if bool(final_id) != bool(final_secret):
            raise ValueError("短信 AccessKey ID 和 Secret 必须同时配置")
        if provided_id:
            enc = encrypt_secret(provided_id)
            if not enc:
                raise ValueError("短信 AccessKey ID 加密失败，请检查服务器密钥文件")
            _write_setting(db, KEY_ACCESS_KEY_ID, enc)
        if provided_secret:
            enc = encrypt_secret(provided_secret)
            if not enc:
                raise ValueError("短信 AccessKey Secret 加密失败，请检查服务器密钥文件")
            _write_setting(db, KEY_ACCESS_KEY_SECRET, enc)

    if "sign_name" in body:
        sign_name = str(body.get("sign_name") or "").strip()
        if len(sign_name) > 100:
            raise ValueError("短信签名过长（最多 100 个字符）")
        _write_setting(db, KEY_SIGN_NAME, sign_name)
    if "template_code" in body:
        template_code = str(body.get("template_code") or "").strip() or TEMPLATE_CODE_DEFAULT
        if not re.match(r"^[A-Za-z0-9_-]{2,80}$", template_code):
            raise ValueError("短信模板 Code 格式不正确")
        _write_setting(db, KEY_TEMPLATE_CODE, template_code)
    if "template_content" in body:
        template_content = _validate_template_content(body.get("template_content"))
        _write_setting(db, KEY_TEMPLATE_CONTENT, template_content)
    if "endpoint" in body:
        _write_setting(db, KEY_ENDPOINT, _validate_endpoint(str(body.get("endpoint") or "")))
    if "region_id" in body:
        region = str(body.get("region_id") or "").strip() or DEFAULT_REGION
        if not re.match(r"^[a-z0-9-]{2,40}$", region):
            raise ValueError("短信 RegionId 格式不正确")
        _write_setting(db, KEY_REGION_ID, region)
    db.commit()
    return get_sms_public_settings(db)


# ── 发送规则与时段 ──

def compute_send_slots(daily_count: int, start_hour: int, end_hour: int) -> list[str]:
    """在 [start_hour, end_hour] 内均匀生成每日发送时间点（HH:MM）。"""
    daily_count = max(1, min(24, int(daily_count)))
    span = (end_hour - start_hour) * 60
    slots = []
    for i in range(daily_count):
        minute = start_hour * 60 + round((i + 1) * span / daily_count)
        minute = max(0, min(23 * 60 + 59, minute))
        hh, mm = divmod(minute, 60)
        slots.append(f"{hh:02d}:{mm:02d}")
    return slots


def get_rules(db: Session) -> dict:
    vals = _read_settings(db, CONFIG_KEYS)
    daily_count = _parse_int(vals.get(KEY_DAILY_COUNT), 3, 1, 24)
    start_hour = _parse_int(vals.get(KEY_START_HOUR), 8, 0, 22)
    end_hour = _parse_int(vals.get(KEY_END_HOUR), 20, 1, 23)
    if end_hour <= start_hour:
        start_hour, end_hour = 8, 20
    return {
        "enabled": vals.get(KEY_ENABLED, "0") == "1",
        "daily_count": daily_count,
        "start_hour": start_hour,
        "end_hour": end_hour,
        "department_ids": _parse_department_ids(vals.get(KEY_DEPARTMENT_IDS, "[]")),
        "send_to_manager": vals.get(KEY_SEND_TO_MANAGER, "1") == "1",
        "send_to_owner": vals.get(KEY_SEND_TO_OWNER, "1") == "1",
    }


def save_rules(db: Session, body: dict) -> dict:
    current = get_rules(db)
    enabled = bool(body.get("enabled", current["enabled"]))
    daily_count = int(body.get("daily_count", current["daily_count"]))
    start_hour = int(body.get("start_hour", current["start_hour"]))
    end_hour = int(body.get("end_hour", current["end_hour"]))
    if not 1 <= daily_count <= 24:
        raise ValueError("每日发送次数需在 1-24 之间")
    if not 0 <= start_hour <= 22:
        raise ValueError("发送开始时段需在 0-22 点之间")
    if not 1 <= end_hour <= 23:
        raise ValueError("发送结束时段需在 1-23 点之间")
    if end_hour <= start_hour:
        raise ValueError("发送结束时段必须晚于开始时段")
    dept_ids = body.get("department_ids", current["department_ids"]) or []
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
    send_to_manager = bool(body.get("send_to_manager", current["send_to_manager"]))
    send_to_owner = bool(body.get("send_to_owner", current["send_to_owner"]))
    _write_setting(db, KEY_ENABLED, "1" if enabled else "0")
    _write_setting(db, KEY_DAILY_COUNT, str(daily_count))
    _write_setting(db, KEY_START_HOUR, str(start_hour))
    _write_setting(db, KEY_END_HOUR, str(end_hour))
    _write_setting(db, KEY_DEPARTMENT_IDS, json.dumps(clean_dept_ids))
    _write_setting(db, KEY_SEND_TO_MANAGER, "1" if send_to_manager else "0")
    _write_setting(db, KEY_SEND_TO_OWNER, "1" if send_to_owner else "0")
    if "template_content" in body and body.get("template_content") is not None:
        _write_setting(db, KEY_TEMPLATE_CONTENT, _validate_template_content(body.get("template_content")))
    db.commit()
    return get_rules(db)


def _slot_datetimes(rules: dict, day) -> list[datetime]:
    result = []
    for text in compute_send_slots(rules["daily_count"], rules["start_hour"], rules["end_hour"]):
        hh, mm = [int(x) for x in text.split(":")]
        result.append(datetime.combine(day, dt_time(hour=hh, minute=mm)))
    return result


def latest_due_slot(now: datetime, rules: dict) -> datetime | None:
    due = [dt for dt in _slot_datetimes(rules, now.date()) if dt <= now]
    return max(due) if due else None


def next_send_datetime(now: datetime, rules: dict) -> datetime:
    for dt in _slot_datetimes(rules, now.date()):
        if dt > now:
            return dt
    return _slot_datetimes(rules, now.date() + timedelta(days=1))[0]


def get_rules_public(db: Session) -> dict:
    rules = get_rules(db)
    now = datetime.now()
    vals = _read_settings(db, [KEY_LAST_SLOT])
    sms_config = get_sms_config(db)
    return {
        **rules,
        "schedule_times": compute_send_slots(rules["daily_count"], rules["start_hour"], rules["end_hour"]),
        "next_send_at": next_send_datetime(now, rules).strftime("%Y-%m-%d %H:%M"),
        "last_slot": vals.get(KEY_LAST_SLOT, ""),
        "template_code": sms_config["template_code"],
        "template_content": sms_config["template_content"],
    }


# ── 部门范围与手机号 ──

def expand_department_ids(db: Session, selected_ids: list[int]) -> set[int] | None:
    """返回所选部门及全部下级部门 ID；未选择时返回 None 表示全校所有部门。"""
    if not selected_ids:
        return None
    rows = db.query(Department.id, Department.dwbm, Department.lsdwh).all()
    by_code = {r.dwbm: r for r in rows}
    children = defaultdict(list)
    for r in rows:
        children[r.lsdwh or "__root__"].append(r)
    result = set()
    stack = []
    for sid in selected_ids:
        result.add(sid)
        for r in rows:
            if r.id == sid:
                stack.append(r.dwbm)
                break
    guard = 0
    while stack and guard < 10000:
        guard += 1
        code = stack.pop()
        for child in children.get(code, []):
            if child.id not in result:
                result.add(child.id)
                stack.append(child.dwbm)
    return result


def normalize_phone(value) -> str:
    text = re.sub(r"[\s\-()]", "", str(value or "").strip())
    if not text:
        return ""
    if text.startswith("+86"):
        text = text[3:]
    elif text.startswith("0086"):
        text = text[4:]
    elif text.startswith("86") and len(text) == 13:
        text = text[2:]
    if not re.fullmatch(r"\d{6,15}", text):
        return ""
    return text


def pick_user_phone(user: dict | None) -> str:
    if not user:
        return ""
    for raw in (user.get("mobile"), user.get("phone")):
        normalized = normalize_phone(raw)
        if normalized:
            return normalized
    return ""


# ── 阿里云短信客户端 ──

def _percent_encode(value) -> str:
    return quote(str(value), safe="-_.~")


def _normalize_endpoint_url(endpoint: str) -> str:
    value = (endpoint or DEFAULT_ENDPOINT).strip()
    if not re.match(r"^[a-z][a-z0-9+.-]*://", value, re.I):
        value = f"https://{value}"
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise AliyunSmsError("阿里云 API Endpoint 格式不正确")
    return value.rstrip("/")


class AliyunSmsClient:
    """阿里云短信 SendSms 客户端（HMAC-SHA1 签名，POST 表单提交）。"""

    def __init__(self, access_key_id: str, access_key_secret: str, endpoint: str = DEFAULT_ENDPOINT,
                 region_id: str = DEFAULT_REGION):
        if not access_key_id or not access_key_secret:
            raise AliyunSmsError("尚未配置阿里云短信 AccessKey")
        self.access_key_id = access_key_id
        self.access_key_secret = access_key_secret
        self.endpoint = _normalize_endpoint_url(endpoint)
        self.region_id = region_id or DEFAULT_REGION

    def _signed_params(self, action: str, params: dict) -> dict:
        all_params = {
            **params,
            "AccessKeyId": self.access_key_id,
            "Action": action,
            "Format": "JSON",
            "RegionId": self.region_id,
            "SignatureMethod": "HMAC-SHA1",
            "SignatureNonce": str(uuid.uuid4()),
            "SignatureVersion": "1.0",
            "Timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "Version": ALIYUN_API_VERSION,
        }
        clean = {}
        for k, v in all_params.items():
            if v is None:
                continue
            clean[str(k)] = str(v)
        canonical = "&".join(
            f"{_percent_encode(k)}={_percent_encode(clean[k])}" for k in sorted(clean.keys())
        )
        string_to_sign = f"POST&{_percent_encode('/')}&{_percent_encode(canonical)}"
        digest = hmac.new(
            f"{self.access_key_secret}&".encode("utf-8"),
            string_to_sign.encode("utf-8"),
            hashlib.sha1,
        ).digest()
        clean["Signature"] = base64.b64encode(digest).decode("ascii")
        return clean

    def request(self, action: str, params: dict, timeout: int = 25) -> dict:
        signed = self._signed_params(action, params)
        body = "&".join(f"{_percent_encode(k)}={_percent_encode(v)}" for k, v in signed.items())
        try:
            response = requests.post(
                self.endpoint,
                data=body.encode("utf-8"),
                headers={
                    "Content-Type": "application/x-www-form-urlencoded;charset=utf-8",
                    "Accept": "application/json",
                    "User-Agent": "OmniView/1.0",
                },
                timeout=timeout,
            )
        except requests.exceptions.Timeout as exc:
            raise AliyunSmsError("连接阿里云短信 API 超时，请检查网络、Endpoint 或代理设置") from exc
        except requests.exceptions.RequestException as exc:
            raise AliyunSmsError(f"连接阿里云短信 API 失败：{exc}") from exc
        text = response.text or ""
        try:
            payload = json.loads(text) if text else {}
        except Exception as exc:
            raise AliyunSmsError(
                "阿里云返回了无法解析的内容，请检查 Endpoint 是否指向短信 API",
                http_status=response.status_code,
            ) from exc
        ok = response.ok and (not payload.get("Code") or payload.get("Code") == "OK")
        if not ok:
            code = payload.get("Code") or f"HTTP_{response.status_code}"
            message = payload.get("Message") or f"阿里云 API 请求失败（HTTP {response.status_code}）"
            request_id = payload.get("RequestId") or ""
            suffix = f"（RequestId: {request_id}）" if request_id else ""
            raise AliyunSmsError(
                f"{message}{suffix}", code=code, request_id=request_id, http_status=response.status_code,
            )
        return payload

    def send_sms(self, phones: list[str], sign_name: str, template_code: str,
                 template_param: dict | None = None, out_id: str = "") -> dict:
        params = {
            "PhoneNumbers": ",".join(phones),
            "SignName": sign_name,
            "TemplateCode": template_code,
        }
        if template_param is not None:
            serialized = json.dumps(template_param or {}, ensure_ascii=False, separators=(",", ":"))
            if serialized and serialized != "{}":
                params["TemplateParam"] = serialized
        if out_id:
            params["OutId"] = out_id
        return self.request("SendSms", params, timeout=25)


def _client_from_config(config: dict) -> AliyunSmsClient:
    if config.get("decrypt_error"):
        raise ValueError(config["decrypt_error"])
    if not config.get("configured"):
        raise ValueError("短信通知尚未配置完整，请先在系统设置中填写 AccessKey、短信签名和模板 Code")
    return AliyunSmsClient(
        access_key_id=config["access_key_id"],
        access_key_secret=config["access_key_secret"],
        endpoint=config["endpoint"],
        region_id=config["region_id"],
    )


def _truncate(value, max_len: int = 20) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) > max_len:
        return text[:max_len]
    return text


def _render_preview(params: dict, template: str | None = None) -> str:
    content = (template or "").strip() or TEMPLATE_CONTENT
    local = dict(params or {})
    if "vm" not in local and "name" in local:
        local["vm"] = local["name"]
    if "name" not in local and "vm" in local:
        local["name"] = local["vm"]
    for key in ("user", "vm", "name", "text"):
        content = content.replace("${" + key + "}", str(local.get(key, "")))
    return content


def send_test_sms(db: Session, phone: str, name: str = "测试用户") -> dict:
    config = get_sms_config(db)
    client = _client_from_config(config)
    normalized = normalize_phone(phone)
    if not normalized:
        raise ValueError("请输入正确的手机号")
    template = config.get("template_content") or TEMPLATE_CONTENT
    params = _build_template_params(
        template,
        user=_truncate(name or "管理员", 20),
        server="测试服务器",
        text="测试告警信息",
    )
    result = client.send_sms(
        phones=[normalized],
        sign_name=config["sign_name"],
        template_code=config["template_code"],
        template_param=params,
        out_id=f"omniview-alert-test-{int(time.time())}",
    )
    return {
        "phone": normalized,
        "request_id": result.get("RequestId") or "",
        "biz_id": result.get("BizId") or "",
        "content_preview": _render_preview(params, template),
    }


# ── 事件生成 ──

def _split_tokens(value) -> list[str]:
    if not value:
        return []
    out = []
    for tok in str(value).replace(";", ",").replace("，", ",").split(","):
        tok = tok.strip()
        if tok and tok not in out:
            out.append(tok)
    return out


def _load_active_users(db: Session) -> tuple[dict, dict, dict]:
    rows = db.query(
        User.id, User.name, User.username, User.gh, User.mobile, User.phone, User.department_id,
    ).filter(User.is_active == True).all()  # noqa: E712
    by_id = {}
    by_gh = {}
    by_name = defaultdict(list)
    for r in rows:
        item = {
            "id": r.id,
            "name": (r.name or r.username or "").strip(),
            "username": r.username or "",
            "gh": str(r.gh or "").strip(),
            "mobile": r.mobile or "",
            "phone": r.phone or "",
            "department_id": r.department_id,
        }
        by_id[r.id] = item
        if item["gh"]:
            by_gh[item["gh"]] = item
        if item["name"]:
            by_name[item["name"]].append(item)
    by_name_unique = {k: v[0] for k, v in by_name.items() if len(v) == 1}
    return by_id, by_gh, by_name_unique


def _resolve_user(by_id, by_gh, by_name, gh, name):
    gh_text = str(gh or "").strip()
    if gh_text and gh_text in by_gh:
        return by_gh[gh_text]
    name_text = str(name or "").strip()
    if name_text and name_text in by_name:
        return by_name[name_text]
    return None


def _get_new_unhandled_alert_rows(db: Session):
    """读取尚未进入任何短信事件的未处置告警（仅取必要字段，避免加载 raw_json）。"""
    return db.query(
        QianXinAlert.id, QianXinAlert.alert_uuid, QianXinAlert.device_id,
        QianXinAlert.machine_uuid, QianXinAlert.machine_name, QianXinAlert.inner_ip,
        QianXinAlert.level_desc, QianXinAlert.standard_timestamp,
    ).outerjoin(
        AlertSmsEventAlert, AlertSmsEventAlert.alert_id == QianXinAlert.id
    ).filter(
        AlertSmsEventAlert.id.is_(None),
        or_(QianXinAlert.deal_status.is_(None), QianXinAlert.deal_status != 1),
    ).order_by(QianXinAlert.standard_timestamp.asc(), QianXinAlert.id.asc()).all()


def _server_name_param(server_names: list[str]) -> str:
    names = list(server_names)
    if not names:
        return "相关"
    if len(names) == 1:
        value = _truncate(names[0], 20).rstrip(" .-_、,，:：")
        return value or "相关"
    suffix = f"等{len(names)}台"
    base_max = max(1, 20 - len(suffix))
    base = _truncate(names[0], base_max).rstrip(" .-_、,，:：") or "服务器"
    return (base + suffix)[:20]


def _text_param(alert_count: int, critical: int, high: int) -> str:
    base = f"新增{alert_count}条告警"
    extra = []
    if critical:
        extra.append(f"严重{critical}")
    if high:
        extra.append(f"高危{high}")
    if extra:
        candidate = f"{base}({'/'.join(extra)})"
        if len(candidate) <= 20:
            return candidate
    return _truncate(base, 20)


def build_event_from_new_alerts(db: Session, trigger_type: str = "schedule",
                                period_key: str | None = None,
                                auto_send: bool = True) -> dict:
    """将新增未处置告警生成事件和接收人记录。

    返回 {"created": bool, "event_id": int|None, "message": str, ...}
    """
    from app.api.security_ops import _SecurityContext

    rules = get_rules(db)
    sms_config = get_sms_config(db)
    alert_rows = _get_new_unhandled_alert_rows(db)
    if not alert_rows:
        return {"created": False, "event_id": None, "message": "暂无新增未处置告警，不生成发送内容"}

    ctx = _SecurityContext(db)
    by_id, by_gh, by_name = _load_active_users(db)
    allowed_dept_ids = expand_department_ids(db, rules["department_ids"])

    servers = list(ctx.servers.values())
    server_by_key = {}
    server_by_ip = {}
    for srv in servers:
        server_by_key[(srv.device_id, srv.machine_uuid or "")] = srv
        for ip in _split_tokens(srv.ipv4) + _split_tokens(srv.intranet_ip):
            server_by_ip[(srv.device_id, ip)] = srv
    server_cache = {}

    def server_info(row):
        srv = server_by_key.get((row.device_id, row.machine_uuid or ""))
        if srv is None:
            for ip in _split_tokens(row.inner_ip):
                srv = server_by_ip.get((row.device_id, ip))
                if srv is not None:
                    break
        cache_key = srv.id if srv is not None else f"row:{row.device_id}:{row.machine_uuid}:{row.inner_ip}"
        if cache_key in server_cache:
            return server_cache[cache_key]
        vm = ctx.match_vm(srv) if srv is not None else None
        display_name = (vm["vm_name"] if vm else "") or (srv.machine_name if srv else "") or row.machine_name or "未知服务器"
        info = {
            "server": srv,
            "vm": vm,
            "server_key": srv.id if srv is not None else f"name:{display_name}",
            "display_name": display_name,
            "department_id": vm["department_id"] if vm else None,
        }
        server_cache[cache_key] = info
        return info

    event_severity = {"critical": 0, "high": 0, "middle": 0, "low": 0}
    event_server_keys = set()
    event_alert_ids = []
    # recipients[user_id] = {...}
    recipients: dict[int, dict] = {}

    def ensure_recipient(user: dict, role_label: str, vm: dict | None):
        rec = recipients.get(user["id"])
        if rec is None:
            rec = {
                "user": user,
                "roles": set(),
                "servers": {},
                "alert_count": 0,
                "critical": 0, "high": 0, "middle": 0, "low": 0,
                "department_id": user.get("department_id"),
                "department_name": ctx.depts.get(user.get("department_id"), ""),
            }
            recipients[user["id"]] = rec
        rec["roles"].add(role_label)
        return rec

    for row in alert_rows:
        event_alert_ids.append(row.id)
        level = (row.level_desc or "").upper()
        sev = "critical" if level == "CRITICAL_RISK" else (
            "high" if level == "HIGH_RISK" else (
                "middle" if level == "MIDDLE_RISK" else "low"
            )
        )
        event_severity[sev] += 1
        info = server_info(row)
        event_server_keys.add(info["server_key"])
        vm = info["vm"]
        server_name = info["display_name"]
        if allowed_dept_ids is not None:
            if not vm or vm.get("department_id") not in allowed_dept_ids:
                continue

        # 收件人：关联信息系统管理员；虚拟机负责人 + 关联信息系统负责人
        recipient_entries: list[tuple[dict, str]] = []
        vm_name = vm["vm_name"] if vm else ""
        systems = ctx.vm_systems.get(vm_name, []) if vm_name else []
        if rules["send_to_manager"]:
            for sys in systems:
                manager = _resolve_user(by_id, by_gh, by_name, sys.get("manager_gh"), sys.get("manager_name"))
                if manager:
                    recipient_entries.append((manager, "管理员"))
        if rules["send_to_owner"]:
            if vm and vm.get("owner_user_id") in by_id:
                recipient_entries.append((by_id[vm["owner_user_id"]], "负责人"))
            for sys in systems:
                owner = _resolve_user(by_id, by_gh, by_name, sys.get("owner_gh"), sys.get("owner_name"))
                if owner:
                    recipient_entries.append((owner, "负责人"))

        seen_recipients = set()
        for user, role_label in recipient_entries:
            idx_key = (user["id"], role_label)
            if idx_key in seen_recipients:
                continue
            seen_recipients.add(idx_key)
            rec = ensure_recipient(user, role_label, vm)
            rec["alert_count"] += 1
            rec[sev] += 1
            srv_stat = rec["servers"].setdefault(server_name, {
                "count": 0, "critical": 0, "high": 0, "middle": 0, "low": 0,
            })
            srv_stat["count"] += 1
            srv_stat[sev] += 1

    now = datetime.now()
    if rules["enabled"] and sms_config["configured"] and not sms_config["decrypt_error"]:
        initial_note = "已按规则自动发送"
        auto_ok = True
    elif not rules["enabled"]:
        initial_note = "自动发送开关已关闭，记录待手动发送"
        auto_ok = False
    else:
        initial_note = "短信配置未完成，记录待手动发送"
        auto_ok = False

    event = AlertSmsEvent(
        period_key=period_key or now.strftime("%Y-%m-%d %H:%M"),
        trigger_type=trigger_type,
        generated_at=now,
        alert_count=len(alert_rows),
        critical_count=event_severity["critical"],
        high_count=event_severity["high"],
        middle_count=event_severity["middle"],
        low_count=event_severity["low"],
        server_count=len(event_server_keys),
        recipient_count=len(recipients),
        status="pending",
        status_note=initial_note,
    )
    db.add(event)
    db.flush()

    # 写入事件-告警关联，确保同一告警仅处理一次
    link_rows = [
        {"event_id": event.id, "alert_id": row.id, "alert_uuid": row.alert_uuid or ""}
        for row in alert_rows
    ]
    for i in range(0, len(link_rows), 2000):
        db.bulk_insert_mappings(AlertSmsEventAlert, link_rows[i:i + 2000])

    records = []
    for rec in recipients.values():
        user = rec["user"]
        roles = "、".join(r for r in ("管理员", "负责人") if r in rec["roles"])
        server_stats = rec["servers"]
        sorted_servers = sorted(
            server_stats.items(),
            key=lambda kv: (-kv[1]["critical"], -kv[1]["high"], -kv[1]["count"], kv[0].lower()),
        )
        server_names = "、".join(name for name, _ in sorted_servers)
        phone = pick_user_phone(user)
        template_user = _truncate(user.get("name") or user.get("username") or "管理员", 20)
        template_name = _server_name_param([name for name, _ in sorted_servers])
        template_text = _text_param(rec["alert_count"], rec["critical"], rec["high"])
        template = sms_config.get("template_content") or TEMPLATE_CONTENT
        preview_params = _build_template_params(
            template, user=template_user, server=template_name, text=template_text,
        )
        preview = _render_preview(preview_params, template)
        if not phone:
            status = "skipped"
            reason = "未配置手机号"
        else:
            status = "pending"
            reason = "" if auto_ok else initial_note
        records.append(AlertSmsRecord(
            event_id=event.id,
            user_id=user["id"],
            user_name=user.get("name") or user.get("username") or "",
            user_gh=user.get("gh") or "",
            mobile=phone,
            department_id=rec["department_id"],
            department_name=rec["department_name"] or "",
            role_type=roles,
            server_count=len(server_stats),
            alert_count=rec["alert_count"],
            critical_count=rec["critical"],
            high_count=rec["high"],
            middle_count=rec["middle"],
            low_count=rec["low"],
            server_names=server_names[:2000],
            template_user=template_user,
            template_name=template_name,
            template_text=template_text,
            content_preview=preview,
            status=status,
            status_reason=reason,
            trigger_type="pending",
        ))
    if records:
        db.add_all(records)
    db.commit()
    if not records:
        event.status = "no_recipient"
        event.status_note = initial_note + "；当前规则范围内没有匹配的接收人"
        db.commit()
    elif auto_ok and auto_send:
        _auto_send_event_records(db, event, sms_config)
    else:
        _refresh_event_status(db, event)
    db.refresh(event)
    return {
        "created": True,
        "event_id": event.id,
        "message": f"已生成告警短信事件（新增告警 {event.alert_count} 条，接收人 {event.recipient_count} 人）",
        "auto_sent": auto_ok and auto_send,
    }


def _send_record_with_client(client: AliyunSmsClient, config: dict, record: AlertSmsRecord) -> dict:
    if not record.mobile:
        raise ValueError("接收人未配置有效手机号，无法发送")
    template = config.get("template_content") or TEMPLATE_CONTENT
    template_params = _build_template_params(
        template,
        user=record.template_user,
        server=record.template_name,
        text=record.template_text,
    )
    return client.send_sms(
        phones=[record.mobile],
        sign_name=config["sign_name"],
        template_code=config["template_code"],
        template_param=template_params,
        out_id=f"omniview-alert-{record.event_id}-{record.id}",
    )


def _auto_send_event_records(db: Session, event: AlertSmsEvent, sms_config: dict):
    try:
        client = _client_from_config(sms_config)
    except ValueError as exc:
        event.status_note = f"自动发送失败：{exc}"
        _refresh_event_status(db, event)
        return
    records = db.query(AlertSmsRecord).filter(
        AlertSmsRecord.event_id == event.id,
        AlertSmsRecord.status == "pending",
    ).order_by(AlertSmsRecord.id.asc()).all()
    sent_any = False
    for record in records:
        if not record.mobile:
            record.status = "skipped"
            record.status_reason = "未配置手机号"
            db.commit()
            continue
        try:
            result = _send_record_with_client(client, sms_config, record)
            record.status = "sent"
            record.trigger_type = "auto"
            record.sent_at = datetime.now()
            record.request_id = (result.get("RequestId") or "")[:128]
            record.biz_id = (result.get("BizId") or "")[:128]
            record.status_reason = ""
            record.error_message = ""
            sent_any = True
        except Exception as exc:
            record.status = "failed"
            record.trigger_type = "auto"
            record.status_reason = "自动发送失败"
            record.error_message = str(exc)[:1000]
        db.commit()
        try:
            time.sleep(0.12)
        except Exception:
            pass
    if sent_any:
        event.status_note = "已按规则自动发送"
    else:
        pending_left = db.query(AlertSmsRecord).filter(
            AlertSmsRecord.event_id == event.id, AlertSmsRecord.status == "pending"
        ).count()
        if pending_left == 0:
            event.status_note = "没有可发送的有效手机号"
    _refresh_event_status(db, event)


def _refresh_event_status(db: Session, event: AlertSmsEvent):
    rows = db.query(AlertSmsRecord.status).filter(AlertSmsRecord.event_id == event.id).all()
    statuses = [r[0] for r in rows]
    if not statuses:
        event.status = "no_recipient"
    else:
        has_pending = any(s == "pending" for s in statuses)
        has_sent = any(s == "sent" for s in statuses)
        has_failed = any(s == "failed" for s in statuses)
        if has_pending:
            event.status = "partial" if (has_sent or has_failed) else "pending"
        elif has_failed:
            event.status = "partial" if has_sent else "failed"
        elif has_sent:
            event.status = "sent"
        else:
            event.status = "skipped"
    db.commit()


def process_scheduled_alert_sms(db: Session | None = None) -> dict:
    """调度器入口：每天在配置的发送时段生成一次新告警事件。"""
    own_session = db is None
    if own_session:
        from app.database import SessionLocal
        db = SessionLocal()
    try:
        rules = get_rules(db)
        now = datetime.now()
        slot = latest_due_slot(now, rules)
        if slot is None:
            return {"created": False, "message": "尚未到发送时段"}
        slot_key = slot.strftime("%Y-%m-%d %H:%M")
        last_slot = _read_settings(db, [KEY_LAST_SLOT]).get(KEY_LAST_SLOT, "")
        if last_slot and last_slot >= slot_key:
            return {"created": False, "message": "当前时段已处理"}
        # 先记录当前时段，即使没有新告警也不重复检查；异常时回滚由外层处理
        _write_setting(db, KEY_LAST_SLOT, slot_key)
        db.commit()
        result = build_event_from_new_alerts(db, trigger_type="schedule", period_key=slot_key)
        return result
    finally:
        if own_session:
            db.close()


# ── 手动发送 ──

def manual_send_record(db: Session, record_id: int) -> dict:
    record = db.query(AlertSmsRecord).filter(AlertSmsRecord.id == record_id).first()
    if not record:
        raise LookupError("发送记录不存在")
    if record.status == "sent":
        raise ValueError("该发送记录已发送，不能重复发送")
    if not record.mobile:
        raise ValueError("接收人未配置有效手机号，无法发送")
    config = get_sms_config(db)
    client = _client_from_config(config)
    try:
        result = _send_record_with_client(client, config, record)
    except Exception as exc:
        record.status = "failed"
        record.trigger_type = "manual"
        record.status_reason = "手动发送失败"
        record.error_message = str(exc)[:1000]
        db.commit()
        event = db.query(AlertSmsEvent).get(record.event_id)
        if event:
            _refresh_event_status(db, event)
        raise
    record.status = "sent"
    record.trigger_type = "manual"
    record.sent_at = datetime.now()
    record.request_id = (result.get("RequestId") or "")[:128]
    record.biz_id = (result.get("BizId") or "")[:128]
    record.status_reason = ""
    record.error_message = ""
    db.commit()
    event = db.query(AlertSmsEvent).get(record.event_id)
    if event:
        _refresh_event_status(db, event)
    db.refresh(record)
    return serialize_record(record)


# ── 查询与序列化 ──

def _iso(dt) -> str | None:
    return dt.isoformat() if dt else None


def serialize_record(record: AlertSmsRecord) -> dict:
    return {
        "id": record.id,
        "event_id": record.event_id,
        "user_id": record.user_id,
        "user_name": record.user_name or "",
        "user_gh": record.user_gh or "",
        "mobile": record.mobile or "",
        "department_name": record.department_name or "",
        "role_type": record.role_type or "",
        "server_count": int(record.server_count or 0),
        "server_names": record.server_names or "",
        "alert_count": int(record.alert_count or 0),
        "critical_count": int(record.critical_count or 0),
        "high_count": int(record.high_count or 0),
        "middle_count": int(record.middle_count or 0),
        "low_count": int(record.low_count or 0),
        "template_user": record.template_user or "",
        "template_name": record.template_name or "",
        "template_vm": record.template_name or "",
        "template_text": record.template_text or "",
        "content_preview": record.content_preview or "",
        "status": record.status or "pending",
        "status_label": RECORD_STATUS_LABELS.get(record.status or "pending", record.status or ""),
        "status_reason": record.status_reason or "",
        "trigger_type": record.trigger_type or "pending",
        "trigger_label": TRIGGER_LABELS.get(record.trigger_type or "pending", record.trigger_type or ""),
        "sent_at": _iso(record.sent_at),
        "request_id": record.request_id or "",
        "biz_id": record.biz_id or "",
        "error_message": record.error_message or "",
        "created_at": _iso(record.created_at),
    }


def _event_record_counts(db: Session, event_ids: list[int]) -> dict[int, dict]:
    out = {}
    if not event_ids:
        return out
    rows = db.query(
        AlertSmsRecord.event_id, AlertSmsRecord.status, func.count(AlertSmsRecord.id)
    ).filter(AlertSmsRecord.event_id.in_(event_ids)).group_by(
        AlertSmsRecord.event_id, AlertSmsRecord.status
    ).all()
    for eid, status, cnt in rows:
        d = out.setdefault(eid, {"pending": 0, "sent": 0, "failed": 0, "skipped": 0})
        d[status] = int(cnt or 0)
    return out


def serialize_event(event: AlertSmsEvent, counts: dict | None = None) -> dict:
    counts = counts or {"pending": 0, "sent": 0, "failed": 0, "skipped": 0}
    return {
        "id": event.id,
        "period_key": event.period_key or "",
        "trigger_type": event.trigger_type or "schedule",
        "trigger_label": EVENT_TRIGGER_LABELS.get(event.trigger_type or "schedule", event.trigger_type or ""),
        "generated_at": _iso(event.generated_at),
        "alert_count": int(event.alert_count or 0),
        "critical_count": int(event.critical_count or 0),
        "high_count": int(event.high_count or 0),
        "middle_count": int(event.middle_count or 0),
        "low_count": int(event.low_count or 0),
        "server_count": int(event.server_count or 0),
        "recipient_count": int(event.recipient_count or 0),
        "status": event.status or "pending",
        "status_label": EVENT_STATUS_LABELS.get(event.status or "pending", event.status or ""),
        "status_note": event.status_note or "",
        "record_sent": counts.get("sent", 0),
        "record_pending": counts.get("pending", 0),
        "record_failed": counts.get("failed", 0),
        "record_skipped": counts.get("skipped", 0),
    }


def get_overview(db: Session) -> dict:
    rules_public = get_rules_public(db)
    sms = get_sms_public_settings(db)
    now = datetime.now()
    today_start = datetime.combine(now.date(), dt_time.min)
    tomorrow = today_start + timedelta(days=1)

    events_total = db.query(func.count(AlertSmsEvent.id)).scalar() or 0
    events_today = db.query(func.count(AlertSmsEvent.id)).filter(
        AlertSmsEvent.generated_at >= today_start, AlertSmsEvent.generated_at < tomorrow,
    ).scalar() or 0
    alerts_total = db.query(func.coalesce(func.sum(AlertSmsEvent.alert_count), 0)).scalar() or 0
    alerts_today = db.query(func.coalesce(func.sum(AlertSmsEvent.alert_count), 0)).filter(
        AlertSmsEvent.generated_at >= today_start, AlertSmsEvent.generated_at < tomorrow,
    ).scalar() or 0

    status_rows = db.query(AlertSmsRecord.status, func.count(AlertSmsRecord.id)).group_by(
        AlertSmsRecord.status
    ).all()
    rec_counts = {"pending": 0, "sent": 0, "failed": 0, "skipped": 0}
    for status, cnt in status_rows:
        rec_counts[status] = int(cnt or 0)
    records_today = db.query(func.count(AlertSmsRecord.id)).filter(
        AlertSmsRecord.created_at >= today_start, AlertSmsRecord.created_at < tomorrow,
    ).scalar() or 0
    manual_sent = db.query(func.count(AlertSmsRecord.id)).filter(
        AlertSmsRecord.trigger_type == "manual", AlertSmsRecord.status == "sent",
    ).scalar() or 0
    unprocessed_alerts = db.query(func.count(QianXinAlert.id)).outerjoin(
        AlertSmsEventAlert, AlertSmsEventAlert.alert_id == QianXinAlert.id
    ).filter(
        AlertSmsEventAlert.id.is_(None),
        or_(QianXinAlert.deal_status.is_(None), QianXinAlert.deal_status != 1),
    ).scalar() or 0

    return {
        "summary": {
            "events_total": int(events_total),
            "events_today": int(events_today),
            "alerts_total": int(alerts_total),
            "alerts_today": int(alerts_today),
            "records_total": sum(rec_counts.values()),
            "records_today": int(records_today),
            "records_pending": rec_counts["pending"],
            "records_sent": rec_counts["sent"],
            "records_failed": rec_counts["failed"],
            "records_skipped": rec_counts["skipped"],
            "manual_sent_total": int(manual_sent),
            "unprocessed_alerts": int(unprocessed_alerts),
        },
        "rules": rules_public,
        "sms": sms,
        "server_time": now.strftime("%Y-%m-%d %H:%M:%S"),
    }


def get_event_detail(db: Session, event_id: int) -> dict | None:
    event = db.query(AlertSmsEvent).filter(AlertSmsEvent.id == event_id).first()
    if not event:
        return None
    records = db.query(AlertSmsRecord).filter(
        AlertSmsRecord.event_id == event.id
    ).order_by(AlertSmsRecord.id.asc()).all()
    counts = {"pending": 0, "sent": 0, "failed": 0, "skipped": 0}
    for r in records:
        counts[r.status] = counts.get(r.status, 0) + 1
    return {
        "event": serialize_event(event, counts),
        "records": [serialize_record(r) for r in records],
    }


def list_events(db: Session, page: int, size: int, status: str = "") -> dict:
    q = db.query(AlertSmsEvent)
    if status:
        q = q.filter(AlertSmsEvent.status == status)
    total = q.count()
    rows = q.order_by(AlertSmsEvent.generated_at.desc(), AlertSmsEvent.id.desc()).offset(
        (page - 1) * size
    ).limit(size).all()
    counts_map = _event_record_counts(db, [e.id for e in rows])
    items = [serialize_event(e, counts_map.get(e.id)) for e in rows]
    pages = (total + size - 1) // size if total > 0 else 0
    return {"items": items, "total": total, "page": page, "size": size, "pages": pages}


def list_records(db: Session, page: int, size: int, status: str = "",
                 event_id: int | None = None, search: str = "") -> dict:
    q = db.query(AlertSmsRecord)
    if status:
        q = q.filter(AlertSmsRecord.status == status)
    if event_id is not None:
        q = q.filter(AlertSmsRecord.event_id == event_id)
    if search:
        kw = f"%{search.strip()}%"
        q = q.filter(or_(
            AlertSmsRecord.user_name.like(kw),
            AlertSmsRecord.user_gh.like(kw),
            AlertSmsRecord.mobile.like(kw),
            AlertSmsRecord.server_names.like(kw),
            AlertSmsRecord.department_name.like(kw),
            AlertSmsRecord.content_preview.like(kw),
        ))
    total = q.count()
    rows = q.order_by(AlertSmsRecord.created_at.desc(), AlertSmsRecord.id.desc()).offset(
        (page - 1) * size
    ).limit(size).all()
    event_ids = list({r.event_id for r in rows})
    event_map = {}
    if event_ids:
        for e in db.query(AlertSmsEvent).filter(AlertSmsEvent.id.in_(event_ids)).all():
            event_map[e.id] = e
    items = []
    for r in rows:
        data = serialize_record(r)
        ev = event_map.get(r.event_id)
        data["period_key"] = ev.period_key if ev else ""
        data["event_generated_at"] = _iso(ev.generated_at) if ev else None
        items.append(data)
    pages = (total + size - 1) // size if total > 0 else 0
    return {"items": items, "total": total, "page": page, "size": size, "pages": pages}
