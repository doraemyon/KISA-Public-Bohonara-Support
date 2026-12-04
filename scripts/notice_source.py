"""Reconcile the archive against complete date ranges of the official board."""
from __future__ import annotations
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import notice_retention
import process_notice

def stored_fingerprint(path: Path) -> str:
    try:
        title,body=process_notice.korean_document_parts((path/"ko/notice.txt").read_text(encoding="utf-8"))
    except OSError:
        return ""
    if not title or not body: return ""
    return sha256((process_notice.normalize_inline(title)+"\n"+process_notice.normalize_inline(body)).encode("utf-8")).hexdigest()

def write(path: Path, metadata: dict) -> None:
    path.write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")

def remove_public_files(path: Path) -> None:
    base=(process_notice.SITE_ROOT/"notices").resolve()
    if not re.fullmatch(r"[0-9]{1,20}",path.name) or path.is_symlink() or not path.resolve().is_relative_to(base):
        raise RuntimeError("Invalid archive directory.")
    for relative in notice_retention.FILES:
        target=path/relative
        if not target.resolve().is_relative_to(path.resolve()): raise RuntimeError("Invalid notice file path.")
        target.unlink(missing_ok=True)

def reconcile(entries, since: date, until: date, *, now: datetime | None = None) -> list[str]:
    # An empty, duplicate or internally inconsistent snapshot never authorizes removal.
    if not entries: raise RuntimeError("An empty source snapshot cannot remove notices.")
    identities=[entry.notice_id for entry in entries]
    ordinals=[entry.ordinal for entry in entries if entry.ordinal is not None]
    if len(identities)!=len(set(identities)) or len(ordinals)!=len(set(ordinals)):
        raise RuntimeError("The source snapshot contains duplicate identities or numbers.")
    if not ordinals: raise RuntimeError("The source snapshot has no numbered notices.")
    now=now or datetime.now(timezone.utc)
    stamp=now.isoformat(timespec="seconds").replace("+00:00","Z")
    active={entry.notice_id:entry for entry in entries}
    fingerprints={}
    for entry in entries:
        path=process_notice.SITE_ROOT/"notices"/entry.notice_id
        metadata=notice_retention.metadata_for(process_notice.SITE_ROOT,entry.notice_id)
        if not metadata: continue
        before=dict(metadata)
        if metadata.get("source_status")=="withdrawn": metadata["source_restored_at"]=stamp
        facts = dict(source_status="active",source_expected_title=entry.title,
                     source_published_date=entry.published.isoformat(),board_number=entry.ordinal)
        if any(metadata.get(key)!=value for key,value in facts.items()):
            metadata["source_verified_at"]=stamp
        metadata.update(facts)
        metadata.pop("source_missing_since",None);metadata.pop("source_missing_checks",None)
        if metadata.get("title")!=entry.title:
            metadata["source_refresh_required"]=True
        date_changed=metadata.get("published_date")!=entry.published.isoformat()
        metadata["published_date"]=entry.published.isoformat()
        fingerprint=stored_fingerprint(path)
        if fingerprint and metadata.get("title")==entry.title:
            metadata["source_body_sha256"]=fingerprint
            fingerprints[fingerprint]=entry.notice_id
        if metadata!=before: write(path/"metadata.json",metadata)
        if date_changed and not metadata.get("source_refresh_required"):
            process_notice.render_stored_notice_pages(path,metadata)
    withdrawn=[]
    for file in sorted((process_notice.SITE_ROOT/"notices").glob("*/metadata.json")):
        if file.parent.name in active: continue
        metadata=notice_retention.metadata_for(process_notice.SITE_ROOT,file.parent.name)
        try: published=date.fromisoformat(metadata.get("published_date",""))
        except (TypeError,ValueError): continue
        if not since<=published<=until or notice_retention.is_expired(metadata): continue
        if metadata.get("source_status")=="withdrawn": continue
        first=metadata.get("source_missing_since")
        try: elapsed=(now-datetime.fromisoformat(str(first).replace("Z","+00:00"))).total_seconds()
        except (TypeError,ValueError): elapsed=0;first=stamp
        checks=int(metadata.get("source_missing_checks",0))+1
        metadata.update(source_status="missing",source_missing_since=first or stamp,source_missing_checks=checks)
        if checks>=2 and elapsed>=60:
            fingerprint=stored_fingerprint(file.parent)
            if fingerprint: metadata["source_body_sha256"]=fingerprint
            replacement=fingerprints.get(fingerprint) if fingerprint else None
            metadata.update(source_status="withdrawn",source_withdrawn_at=stamp,replacement_notice_id=replacement)
            remove_public_files(file.parent)
            withdrawn.append(file.parent.name)
        write(file,metadata)
    return withdrawn

def withdrawn(metadata: dict) -> bool:
    return metadata.get("source_status")=="withdrawn"

def full_scan_since(day: date, fallback: date) -> date:
    dates=[fallback]
    for path in (process_notice.SITE_ROOT/"notices").glob("*/metadata.json"):
        metadata=notice_retention.metadata_for(process_notice.SITE_ROOT,path.parent.name)
        if withdrawn(metadata) or notice_retention.is_expired(metadata): continue
        try: dates.append(date.fromisoformat(metadata.get("published_date","")))
        except (ValueError,TypeError): pass
    return max(notice_retention.cutoff(day),min(dates))
