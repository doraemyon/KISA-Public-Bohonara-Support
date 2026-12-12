"""Record observed source changes without claiming KISA's actual edit time."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import html
import json
import re


def timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else None
    except (ValueError, OverflowError):
        return None


def content_fingerprint(body_digest: str, attachments: list[str]) -> str:
    names = [re.sub(r"\s+", " ", name).strip() for name in attachments]
    return sha256(json.dumps([body_digest, names], ensure_ascii=False).encode("utf-8")).hexdigest()


def record_change(metadata: dict, previous_digest: str, current_digest: str, observed_at: str) -> None:
    previous = metadata.get("source_observed_content_sha256") or previous_digest
    metadata["source_observed_content_sha256"] = current_digest
    if not previous or previous == current_digest:
        return
    if not isinstance(metadata.get("revision_history"), list):
        metadata["revision_history"] = []
    metadata["revision_history"].append({
        "observed_at": observed_at,
        "before_sha256": previous,
        "after_sha256": current_digest,
    })


def mark_published(metadata: dict, digest: str, published_at: str) -> None:
    for event in reversed(metadata.get("revision_history", [])):
        if isinstance(event, dict) and event.get("after_sha256") == digest:
            event.setdefault("published_at", published_at)
            break


def render_history(language: str, events: object) -> str:
    if not isinstance(events, list):
        return ""
    rows = []
    english = language == "en"
    for event in reversed(events):
        if not isinstance(event, dict):
            continue
        observed = timestamp(event.get("observed_at"))
        if observed is None:
            continue
        value = observed.isoformat().replace("+00:00", "Z")
        try:
            local = observed.astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S KST")
        except OverflowError:
            continue
        label = "Source content change detected" if english else "원문 내용 변경 확인"
        rows.append(f'          <li><time datetime="{html.escape(value, quote=True)}">{local}</time> · {label}</li>')
    if not rows:
        return ""
    heading = "Change detection history" if english else "변경 확인 이력"
    note = (
        "These are the times this service detected source changes, not KISA's actual edit times. "
        "Only changes observed after monitoring began are recorded."
        if english else
        "이 서비스가 원문 변경을 확인한 시각이며, KISA의 실제 수정 시각과 다를 수 있습니다. "
        "변경 감지 기능 적용 이후 확인한 내역만 기록합니다."
    )
    return f"""
      <section class="notice-attachments notice-history" aria-labelledby="notice-history-title">
        <h2 id="notice-history-title">{heading}</h2>
        <p>{html.escape(note)}</p>
        <ul>
{chr(10).join(rows)}
        </ul>
      </section>"""
