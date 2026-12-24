"""奇安信椒图（云锁）API 采集引擎"""
import hashlib
import json
import time
import asyncio
import logging
from datetime import datetime

import urllib3
import requests

from app.database import SessionLocal
from app.models.qax import QianXinDevice, QianXinServer, QianXinPort, QianXinProcess, QianXinSoftware, QianXinAlert

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
logger = logging.getLogger(__name__)

# 告警同步参数
ALERT_INITIAL_DAYS = 2            # 首次同步回溯天数
ALERT_OVERLAP_MS = 2 * 3600 * 1000  # 增量同步前后重叠 2 小时，防漏
ALERT_PAGE_SIZE = 500             # 每页条数（接口支持 1000，500 响应约 4MB）
ALERT_MAX_PAGES = 100             # 单次同步最多页数（上限 5 万条）


class QianXinClient:
    """奇安信云锁 API 客户端"""

    def __init__(self, base_url: str, uuid: str, secret: str, timeout: int = 30):
        self.base_url = base_url.rstrip("/")
        self.uuid = uuid
        self.secret = secret
        self.timeout = timeout

    def _generate_token(self) -> str:
        timestamp = str(int(time.time()))
        raw = self.uuid + self.secret + timestamp
        secret_md5 = hashlib.md5(raw.encode()).hexdigest()
        return secret_md5 + self.uuid + timestamp

    def _headers(self) -> dict:
        return {
            "Api-Token": self._generate_token(),
            "Content-Type": "application/json",
        }

    def _post(self, path: str, body: dict = None) -> dict:
        url = f"{self.base_url}{path}"
        resp = requests.post(
            url,
            json=body or {},
            headers=self._headers(),
            timeout=self.timeout,
            verify=False,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") in (1, "1", 200):
            return data
        raise RuntimeError(f"API 返回错误: code={data.get('code')}, msg={data.get('msg', data.get('message', ''))}")

    def get_server_list(self, page: int = 1, size: int = 10) -> dict:
        """获取服务器列表（单页），返回原始 API 响应用于分页判断。"""
        return self._post(
            "/api/assetSrv/machineController/searchMachineList",
            {"currentPage": page, "maxResults": size},
        )

    def get_all_servers(self, page_size: int = 100) -> list:
        """遍历所有分页，获取全部服务器列表。"""
        return self._get_all_pages(
            "/api/assetSrv/machineController/searchMachineList",
            {},
            page_size,
        )

    def _get_all_pages(self, path: str, base_body: dict, page_size: int = 100) -> list:
        """通用分页遍历，返回全部数据。"""
        all_items = []
        page = 1
        total = 0
        while True:
            body = {**base_body, "currentPage": page, "maxResults": page_size}
            result = self._post(path, body)
            items = _safe_list(result)
            if not items:
                break
            all_items.extend(items)
            inner = result.get("data")
            if isinstance(inner, dict):
                total = inner.get("total") or inner.get("totalCount") or total
            total = result.get("total") or result.get("totalCount") or total
            if total > 0 and len(all_items) >= total:
                break
            page += 1
            if page > 200:
                break
        return all_items

    def get_server_ports(self, machine_uuid: str) -> list:
        return self._get_all_pages(
            "/api/assetSrv/portController/searchMachineUuidPortList",
            {"machineUuid": machine_uuid},
        )

    def get_server_processes(self, machine_uuid: str) -> list:
        return self._get_all_pages(
            "/api/assetSrv/processController/searchMachineUuidProcessList",
            {"machineUuid": machine_uuid},
        )

    def get_server_software(self, machine_uuid: str) -> list:
        return self._get_all_pages(
            "/api/assetSrv/softwareAppController/searchMachineUuidUserList",
            {"machineUuid": machine_uuid},
        )

    def get_server_hardware(self, machine_uuid: str) -> dict:
        """获取服务器硬件配置（操作系统、CPU、内存、磁盘等）。"""
        res = self._post(
            "/api/assetSrv/machineController/searchMachineUuidHardware",
            {"machineUuid": machine_uuid},
        )
        data = res.get("data")
        return data if isinstance(data, dict) else {}

    # ── 告警信息（威胁总览-威胁列表） ──

    def get_threat_list(self, page: int = 1, size: int = 500,
                        start_time: int = 0, end_time: int = 0) -> dict:
        """获取威胁总览-威胁列表（单页）。startTime/endTime 必填，毫秒时间戳。"""
        return self._post(
            "/api/eventSrv/threatOverviewController/listThreat",
            {
                "currentPage": page,
                "maxResults": size,
                "startTime": int(start_time),
                "endTime": int(end_time),
            },
        )

    def get_all_alerts(self, start_time: int, end_time: int,
                       page_size: int = ALERT_PAGE_SIZE,
                       max_pages: int = ALERT_MAX_PAGES) -> list:
        """按时间窗口分页获取告警信息（接口默认按时间升序返回）。"""
        all_items = []
        page = 1
        while page <= max_pages:
            result = self.get_threat_list(page, page_size, start_time, end_time)
            items = _safe_list(result)
            if not items:
                break
            all_items.extend(items)
            inner = result.get("data")
            total = inner.get("total") if isinstance(inner, dict) else 0
            if not total or len(all_items) >= int(total):
                break
            page += 1
        return all_items


def _to_int(val):
    """安全转换为 int，空值/非数字返回 None。"""
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        try:
            return int(float(val))
        except (TypeError, ValueError):
            return None


def _safe_list(data: dict, key: str = "list") -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in (key, "data", "rows", "items", "result", "records"):
            val = data.get(k)
            if isinstance(val, list):
                return val
        inner = data.get("data")
        if isinstance(inner, dict):
            for k in (key, "rows", "items", "list", "result"):
                val = inner.get(k)
                if isinstance(val, list):
                    return val
    return []


def _update_scan_log(scan_log_id: int, success: bool, server_count: int, error_msg: str | None = None):
    """更新扫描日志为最终状态。"""
    from app.models.scan_log import ScanLog, ScanStatus

    try:
        _db = SessionLocal()
        try:
            log = _db.query(ScanLog).get(scan_log_id)
            if log:
                log.status = ScanStatus.success if success else ScanStatus.failed
                log.hosts_found = server_count
                log.error_message = error_msg
                log.completed_at = datetime.now()
                log.progress_pct = 100 if success else 0
                log.current_step = ""
                if log.started_at:
                    log.duration_seconds = round((datetime.now() - log.started_at).total_seconds(), 1)
                _db.commit()
        finally:
            _db.close()
    except Exception:
        logger.exception("更新椒图扫描日志失败 scan_log_id=%s", scan_log_id)


def _update_scan_log_failed(scan_log_id: int | None, server_count: int, error_msg: str):
    """提前终止时更新扫描日志为失败。"""
    if not scan_log_id:
        return
    _update_scan_log(scan_log_id, False, server_count, error_msg)


async def _run_qax_scan_async(device_id: int, scan_log_id: int | None = None):
    """异步扫描椒图设备，采集服务器清单及端口/进程/软件详情并写入数据库。

    分阶段执行，避免在 API 调用期间持有数据库会话：
    1. 快照旧服务器数据（用于变更历史 diff）
    2. 通过 API 获取服务器列表
    3. 写入服务器基本信息（短事务）
    4. 逐台采集详情并独立写入（每台服务器一个短事务）
    5. 写入变更历史 + 更新设备状态

    注意：最外层 try/except 确保无论何种异常都能更新设备状态和扫描日志。
    """
    from app.models.scan_log import ScanLog, ScanStatus
    from app.services.history_service import detect_qax_changes
    from app.services.scan_step_service import add_step, finish_step, update_progress, mark_started, append_log

    start_time = datetime.now()
    logger.info("椒图扫描开始 device_id=%s scan_log_id=%s", device_id, scan_log_id)

    if scan_log_id:
        mark_started(scan_log_id)
        append_log(scan_log_id, f"开始椒图扫描 device_id={device_id}")

    server_count = 0
    alert_count = 0
    detail_success = 0
    detail_failed = 0
    scan_success = False
    error_msg = None
    old_by_key = {}
    device_name = ""
    device = None

    try:
        # 阶段 0：验证设备 + 快照旧数据
        db = SessionLocal()
        try:
            device = db.query(QianXinDevice).get(device_id)
            if not device or not device.enabled:
                _update_scan_log_failed(scan_log_id, 0, "设备不存在或已禁用")
                logger.warning("椒图扫描跳过 device_id=%s 设备不存在或已禁用", device_id)
                return

            device_name = device.name
            # 在 commit 前提取连接参数（commit 会过期所有属性，close 后无法 refresh）
            device_host = device.host
            device_uuid = device.uuid
            device_secret = device.secret

            device.last_scan_status = "running"
            device.last_scan_error = None
            db.commit()

            old_rows = db.query(QianXinServer).filter(
                QianXinServer.device_id == device_id
            ).all()
            for r in old_rows:
                old_by_key[(r.machine_uuid, device_id)] = r
            logger.info("椒图扫描阶段0完成 device=%s 旧记录=%s", device_name, len(old_by_key))
        finally:
            db.close()

        # 阶段 1：通过 API 获取服务器列表（不持有 DB 会话）
        if scan_log_id:
            update_progress(scan_log_id, 10, "获取服务器列表")
            step1_id = add_step(scan_log_id, 1, "获取服务器列表")
        client = QianXinClient(device_host, device_uuid, device_secret)
        loop = asyncio.get_running_loop()
        logger.info("椒图扫描阶段1开始 device=%s 获取服务器列表...", device_name)
        servers = await loop.run_in_executor(None, client.get_all_servers)
        logger.info("椒图扫描阶段1完成 device=%s 服务器数量=%s", device_name, len(servers))
        if scan_log_id:
            # 服务器分布统计
            os_counts = {}
            online_count = 0
            offline_count = 0
            for s in servers:
                os_name = s.get("operationSystem", "") or "未知"
                os_counts[os_name] = os_counts.get(os_name, 0) + 1
                if s.get("onlineStatus") in (1, "1"):
                    online_count += 1
                else:
                    offline_count += 1
            os_parts = [f"{os}:{cnt}" for os, cnt in sorted(os_counts.items(), key=lambda x: -x[1])[:6]]
            append_log(scan_log_id, f"服务器列表: {len(servers)} 台 (在线 {online_count}/离线 {offline_count})")
            append_log(scan_log_id, f"操作系统分布: {', '.join(os_parts)}")
            finish_step(step1_id, "success", len(servers), len(servers))

        if not servers:
            _wipe_qax_data(device_id)
            server_count = 0
            scan_success = True
            _finalize_scan_success(device_id, start_time, server_count, 0, 0, _count_qax_alerts(device_id))
            _write_qax_history(device_id, device_name, old_by_key, {})
            if scan_log_id:
                update_progress(scan_log_id, 100)
                _update_scan_log(scan_log_id, True, 0, None)
            logger.info("椒图扫描完成 device=%s 无服务器返回", device_name)
            return

        # 阶段 2：写入服务器基本信息（短事务）
        logger.info("椒图扫描阶段2开始 device=%s 写入 %s 台服务器...", device_name, len(servers))
        if scan_log_id:
            update_progress(scan_log_id, 30, "写入服务器基本信息")
            step2_id = add_step(scan_log_id, 2, "写入服务器基本信息")
        server_map = _write_qax_servers(device_id, servers)
        server_count = len(servers)
        if scan_log_id:
            finish_step(step2_id, "success", server_count, server_count)
        logger.info("椒图扫描阶段2完成 device=%s 写入完成", device_name)

        # 阶段 3：逐台采集详情
        logger.info("椒图扫描阶段3开始 device=%s 逐台采集详情...", device_name)
        if scan_log_id:
            update_progress(scan_log_id, 40, "逐台采集端口/进程/软件详情")
            step3_id = add_step(scan_log_id, 3, "采集服务器详情")
            append_log(scan_log_id, f"开始采集 {server_count} 台服务器详情...")
            append_log(scan_log_id, "每台服务器采集: 端口列表 + 进程列表 + 已安装软件")
            append_log(scan_log_id, f"调用椒图 API: GET /api/v1/server/{len(servers)}台/detail")

        total_ports = 0
        total_procs = 0
        total_sw = 0
        last_progress_pct = 40
        for idx, s in enumerate(servers):
            machine_uuid = s.get("machineUuid", "")
            machine_name = s.get("machineName", "")
            if not machine_uuid:
                continue

            server_id = server_map.get(machine_uuid)
            if not server_id:
                continue

            try:
                if scan_log_id and (idx + 1) % 10 == 0:
                    append_log(scan_log_id, f"  详情采集进度: {idx + 1}/{server_count} (端口 {total_ports}/进程 {total_procs}/软件 {total_sw})")
                ports = await loop.run_in_executor(None, client.get_server_ports, machine_uuid)
                procs = await loop.run_in_executor(None, client.get_server_processes, machine_uuid)
                sw_list = await loop.run_in_executor(None, client.get_server_software, machine_uuid)
                hardware = {}
                try:
                    hardware = await loop.run_in_executor(None, client.get_server_hardware, machine_uuid) or {}
                except Exception as hw_err:
                    logger.warning("采集椒图硬件信息失败 server=%s: %s", machine_name, hw_err)
                _write_qax_server_details(device_id, server_id, ports, procs, sw_list, hardware)
                total_ports += len(ports)
                total_procs += len(procs)
                total_sw += len(sw_list)
                detail_success += 1
            except Exception as e:
                detail_failed += 1
                logger.warning("采集详情失败 server=%s: %s", machine_name, e)
                try:
                    _write_qax_server_details(device_id, server_id, [], [], [])
                except Exception:
                    pass

            # 每处理 5 台或进度变化超过 5% 时更新
            pct = 40 + int(40 * (idx + 1) / server_count)
            if (idx + 1) % 5 == 0 or pct - last_progress_pct >= 5:
                last_progress_pct = pct
                if scan_log_id:
                    update_progress(scan_log_id, pct, f"详情采集 {idx + 1}/{server_count}")
                logger.info("椒图扫描进度 device=%s %s/%s 详情成功=%s 失败=%s",
                            device_name, idx + 1, server_count, detail_success, detail_failed)

        if scan_log_id:
            finish_step(step3_id, "success", server_count, detail_success)
            append_log(scan_log_id, f"详情采集完成: 成功 {detail_success}/失败 {detail_failed}")
            append_log(scan_log_id, f"采集汇总: 端口 {total_ports} 个, 进程 {total_procs} 个, 软件 {total_sw} 个")
        logger.info("椒图扫描阶段3完成 device=%s 详情成功=%s 失败=%s 端口=%s 进程=%s 软件=%s",
                    device_name, detail_success, detail_failed, total_ports, total_procs, total_sw)

        # 阶段 3.5：采集告警信息（威胁总览-威胁列表）
        # 告警采集失败（如无接口权限/授权到期）不影响资产采集结果，仅记录失败步骤
        logger.info("椒图扫描告警采集开始 device=%s", device_name)
        if scan_log_id:
            update_progress(scan_log_id, 82, "采集告警信息")
            step_alert_id = add_step(scan_log_id, 4, "采集告警信息")
        else:
            step_alert_id = 0
        try:
            now_ms = int(time.time() * 1000)
            last_ts = _get_alert_cursor(device_id)
            if last_ts:
                alert_start = int(last_ts) - ALERT_OVERLAP_MS
                if scan_log_id:
                    append_log(scan_log_id, f"告警增量同步起点: {datetime.fromtimestamp(alert_start / 1000):%Y-%m-%d %H:%M:%S}")
            else:
                alert_start = now_ms - ALERT_INITIAL_DAYS * 86400 * 1000
                if scan_log_id:
                    append_log(scan_log_id, f"告警首次同步回溯 {ALERT_INITIAL_DAYS} 天")
            alerts = await loop.run_in_executor(None, client.get_all_alerts, alert_start, now_ms)
            synced = _write_qax_alerts(device_id, alerts)
            alert_count = _count_qax_alerts(device_id)
            if scan_log_id:
                finish_step(step_alert_id, "success", alert_count, synced)
                append_log(scan_log_id, f"告警信息采集完成: 本次同步 {synced} 条，当前共 {alert_count} 条")
            logger.info("椒图扫描告警采集完成 device=%s 本次同步=%s 总告警=%s",
                        device_name, synced, alert_count)
        except Exception as e:
            alert_error = str(e)
            if scan_log_id:
                finish_step(step_alert_id, "failed", 0, 0, alert_error)
                append_log(scan_log_id, f"告警信息采集失败: {alert_error}")
            logger.warning("椒图告警采集失败 device=%s: %s", device_name, alert_error)

        scan_success = True

    except Exception as e:
        error_msg = str(e)
        scan_success = False
        logger.exception("椒图扫描失败 device_id=%s: %s", device_id, error_msg)
        try:
            _finalize_scan_failed(device_id, start_time, error_msg)
        except Exception:
            logger.exception("更新椒图设备失败状态出错 device_id=%s", device_id)
    else:
        # 阶段 4：变更历史 + 最终状态
        logger.info("椒图扫描阶段4开始 device=%s 写入变更历史...", device_name)
        if scan_log_id:
            update_progress(scan_log_id, 92, "写入变更历史")
            step4_id = add_step(scan_log_id, 5, "变更检测")
        try:
            db = SessionLocal()
            try:
                new_rows = db.query(QianXinServer).filter(
                    QianXinServer.device_id == device_id
                ).all()
                new_by_key = {}
                for r in new_rows:
                    new_by_key[(r.machine_uuid, device_id)] = r
                history_count = detect_qax_changes(db, device_id, device_name, old_by_key, new_by_key)
                db.commit()
                if scan_log_id:
                    finish_step(step4_id, "success", history_count, history_count)
                logger.info("椒图变更历史写入完成 device=%s 变更记录=%s", device_name, history_count)
            finally:
                db.close()
        except Exception:
            if scan_log_id:
                finish_step(step4_id, "failed", 0, 0, "变更历史写入失败")
            logger.exception("写入椒图变更历史失败 device_id=%s", device_id)

        try:
            _finalize_scan_success(device_id, start_time, server_count, detail_success, detail_failed, alert_count)
        except Exception:
            logger.exception("更新椒图设备成功状态失败 device_id=%s", device_id)
            # 回退方案：直接用底层更新
            try:
                db = SessionLocal()
                try:
                    db.query(QianXinDevice).filter(
                        QianXinDevice.id == device_id
                    ).update({
                        "last_scan_status": "success",
                        "last_scan_time": datetime.now(),
                        "last_server_count": server_count,
                        "last_alert_count": alert_count,
                        "last_scan_error": None,
                    }, synchronize_session=False)
                    db.commit()
                finally:
                    db.close()
            except Exception:
                logger.exception("回退更新也失败 device_id=%s", device_id)

        duration = round((datetime.now() - start_time).total_seconds(), 1)
        logger.info("椒图扫描完成 device=%s 服务器=%s 告警=%s 详情成功=%s 失败=%s 耗时=%ss",
                    device_name, server_count, alert_count, detail_success, detail_failed, duration)

    # 更新扫描日志（无论成功或失败都执行）
    if scan_log_id:
        try:
            _update_scan_log(scan_log_id, scan_success, server_count, error_msg)
        except Exception:
            logger.exception("更新椒图扫描日志失败 scan_log_id=%s", scan_log_id)


def _wipe_qax_data(device_id: int):
    """清空指定椒图设备的所有采集数据。"""
    db = SessionLocal()
    try:
        old_ids = [r[0] for r in db.query(QianXinServer.id).filter(
            QianXinServer.device_id == device_id
        ).all()]
        if old_ids:
            db.query(QianXinPort).filter(QianXinPort.server_id.in_(old_ids)).delete(synchronize_session=False)
            db.query(QianXinProcess).filter(QianXinProcess.server_id.in_(old_ids)).delete(synchronize_session=False)
            db.query(QianXinSoftware).filter(QianXinSoftware.server_id.in_(old_ids)).delete(synchronize_session=False)
        db.query(QianXinServer).filter(QianXinServer.device_id == device_id).delete()
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _write_qax_servers(device_id: int, servers: list) -> dict:
    """写入服务器基本信息，返回 {machine_uuid: server_id} 映射。"""
    db = SessionLocal()
    server_map = {}
    try:
        _wipe_qax_data(device_id)

        for s in servers:
            server = QianXinServer(
                device_id=device_id,
                machine_uuid=s.get("machineUuid", ""),
                machine_name=s.get("machineName", ""),
                ipv4=s.get("ipv4") or s.get("intranetIp") or "",
                intranet_ip=s.get("intranetIp") or "",
                ipv6=s.get("ipv6") or "",
                operation_system=s.get("operatingSystem") or s.get("operationSystem") or "",
                kernel_version=s.get("kernelVersion", ""),
                cpu=s.get("cpu") or s.get("cpuInfo", ""),
                memory=s.get("memory") or s.get("memoryGb", ""),
                disk_size_str=s.get("diskSizeStr") or s.get("diskSize", ""),
                online_status=s.get("onlineStatus", 0),
                run_status=s.get("runStatus", 0),
                machine_group=s.get("machineGroup", ""),
                port_count=s.get("portCount", 0),
                process_count=s.get("processCount", 0),
                software_count=s.get("softwareAppCount", 0),
                web_count=s.get("webCount", 0),
                web_server_count=s.get("webServerCount", 0),
                database_count=s.get("databaseCount", 0),
            )
            db.add(server)
            db.flush()
            muuid = s.get("machineUuid", "")
            if muuid:
                server_map[muuid] = server.id

        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    return server_map


def _format_bytes(num) -> str:
    """字节数格式化为可读容量字符串。"""
    try:
        val = float(num)
    except (TypeError, ValueError):
        return ""
    if val <= 0:
        return ""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024 or unit == "TB":
            return f"{val:.2f}{unit}"
        val /= 1024
    return ""


def _write_qax_server_details(device_id: int, server_id: int,
                               ports: list, processes: list, software_list: list,
                               hardware: dict | None = None):
    """写入单台服务器的端口/进程/软件详情，并回写资产计数与硬件配置（独立短事务）。"""
    db = SessionLocal()
    try:
        db.query(QianXinPort).filter(QianXinPort.server_id == server_id).delete(synchronize_session=False)
        db.query(QianXinProcess).filter(QianXinProcess.server_id == server_id).delete(synchronize_session=False)
        db.query(QianXinSoftware).filter(QianXinSoftware.server_id == server_id).delete(synchronize_session=False)

        for p in ports:
            db.add(QianXinPort(
                device_id=device_id, server_id=server_id,
                port=str(p.get("port", "")),
                protocol=str(p.get("protocol", "")),
                process_name=str(p.get("processName", "")),
                start_user=str(p.get("startUser", "")),
                process_version=str(p.get("processVersion", "")),
            ))
        for p in processes:
            db.add(QianXinProcess(
                device_id=device_id, server_id=server_id,
                process_name=str(p.get("processName", "")),
                pid=str(p.get("pid", "")),
                start_user=str(p.get("startUser", "")),
                cpu_percent=str(p.get("cpuPercent", "")),
                mem_percent=str(p.get("memPercent", "")),
            ))
        for sw in software_list:
            db.add(QianXinSoftware(
                device_id=device_id, server_id=server_id,
                software_name=str(sw.get("softwareName", "")),
                version=str(sw.get("version", "")),
                install_path=str(sw.get("installPath", "")),
            ))
        # 列表接口不返回资产计数/CPU/内存/磁盘，这里按实际采集详情回写
        srv = db.query(QianXinServer).get(server_id)
        if srv:
            srv.port_count = len(ports)
            srv.process_count = len(processes)
            srv.software_count = len(software_list)
            if hardware:
                hw_os = hardware.get("operatingSystem") or hardware.get("operationSystem")
                if hw_os:
                    srv.operation_system = str(hw_os)[:255]
                hw_cpu = hardware.get("cpu")
                if hw_cpu:
                    srv.cpu = str(hw_cpu)[:128]
                hw_mem = hardware.get("memorySizeStr") or _format_bytes(hardware.get("memorySize"))
                if hw_mem:
                    srv.memory = str(hw_mem)[:32]
                hw_disk = hardware.get("diskSizeStr") or _format_bytes(hardware.get("diskSize"))
                if hw_disk:
                    srv.disk_size_str = str(hw_disk)[:64]
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _get_alert_cursor(device_id: int):
    """获取该设备已同步告警的最大 standard_timestamp（毫秒）。"""
    db = SessionLocal()
    try:
        row = db.query(QianXinAlert.standard_timestamp).filter(
            QianXinAlert.device_id == device_id,
            QianXinAlert.standard_timestamp.isnot(None),
        ).order_by(QianXinAlert.standard_timestamp.desc()).first()
        return row[0] if row else None
    finally:
        db.close()


def _count_qax_alerts(device_id: int) -> int:
    """统计该设备当前已存储的告警总数。"""
    db = SessionLocal()
    try:
        return db.query(QianXinAlert).filter(QianXinAlert.device_id == device_id).count()
    finally:
        db.close()


def _map_alert_row(device_id: int, a: dict) -> dict:
    """将威胁列表单条数据映射为 qax_alerts 表字段，并生成精简详情 JSON。"""
    machine = a.get("machine") if isinstance(a.get("machine"), dict) else {}
    src = a.get("sourceIpAddress") if isinstance(a.get("sourceIpAddress"), dict) else {}
    subject = a.get("subject") if isinstance(a.get("subject"), dict) else {}
    obj = a.get("object") if isinstance(a.get("object"), dict) else {}
    rule = a.get("ruleInfo") if isinstance(a.get("ruleInfo"), dict) else {}

    attack_ip = str(src.get("attackIp") or src.get("ipAddress") or src.get("ip") or "")
    if not attack_ip:
        attack_ip = str(a.get("ip") or "")

    groups = a.get("groups")
    if isinstance(groups, list):
        groups_str = ",".join(str(g) for g in groups if g is not None)
    else:
        groups_str = str(groups or "")

    # 精简详情：去掉 fullTree/html/userAndSettings 等大字段，保留研判关键信息
    compact = {
        "uuid": a.get("uuid"),
        "eventId": a.get("eventId"),
        "eventUuid": a.get("eventUuid"),
        "typeName": a.get("typeName"),
        "groupName": a.get("groupName"),
        "text": a.get("text"),
        "description": a.get("description"),
        "threatSource": a.get("threatSource"),
        "threatType": a.get("threatType"),
        "primarySource": a.get("primarySource"),
        "secondarySource": a.get("secondarySource"),
        "levelDesc": a.get("levelDesc"),
        "score": a.get("score"),
        "result": a.get("result"),
        "accuracy": a.get("accuracy"),
        "dealStatus": a.get("dealStatus"),
        "dealUser": a.get("dealUser"),
        "dealSuggestion": a.get("dealSuggestion"),
        "processingMethod": a.get("processingMethod"),
        "standardTimestamp": a.get("standardTimestamp"),
        "localTimestamp": a.get("localTimestamp"),
        "firstHappenTime": a.get("firstHappenTime"),
        "lastHappenTime": a.get("lastHappenTime"),
        "dealTime": a.get("dealTime"),
        "machine": {k: machine.get(k) for k in (
            "uuid", "machineName", "innerIp", "intranetIp", "extranetIp", "ipv4",
            "ipv6", "operatingSystem", "osType", "onlineStatus", "machineGroup",
        ) if k in machine},
        "sourceIpAddress": src,
        "subject": {k: subject.get(k) for k in (
            "user", "process", "path", "pid", "ppid", "pcmd", "ppcmd", "fileHash",
            "fileMd5", "serviceId",
        ) if subject.get(k) is not None},
        "object": {k: obj.get(k) for k in (
            "process", "path", "cmdline", "command", "ip", "port", "userName",
            "domain", "url", "file", "regkey", "regvalue", "dir", "pid",
        ) if obj.get(k) is not None},
        "ruleInfo": rule,
    }

    return {
        "device_id": device_id,
        "alert_uuid": str(a.get("uuid") or ""),
        "event_uuid": str(a.get("eventUuid") or ""),
        "machine_uuid": str(a.get("machineUuid") or machine.get("uuid") or ""),
        "machine_name": str(machine.get("machineName") or a.get("machineName") or ""),
        "inner_ip": str(machine.get("innerIp") or machine.get("intranetIp") or a.get("innerIp") or ""),
        "attack_ip": attack_ip,
        "type_name": str(a.get("typeName") or ""),
        "threat_type": str(a.get("threatType") or ""),
        "threat_source": str(a.get("threatSource") or ""),
        "groups": groups_str[:255],
        "level_desc": str(a.get("levelDesc") or ""),
        "status": _to_int(a.get("status")),
        "result": _to_int(a.get("result")),
        "accuracy": _to_int(a.get("accuracy")),
        "score": _to_int(a.get("score")),
        "group_name": str(a.get("groupName") or ""),
        "text": str(a.get("text") or ""),
        "description": str(a.get("description") or ""),
        "rule_name": str(rule.get("ruleName") or ""),
        "deal_status": _to_int(a.get("dealStatus")),
        "deal_time": _to_int(a.get("dealTime")),
        "standard_timestamp": _to_int(a.get("standardTimestamp")),
        "first_happen_time": _to_int(a.get("firstHappenTime")),
        "last_happen_time": _to_int(a.get("lastHappenTime")),
        "director": str(a.get("director") or ""),
        "raw_json": json.dumps(compact, ensure_ascii=False),
    }


def _write_qax_alerts(device_id: int, alerts: list) -> int:
    """按 alert_uuid 增量 upsert 告警信息，返回本次写入条数。"""
    db = SessionLocal()
    try:
        existing = {}
        for row in db.query(QianXinAlert.id, QianXinAlert.alert_uuid).filter(
            QianXinAlert.device_id == device_id
        ).all():
            existing[row[1]] = row[0]

        inserts, updates = [], []
        for a in alerts:
            data = _map_alert_row(device_id, a)
            uid = data["alert_uuid"]
            if not uid:
                continue
            if uid in existing:
                if existing[uid] is None:
                    continue  # 本批次已新增
                data["id"] = existing[uid]
                updates.append(data)
            else:
                existing[uid] = None
                inserts.append(data)

        if inserts:
            db.bulk_insert_mappings(QianXinAlert, inserts)
        if updates:
            db.bulk_update_mappings(QianXinAlert, updates)
        db.commit()
        return len(inserts) + len(updates)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _finalize_scan_success(device_id: int, start_time, server_count: int,
                           detail_success: int, detail_failed: int, alert_count: int = 0):
    """更新设备扫描状态为成功。"""
    duration = round((datetime.now() - start_time).total_seconds(), 1)
    db = SessionLocal()
    try:
        dev = db.query(QianXinDevice).get(device_id)
        if dev:
            dev.last_scan_status = "success"
            dev.last_scan_time = datetime.now()
            dev.last_scan_duration = duration
            dev.last_server_count = server_count
            dev.last_alert_count = alert_count
            dev.last_scan_error = None
            db.commit()
    finally:
        db.close()


def _finalize_scan_failed(device_id: int, start_time, error_msg: str):
    """更新设备扫描状态为失败。"""
    duration = round((datetime.now() - start_time).total_seconds(), 1)
    db = SessionLocal()
    try:
        dev = db.query(QianXinDevice).get(device_id)
        if dev:
            dev.last_scan_status = "failed"
            dev.last_scan_error = error_msg
            dev.last_scan_duration = duration
            db.commit()
    finally:
        db.close()


def _write_qax_history(device_id: int, device_name: str,
                        old_by_key: dict, new_by_key: dict):
    """写入椒图变更历史。"""
    from app.services.history_service import detect_qax_changes
    db = SessionLocal()
    try:
        detect_qax_changes(db, device_id, device_name, old_by_key, new_by_key)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("写入椒图变更历史失败 device_id=%s", device_id)
    finally:
        db.close()


async def trigger_qax_scan(device: QianXinDevice, triggered_by: str = "manual") -> int:
    """触发异步扫描，立即返回。返回 scan_log_id。"""
    from app.models.scan_log import ScanLog, ScanStatus, TriggerType

    db = SessionLocal()
    try:
        db_device = db.query(QianXinDevice).get(device.id)
        if db_device:
            db_device.last_scan_status = "running"
            db_device.last_scan_error = None

        trigger = TriggerType.manual if triggered_by == "manual" else TriggerType.scheduled
        scan_log = ScanLog(
            source_type="qax",
            source_id=device.id,
            source_name=device.name,
            status=ScanStatus.running,
            triggered_by=trigger,
            started_at=datetime.now(),
        )
        db.add(scan_log)
        db.commit()
        db.refresh(scan_log)
        scan_log_id = scan_log.id
    finally:
        db.close()
    from app.services.scan_step_service import mark_queued
    mark_queued(scan_log_id)
    from app.tasks.scan_tasks import scan_qax_task
    scan_qax_task.delay(device.id, scan_log_id)
    return scan_log_id


async def test_qax_connection(host: str, uuid: str, secret: str) -> dict:
    """测试椒图连接。"""
    loop = asyncio.get_running_loop()
    try:
        client = QianXinClient(host, uuid, secret)
        result = await loop.run_in_executor(None, client.get_server_list, 1, 10)
        servers = _safe_list(result)
        # 优先从 data.total 读取真实总数
        total = result.get("total") or result.get("totalCount")
        inner = result.get("data")
        if isinstance(inner, dict):
            total = inner.get("total") or inner.get("totalCount") or total
        if not total:
            total = len(servers)
        return {"ok": True, "message": f"连接成功，共 {total} 台服务器"}
    except Exception as e:
        return {"ok": False, "message": str(e)}
