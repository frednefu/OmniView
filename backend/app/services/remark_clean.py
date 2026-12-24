"""本地备注文本清洗与去重工具。

规则：
1. 清理不必要空格与换行：统一全角空格/制表符为半角、合并连续空格、去除每行首尾空白、删除空行；
2. 本地备注内重复行去重（保序）；
3. 剔除与虚拟机「备注」（vm_inventory.remark）字段重复的内容：
   - 整行与备注中某行一致 → 删除；
   - 本地备注中较长的行（长度>=4）作为独立内容出现在备注文本中 → 删除；
   - 剔除后若本地备注为空，则视为无本地备注（不保存密文）。
"""
import re

_SPACES = re.compile(r"[ \t\u3000]+")
_BOUNDARY_CHARS = r"A-Za-z0-9_.\-"


def clean_multiline(text: str | None) -> str:
    """清理多余空格与换行，并对重复行去重（保序）。"""
    if not text:
        return ""
    s = str(text).replace("\r\n", "\n").replace("\r", "\n").replace("\u3000", " ")
    lines = []
    seen = set()
    for raw in s.split("\n"):
        line = _SPACES.sub(" ", raw).strip()
        if not line:
            continue
        if line in seen:
            continue
        seen.add(line)
        lines.append(line)
    return "\n".join(lines)


def _line_appears_in_text(line: str, text: str) -> bool:
    """判断一行内容是否作为独立片段出现在备注文本中（避免 IP/数字前缀误匹配）。"""
    if not line or not text or len(line) < 4:
        return False
    pattern = rf"(?<![{_BOUNDARY_CHARS}]){re.escape(line)}(?![{_BOUNDARY_CHARS}])"
    return re.search(pattern, text) is not None


def dedup_local_remark(local_text: str | None, remark_text: str | None) -> str:
    """清洗本地备注，并删除已在「备注」字段中出现的内容。"""
    local_clean = clean_multiline(local_text)
    if not local_clean:
        return ""
    remark_clean = clean_multiline(remark_text)
    if not remark_clean:
        return local_clean
    remark_lines = set(remark_clean.split("\n"))
    remark_flat = re.sub(r"\s+", " ", remark_clean)
    kept = []
    for line in local_clean.split("\n"):
        if line in remark_lines:
            continue
        if _line_appears_in_text(line, remark_flat):
            continue
        kept.append(line)
    return "\n".join(kept)
