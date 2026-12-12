"""Recover previous bilingual documents only when their source fingerprint matches."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

import notice_revisions
import process_notice


def previous_version(directory: Path, event: dict) -> dict | None:
    notice_id = directory.name
    before = event.get("before_sha256", "")
    observed = event.get("observed_at", "")
    if (not re.fullmatch(r"[0-9]{1,20}", notice_id) or
            not isinstance(before, str) or not re.fullmatch(r"[0-9a-f]{64}", before) or
            notice_revisions.timestamp(observed) is None):
        return None
    root = Path(__file__).resolve().parents[1]
    prefix = f"site/notices/{notice_id}"

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=root, check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, encoding="utf-8").stdout

    try:
        commits = git("log", "--format=%H", "--", prefix + "/ko/notice.txt", prefix + "/metadata.json").splitlines()
    except (OSError, subprocess.CalledProcessError):
        return None
    for commit in commits:
        if not re.fullmatch(r"[0-9a-f]{40,64}", commit):
            continue
        try:
            meta = json.loads(git("show", f"{commit}:{prefix}/metadata.json"))
            ko = git("show", f"{commit}:{prefix}/ko/notice.txt")
            title, body = process_notice.korean_document_parts(ko)
            attachments = process_notice.stored_attachments(meta)
            fingerprint = notice_revisions.content_fingerprint(process_notice.notice_fingerprint(title, body), attachments)
            if not title or not body or fingerprint != before:
                continue
            en = git("show", f"{commit}:{prefix}/en/notice.txt")
            english_title = process_notice.document_title(en, "en")
            if not english_title or not en.strip():
                continue
            version = sha256(json.dumps([notice_id, observed, ko, en], ensure_ascii=False).encode("utf-8")).hexdigest()
            return {"kind":"version", "id":notice_id, "version":version, "replacedAt":observed,
                    "publishedDate":meta.get("published_date", ""), "koText":ko, "enText":en,
                    "koHtml":process_notice.render_page("ko", title, ko, meta["source_url"], meta.get("published_date", ""), attachments),
                    "enHtml":process_notice.render_page("en", english_title, en, meta["source_url"], meta.get("published_date", ""), attachments)}
        except (OSError, subprocess.CalledProcessError, ValueError, KeyError):
            continue
    return None
