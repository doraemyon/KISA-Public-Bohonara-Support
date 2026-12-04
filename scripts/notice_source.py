"""Verify withdrawals and reused board numbers during each periodic check."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import urllib.error
import urllib.request
import notice_retention
import process_notice

MAX_SOURCE_PROBES = 20

@dataclass(frozen=True)
class SourceProbe:
    state: str  # present, removed, unknown
    document: process_notice.NoticeDocument | None = None
    evidence: str = ""

def identity_key(entry) -> str:
    value = [entry.notice_id, entry.ordinal, entry.title, entry.published.isoformat()]
    return sha256(json.dumps(value, ensure_ascii=False).encode("utf-8")).hexdigest()

def fingerprint(title: str, body: str) -> str:
    return process_notice.notice_fingerprint(title, body)

def stored_fingerprint(path: Path) -> str:
    try:
        title, body = process_notice.korean_document_parts((path / "ko/notice.txt").read_text(encoding="utf-8"))
    except OSError:
        return ""
    return fingerprint(title, body) if title and body else ""

def probe_source(url: str) -> SourceProbe:
    """A timeout, challenge or unfamiliar HTML never establishes a withdrawal."""
    try:
        url, expected_id = process_notice.validate_notice_url(url)
        request = urllib.request.Request(url, headers={
            "User-Agent": "kisa-notice-source-check/1.0 (+GitHub Actions)", "Cache-Control": "no-cache",
        })
        with urllib.request.urlopen(request, timeout=12) as response:
            _, final_id = process_notice.validate_notice_url(response.geturl())
            if final_id != expected_id:
                return SourceProbe("unknown", evidence="unexpected redirect")
            raw = response.read(process_notice.MAX_PAGE_BYTES + 1)
        if len(raw) > process_notice.MAX_PAGE_BYTES:
            return SourceProbe("unknown", evidence="oversized response")
        html = raw.decode("utf-8-sig")
        parser = process_notice.DocumentParser(); parser.feed(html)
        ids = process_notice.document_source_ids(parser.root)
        view = any(node.tag == "section" and node.attrs.get("id") == "View" for node in process_notice.walk(parser.root))
        if ids == {"0"} and view:
            return SourceProbe("removed", evidence="KISA empty notice template")
        if not ids:
            return SourceProbe("unknown", evidence="source identity unavailable")
        if ids != {expected_id}:
            if view:
                process_notice.parse_notice_document(html)
                return SourceProbe("removed", evidence="source identity replaced")
            return SourceProbe("unknown", evidence="unrecognized response")
        return SourceProbe("present", process_notice.parse_notice_document(html), "valid source document")
    except urllib.error.HTTPError as error:
        return SourceProbe("removed" if error.code in (404, 410) else "unknown", evidence=f"HTTP {error.code}")
    except (OSError, RuntimeError, ValueError):
        return SourceProbe("unknown", evidence="source verification unavailable")

def write(path: Path, metadata: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

def remove_public_files(path: Path) -> None:
    base = (process_notice.SITE_ROOT / "notices").resolve()
    if not re.fullmatch(r"[0-9]{1,20}", path.name) or path.is_symlink() or not path.resolve().is_relative_to(base):
        raise RuntimeError("Invalid archive directory.")
    for relative in notice_retention.FILES:
        target = path / relative
        if not target.resolve().is_relative_to(path.resolve()): raise RuntimeError("Invalid notice file path.")
        target.unlink(missing_ok=True)

def reconcile(entries, since: date, until: date, *, now: datetime | None = None) -> list[str]:
    if not entries: raise RuntimeError("An empty source snapshot cannot remove notices.")
    identities = [entry.notice_id for entry in entries]
    ordinals = [entry.ordinal for entry in entries if entry.ordinal is not None]
    if len(identities) != len(set(identities)) or len(ordinals) != len(set(ordinals)):
        raise RuntimeError("The source snapshot contains duplicate identities or numbers.")
    if not ordinals: raise RuntimeError("The source snapshot has no numbered notices.")
    now = now or datetime.now(timezone.utc)
    stamp = now.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    root = process_notice.SITE_ROOT / "notices"
    saved = {path.parent.name: notice_retention.metadata_for(process_notice.SITE_ROOT, path.parent.name)
             for path in root.glob("*/metadata.json")}
    owners: dict[int, set[str]] = {}
    for notice_id, metadata in saved.items():
        number = metadata.get("board_number")
        if type(number) is int:
            owners.setdefault(number, set()).add(notice_id)
    active = {entry.notice_id: entry for entry in entries}
    probes: dict[str, SourceProbe] = {}
    def probe(notice_id: str, url: str) -> SourceProbe:
        if notice_id not in probes:
            if len(probes) >= MAX_SOURCE_PROBES: return SourceProbe("unknown", evidence="verification budget")
            probes[notice_id] = probe_source(url)
        return probes[notice_id]
    fingerprints = {}
    for entry in entries:
        path = root / entry.notice_id
        metadata = dict(saved.get(entry.notice_id, {}))
        before = dict(metadata)
        reused = bool(owners.get(entry.ordinal, set()) - {entry.notice_id})
        restored = metadata.get("source_status") == "withdrawn"
        changed = bool(metadata) and any(metadata.get(key) != value for key, value in (
            ("title", entry.title), ("board_number", entry.ordinal), ("published_date", entry.published.isoformat())))
        verification_key = identity_key(entry)
        verify = restored or bool(metadata.get("source_verification_pending")) or ((reused or changed) and metadata.get("source_identity_verified_for") != verification_key)
        if not metadata and not verify: continue  # The normal generator validates a new ID before publication.
        facts = dict(source_status="active", source_expected_title=entry.title,
                     source_published_date=entry.published.isoformat(), board_number=entry.ordinal)
        if any(metadata.get(key) != value for key, value in facts.items()): metadata["source_verified_at"] = stamp
        metadata.update(facts)
        metadata.setdefault("notice_id", entry.notice_id); metadata.setdefault("source_url", entry.url)
        for key in ("source_missing_since", "source_missing_checks", "source_missing_evidence"):
            metadata.pop(key, None)
        date_changed = metadata.get("published_date") != entry.published.isoformat()
        metadata["published_date"] = entry.published.isoformat()
        cached = stored_fingerprint(path)
        if verify:
            result = probe(entry.notice_id, entry.url)
            document = result.document
            valid = (result.state == "present" and document is not None and
                     document.title == entry.title and document.published_date == entry.published.isoformat())
            if valid:
                current = fingerprint(document.title, document.body)
                metadata.update(source_identity_verified_for=verification_key, source_body_verified_at=stamp,
                                source_current_body_sha256=current, source_verification_pending=False)
                fingerprints[current] = entry.notice_id
                if restored or current != cached or metadata.get("title") != entry.title:
                    metadata["source_refresh_required"] = True
            else:
                metadata.update(source_verification_pending=True, source_refresh_required=True)
        if metadata.get("source_refresh_required"):
            metadata.setdefault("source_hold_at", stamp)
        if restored: metadata["source_refresh_required"] = True
        if cached: metadata["source_body_sha256"] = cached
        if metadata != before: write(path / "metadata.json", metadata)
        if date_changed and not metadata.get("source_refresh_required"):
            process_notice.render_stored_notice_pages(path, metadata)
    removed = []
    for notice_id, original in sorted(saved.items()):
        if notice_id in active: continue
        metadata = dict(original)
        try: published = date.fromisoformat(metadata.get("published_date", ""))
        except (TypeError, ValueError): continue
        if not since <= published <= until or notice_retention.is_expired(metadata) or withdrawn(metadata): continue
        path = root / notice_id
        result = probe(notice_id, metadata.get("source_url", ""))
        if result.state == "unknown":
            metadata.update(source_status="missing", source_missing_evidence=result.evidence)
            metadata.setdefault("source_missing_since", stamp)
            metadata.pop("source_missing_checks", None)
        else:
            # A validated complete board range plus a fresh source response is enough
            # in this execution; no second scheduled run or arbitrary waiting period.
            cached = stored_fingerprint(path)
            if cached: metadata["source_body_sha256"] = cached
            metadata.update(source_status="withdrawn", source_withdrawn_at=stamp,
                            source_removal_evidence=result.evidence,
                            replacement_notice_id=fingerprints.get(cached) if cached else None)
            metadata.pop("source_missing_checks", None)
            remove_public_files(path)
            removed.append(notice_id)
        if metadata != original: write(path / "metadata.json", metadata)
    return removed

def withdrawn(metadata: dict) -> bool:
    return metadata.get("source_status") == "withdrawn"


def publication_state() -> dict:
    result = {}
    for path in (process_notice.SITE_ROOT / "notices").glob("*/metadata.json"):
        metadata = notice_retention.metadata_for(process_notice.SITE_ROOT, path.parent.name)
        result[path.parent.name] = (metadata.get("source_status"), bool(metadata.get("source_refresh_required")),
                                   metadata.get("source_hold_at"), metadata.get("source_withdrawn_at"))
    return result

def full_scan_since(day: date, fallback: date) -> date:
    dates = [fallback]
    for path in (process_notice.SITE_ROOT / "notices").glob("*/metadata.json"):
        metadata = notice_retention.metadata_for(process_notice.SITE_ROOT, path.parent.name)
        if withdrawn(metadata) or notice_retention.is_expired(metadata): continue
        try: dates.append(date.fromisoformat(metadata.get("published_date", "")))
        except (ValueError, TypeError): pass
    return max(notice_retention.cutoff(day), min(dates))
