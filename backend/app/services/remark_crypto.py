"""虚拟机本地备注加密服务。

使用 Fernet（AES-128-CBC + HMAC-SHA256）对称加密，密钥保存在服务器本地配置文件中：
  生产环境：宿主机 /u01/omniview/secrets/local_remark.key
           容器内   /data/secrets/local_remark.key（只读挂载）
  路径由环境变量 LOCAL_REMARK_KEY_FILE 或 settings.local_remark_key_file 指定。

数据库 asset_inventory.local_remark 仅保存密文（Fernet token），读取时解密。
"""
import logging
import os
import threading
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_cached_fernet: Fernet | None = None
_cached_path: str | None = None


def key_file_path() -> Path:
    """返回当前生效的密钥文件路径（环境变量优先）。"""
    p = os.environ.get("LOCAL_REMARK_KEY_FILE") or settings.local_remark_key_file
    return Path(p)


def _load_fernet() -> Fernet:
    global _cached_fernet, _cached_path
    path = key_file_path()
    path_str = str(path)
    if _cached_fernet is not None and _cached_path == path_str:
        return _cached_fernet
    with _lock:
        if _cached_fernet is not None and _cached_path == path_str:
            return _cached_fernet
        if not path.is_file():
            raise RuntimeError(f"本地备注加密密钥文件不存在: {path}")
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            raise RuntimeError(f"本地备注加密密钥文件为空: {path}")
        try:
            fernet = Fernet(raw.encode("ascii"))
        except Exception as e:
            raise RuntimeError(f"本地备注加密密钥格式无效（需为 Fernet 密钥）: {path}: {e}") from e
        _cached_fernet = fernet
        _cached_path = path_str
        return fernet


def encrypt_secret(plain: str | None) -> str | None:
    """使用同一本地密钥加密通用敏感配置（如短信 AccessKey），空内容返回 None。"""
    if plain is None or plain == "":
        return None
    fernet = _load_fernet()
    return fernet.encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str | None) -> str:
    """解密通用敏感配置；空内容返回空字符串，密文/密钥异常时抛出异常由调用方处理。"""
    if not token:
        return ""
    fernet = _load_fernet()
    return fernet.decrypt(token.encode("ascii")).decode("utf-8")


def encrypt_remark(plain: str | None) -> str | None:
    """加密备注明文，空内容返回 None（不保存密文）。"""
    return encrypt_secret(plain)


def decrypt_remark(token: str | None) -> str:
    """解密数据库中的密文；无内容返回空字符串，解密失败记录日志并返回占位提示。"""
    if not token:
        return ""
    try:
        fernet = _load_fernet()
        return fernet.decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        logger.warning("本地备注解密失败：密钥不匹配或密文损坏")
        return "[无法解密]"
    except Exception as e:
        logger.error("本地备注解密失败: %s", e)
        return "[无法解密]"
