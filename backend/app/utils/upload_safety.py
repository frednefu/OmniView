"""上传文件安全校验：大小限制、扩展名白名单与文件头识别。"""
from fastapi import HTTPException, UploadFile

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMPORT_BYTES = 10 * 1024 * 1024

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}

_IMAGE_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"GIF87a", ".gif"),
    (b"GIF89a", ".gif"),
)


def sniff_image_ext(data: bytes) -> str:
    """根据文件头识别常见图片格式，不信任客户端提供的扩展名。"""
    for sig, ext in _IMAGE_SIGNATURES:
        if data.startswith(sig):
            return ext
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ""


def read_upload_limited(file: UploadFile, max_bytes: int, too_large_detail: str) -> bytes:
    """分块读取上传文件，超过限制立即拒绝，避免大文件占满内存。"""
    chunks = []
    total = 0
    while True:
        chunk = file.file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail=too_large_detail)
        chunks.append(chunk)
    return b"".join(chunks)


def validate_image_upload(file: UploadFile, data: bytes) -> str:
    """校验图片扩展名与文件头，返回标准化后的扩展名。"""
    import os
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="仅支持 png/jpg/jpeg/gif/webp 格式的图片")
    detected = sniff_image_ext(data)
    if not detected:
        raise HTTPException(status_code=400, detail="文件内容不是有效的图片格式")
    return ".jpg" if detected == ".jpeg" else detected
