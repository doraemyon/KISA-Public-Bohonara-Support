"""Verify withdrawals and reused board numbers during each periodic check."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace
import urllib.error
import urllib.request
import notice_retention
import notice_revisions
import process_notice

MAX_SOURCE_PROBES = 20
BODY_RECHECK_INTERVAL = timedelta(minutes=30)
OLDER_BODY_RECHECK_INTERVAL = timedelta(days=1)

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
        document = process_notice.parse_notice_document(html)
        try:
            document = process_notice.resolve_image_document(document,expected_id,allow_ocr=False)
        except process_notice.image_notice.ImageTextPending:
            return SourceProbe("needs-ocr",document,"source image text extraction pending")
        return SourceProbe("present", document, "valid source document")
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
    process_notice.image_notice.remove_cache(path.name)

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
    body_entries = list(entries)
    for notice_id, metadata in saved.items():
        if (notice_id in active or metadata.get("source_status") not in (None, "active") or
                metadata.get("source_refresh_required") or notice_retention.is_expired(metadata)):
            continue
        try:
            published = date.fromisoformat(metadata.get("published_date", ""))
        except (TypeError, ValueError):
            continue
        if since <= published <= until:
            continue  # A confirmed list absence is removed below without a detail request.
        if metadata.get("title") and metadata.get("source_url"):
            body_entries.append(SimpleNamespace(notice_id=notice_id, title=metadata["title"],
                url=metadata["source_url"], published=published, ordinal=metadata.get("board_number")))
    mandatory = set()
    candidates = []
    for entry in body_entries:
        metadata = saved.get(entry.notice_id, {})
        reused = bool(owners.get(entry.ordinal, set()) - {entry.notice_id})
        changed = bool(metadata) and any(metadata.get(key) != value for key, value in (
            ("title", entry.title), ("board_number", entry.ordinal), ("published_date", entry.published.isoformat())))
        required = entry.notice_id in active and (withdrawn(metadata) or bool(metadata.get("source_verification_pending")) or
                    ((reused or changed) and metadata.get("source_identity_verified_for") != identity_key(entry)))
        if required:
            mandatory.add(entry.notice_id)
        elif metadata and not metadata.get("source_refresh_required") and not notice_retention.is_expired(metadata):
            checked = notice_revisions.timestamp(metadata.get("source_body_checked_at")) or notice_revisions.timestamp(metadata.get("source_body_verified_at"))
            recent = entry.published >= until-timedelta(days=14)
            interval = BODY_RECHECK_INTERVAL if recent else OLDER_BODY_RECHECK_INTERVAL
            if not notice_revisions.has_baseline(metadata) or checked is None or checked > now or now - checked >= interval:
                candidates.append((0 if recent else 1, checked or datetime.min.replace(tzinfo=timezone.utc), entry.notice_id))
    # Reposts take priority. Regular checks rotate through the oldest checked
    # documents and share the existing bounded source-request budget.
    regular = {notice_id for _, _, notice_id in sorted(candidates)[:max(0, MAX_SOURCE_PROBES-len(mandatory))]}
    probes: dict[str, SourceProbe] = {}
    def probe(notice_id: str, url: str) -> SourceProbe:
        if notice_id not in probes:
            if len(probes) >= MAX_SOURCE_PROBES: return SourceProbe("unknown", evidence="verification budget")
            probes[notice_id] = probe_source(url)
        return probes[notice_id]
    fingerprints = {}
    for entry in body_entries:
        path = root / entry.notice_id
        metadata = dict(saved.get(entry.notice_id, {}))
        before = dict(metadata)
        restored = metadata.get("source_status") == "withdrawn"
        verification_key = identity_key(entry)
        verify = entry.notice_id in mandatory
        if not metadata and not verify: continue  # The normal generator validates a new ID before publication.
        facts = dict(source_status="active", source_expected_title=entry.title,
                     source_published_date=entry.published.isoformat(), board_number=entry.ordinal)
        if entry.notice_id in active:
            if any(metadata.get(key) != value for key, value in facts.items()): metadata["source_verified_at"] = stamp
            metadata.update(facts)
        metadata.setdefault("notice_id", entry.notice_id); metadata.setdefault("source_url", entry.url)
        for key in ("source_missing_since", "source_missing_checks", "source_missing_evidence"):
            metadata.pop(key, None)
        date_changed = metadata.get("published_date") != entry.published.isoformat()
        metadata["published_date"] = entry.published.isoformat()
        cached = stored_fingerprint(path)
        if verify or entry.notice_id in regular:
            result = probe(entry.notice_id, entry.url)
            metadata["source_body_checked_at"] = stamp
            document = result.document
            valid = (result.state == "present" and document is not None and
                     document.title == entry.title and document.published_date == entry.published.isoformat())
            if valid:
                current = fingerprint(document.title, document.body)
                metadata.update(source_body_verified_at=stamp, source_current_body_sha256=current,
                                source_verification_pending=False)
                if entry.notice_id in active:
                    metadata["source_identity_verified_for"] = verification_key
                metadata.pop("source_body_check_error", None)
                previous_body_digest = cached or before.get("source_body_sha256", "")
                previous_content = (notice_revisions.content_fingerprint(previous_body_digest, process_notice.stored_attachments(before))
                                    if previous_body_digest else "")
                current_content = notice_revisions.content_fingerprint(current, document.attachments)
                notice_revisions.record_change(metadata, previous_content, current_content, stamp,
                                               previous_body=previous_body_digest, current_body=current)
                if entry.notice_id in active:
                    fingerprints[current] = entry.notice_id
                if restored or current != cached or metadata.get("title") != entry.title:
                    metadata["source_refresh_required"] = True
                elif document.attachments != process_notice.stored_attachments(before):
                    # Attachment-only edits update the footer without retranslation,
                    # a body-change marker, or a subscriber notification.
                    metadata["attachments"] = document.attachments
                    notice_revisions.mark_published(metadata, current_content, stamp)
                    process_notice.render_stored_notice_pages(path, metadata)
            elif (result.state == "needs-ocr" and document is not None and document.title == entry.title and
                  document.published_date == entry.published.isoformat()):
                metadata.update(source_verification_pending=True,source_refresh_required=True,
                                source_body_check_error="source image text extraction pending")
            elif verify:
                metadata.update(source_verification_pending=True, source_refresh_required=True)
            else:
                # An unavailable body is not proof of an edit or withdrawal.
                metadata["source_body_check_error"] = result.evidence or "source verification unavailable"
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
        # The complete, validated board range is the deletion authority. One
        # absence is enough, independently of the detail page's availability.
        cached = stored_fingerprint(path)
        if cached: metadata["source_body_sha256"] = cached
        metadata.update(source_status="withdrawn", source_withdrawn_at=stamp,
                        source_removal_evidence="absent from validated complete board range",
                        replacement_notice_id=fingerprints.get(cached) if cached else None)
        for key in ("source_missing_since", "source_missing_checks", "source_missing_evidence"):
            metadata.pop(key, None)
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
