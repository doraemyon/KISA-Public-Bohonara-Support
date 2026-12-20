#!/usr/bin/env python3
"""Retire public notice files after twelve calendar months; keep their metadata."""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re

KOREA = timezone(timedelta(hours=9))
RECENT_NOTICE_DAYS = 14
FILES = ("ko/index.html", "ko/notice.txt", "en/index.html", "en/notice.txt")

def today() -> date:
    return datetime.now(KOREA).date()

def cutoff(day: date | None = None) -> date:
    day = day or today()
    return date(day.year - 1, day.month, min(day.day, calendar.monthrange(day.year - 1, day.month)[1]))

def is_archived(metadata: dict, day: date | None = None) -> bool:
    if metadata.get("source_archive_only") is True:
        return True
    try:
        published = date.fromisoformat(metadata.get("published_date", ""))
    except (TypeError, ValueError):
        return False
    return published < (day or today()) - timedelta(days=RECENT_NOTICE_DAYS)

def is_expired(metadata: dict, day: date | None = None) -> bool:
    value = metadata.get("published_date")
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False  # Unknown dates must be corrected, never guessed.
    try:
        return date.fromisoformat(value) < cutoff(day)
    except ValueError:
        return False

def metadata_for(site: Path, notice_id: str) -> dict:
    try:
        return json.loads((site / "notices" / notice_id / "metadata.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}

def retire(site: Path, notice_id: str, metadata: dict) -> None:
    if not re.fullmatch(r"[0-9]{1,20}", notice_id):
        raise ValueError("A numeric notice ID is required.")
    base = (site / "notices").resolve()
    directory = base / notice_id
    if directory.is_symlink() or not directory.resolve().is_relative_to(base):
        raise ValueError("Notice directory is outside the archive.")
    directory.mkdir(parents=True, exist_ok=True)
    for relative in FILES:
        path = directory / relative
        if not path.resolve().is_relative_to(directory.resolve()):
            raise ValueError("Notice file is outside its directory.")
        path.unlink(missing_ok=True)
    # Titles, dates and IDs stay available for deduplication and expiry responses.
    images = directory / "images"
    if images.is_dir() and not images.is_symlink():
        for image in images.iterdir():
            if re.fullmatch(r"[0-9a-f]{64}\.(png|jpg|gif|webp)",image.name) and image.resolve().is_relative_to(directory.resolve()):
                image.unlink()
    metadata.pop("export_tables", None)
    metadata["retention_expired"] = True
    (directory / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def prune(site: Path, day: date | None = None) -> list[str]:
    retired = []
    for path in sorted((site / "notices").glob("*/metadata.json")):
        if not re.fullmatch(r"[0-9]{1,20}", path.parent.name):
            continue
        metadata = metadata_for(site, path.parent.name)
        if is_expired(metadata, day):
            retired.append(path.parent.name)
            if not metadata.get("retention_expired") or any((path.parent / name).exists() for name in FILES):
                retire(site, path.parent.name, metadata)
    return retired

if __name__ == "__main__":
    import process_notice
    retired = prune(process_notice.SITE_ROOT)
    process_notice.write_notice_index()
    print(f"Retention: {len(retired)} expired notice(s); metadata kept, public files excluded.")
