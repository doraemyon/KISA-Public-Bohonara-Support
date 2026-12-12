"""Verify recorded edits against the actual saved Korean documents, without sending alerts."""
from __future__ import annotations

import json
from pathlib import Path

import notice_revisions
import notice_versions
import process_notice


def body_digest(text: str) -> str:
    title, body = process_notice.korean_document_parts(text)
    return process_notice.notice_fingerprint(title, body) if title and body else ""


def classify(directory: Path, metadata: dict) -> tuple[int, int, int]:
    body_changes = non_body_changes = unverified = 0
    for event in metadata.get("revision_history", []) or []:
        if not isinstance(event, dict):
            continue
        before = notice_versions.previous_version(directory, event)
        after = notice_versions.previous_version(directory, {**event, "before_sha256":event.get("after_sha256", "")})
        before_body = body_digest(before["koText"]) if before else ""
        after_body = body_digest(after["koText"]) if after else ""
        # Reclassification never creates a sendable event.
        event["notify_eligible"] = False
        if not before_body or not after_body:
            event.pop("before_body_sha256", None)
            event.pop("after_body_sha256", None)
            unverified += 1
            continue
        event.update(before_body_sha256=before_body, after_body_sha256=after_body)
        if before_body == after_body:
            non_body_changes += 1
        else:
            body_changes += 1
    saved = directory / "ko/notice.txt"
    if saved.exists():
        digest = body_digest(saved.read_text(encoding="utf-8"))
        current = notice_revisions.content_fingerprint(digest, process_notice.stored_attachments(metadata))
        if digest and current == metadata.get("source_revision_baseline_sha256"):
            metadata["source_revision_baseline_body_sha256"] = digest
    return body_changes, non_body_changes, unverified


def main() -> None:
    totals = [0, 0, 0]
    for path in (process_notice.SITE_ROOT / "notices").glob("*/metadata.json"):
        metadata = json.loads(path.read_text(encoding="utf-8"))
        if not metadata.get("revision_history"):
            continue
        results = classify(path.parent, metadata)
        totals = [a+b for a,b in zip(totals, results)]
        path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2)+"\n", encoding="utf-8", newline="\n")
        process_notice.render_stored_notice_pages(path.parent, metadata)
        print(f"{path.parent.name}: body={results[0]}, non-body={results[1]}, unverified={results[2]}")
    process_notice.write_notice_index()
    print(f"Verified body revisions: {totals[0]}; non-body: {totals[1]}; unverified: {totals[2]}. No notifications requested.")


if __name__ == "__main__":
    main()
