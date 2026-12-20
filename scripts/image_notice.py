"""Validate and display original KISA images. Never transcribe their contents."""
from __future__ import annotations

import urllib.parse
import base64
import binascii
from hashlib import sha256
from pathlib import Path
import re

LOCAL_IMAGE = re.compile(r"\.\./images/([0-9a-f]{64})\.(png|jpg|gif|webp)")
MAX_INLINE_BYTES = 1_200_000


def local_image_paths(directory: Path, sources: list[str]) -> list[Path]:
    return [
        directory / "images" / source.removeprefix("../images/")
        for source in sources
        if LOCAL_IMAGE.fullmatch(source)
    ]


def read_original_image(path: Path) -> bytes:
    raw = path.read_bytes()
    if not 0 < len(raw) <= MAX_INLINE_BYTES or sha256(raw).hexdigest() != path.stem:
        raise ValueError(f"Original image does not match its filename: {path.name}")
    return raw


def has_missing_images(directory: Path, sources: list[str]) -> bool:
    try:
        for path in local_image_paths(directory, sources):
            read_original_image(path)
    except (OSError, ValueError):
        return True
    return False


def save_original_images(directory: Path, images: dict[str, bytes]) -> None:
    for name, raw in images.items():
        if not LOCAL_IMAGE.fullmatch("../images/" + name) or sha256(raw).hexdigest() != Path(name).stem:
            raise ValueError("Original image filename does not match its content.")
        path = directory / "images" / name
        if path.is_file() and path.read_bytes() == raw:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)


def embedded_image(value: str) -> tuple[str, bytes] | None:
    """Decode an original raster attachment without interpreting or changing pixels."""
    match = re.fullmatch(r"data:image/(png|jpeg|gif|webp);base64,([A-Za-z0-9+/=\s]+)", value)
    if not match or len(match[2]) > MAX_INLINE_BYTES * 4 // 3 + 4096:
        return None
    try:
        raw = base64.b64decode(re.sub(r"\s+", "", match[2]), validate=True)
    except (ValueError, binascii.Error):
        return None
    kind = match[1]
    valid = {"png": raw.startswith(b"\x89PNG\r\n\x1a\n"), "jpeg": raw.startswith(b"\xff\xd8\xff"),
             "gif": raw.startswith((b"GIF87a", b"GIF89a")),
             "webp": raw.startswith(b"RIFF") and raw[8:12] == b"WEBP"}
    if not valid[kind] or not 0 < len(raw) <= MAX_INLINE_BYTES:
        return None
    return sha256(raw).hexdigest() + "." + ("jpg" if kind == "jpeg" else kind), raw


def image_url(value: str) -> str | None:
    if LOCAL_IMAGE.fullmatch(value):
        return value
    try:
        url = urllib.parse.urlsplit(urllib.parse.urljoin("https://www.boho.or.kr/", value))
        query = urllib.parse.parse_qs(url.query, keep_blank_values=True)
        if (url.scheme != "https" or url.netloc not in {"www.boho.or.kr", "boho.or.kr"} or url.fragment or
                url.path != "/utl/web/imageSrc.do" or set(query) != {"urlEncrypt"} or
                len(query["urlEncrypt"]) != 1 or not 1 <= len(query["urlEncrypt"][0]) <= 1600):
            return None
        return urllib.parse.urlunsplit(url)
    except ValueError:
        return None
