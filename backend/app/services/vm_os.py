"""虚拟机操作系统统一取值规则。

全局规则：虚拟机操作系统优先使用椒图（qax_servers.operation_system），
无椒图数据时回退到虚拟化采集数据（vm_inventory.os_name）。
"""
from sqlalchemy import text


def split_ips(value) -> list[str]:
    if not value:
        return []
    return [x.strip() for x in str(value).split(",") if x.strip()]


def load_qax_os_map(db) -> dict[str, str]:
    """加载 椒图 IP → 操作系统 映射（同时索引 ipv4 与 intranet_ip）。"""
    result: dict[str, str] = {}
    try:
        rows = db.execute(text(
            "SELECT ipv4, intranet_ip, operation_system FROM qax_servers "
            "WHERE operation_system IS NOT NULL AND operation_system != ''"
        )).fetchall()
    except Exception:
        return result
    for row in rows:
        ipv4, intranet, os_name = row[0], row[1], (row[2] or "").strip()
        if not os_name:
            continue
        for field in (ipv4, intranet):
            for ip in split_ips(field):
                if ip and ip not in result:
                    result[ip] = os_name
    return result


def resolve_vm_os(ip_address, vc_os_name, qax_os_map: dict[str, str] | None) -> str:
    """按统一规则解析虚拟机操作系统：椒图优先，否则虚拟化采集值。"""
    if qax_os_map:
        for ip in split_ips(ip_address):
            hit = qax_os_map.get(ip)
            if hit:
                return hit
    return (vc_os_name or "").strip()


def qax_ips_matching_os(qax_os_map: dict[str, str], keyword: str) -> list[str]:
    """返回椒图操作系统包含关键字的 IP 列表（用于按操作系统检索/筛选）。"""
    kw = (keyword or "").strip().lower()
    if not kw or not qax_os_map:
        return []
    return list({ip for ip, os_name in qax_os_map.items() if kw in (os_name or "").lower()})
