#!/usr/bin/env python3
"""Reconcile the official notice list with the bilingual archive."""

from __future__ import annotations

import argparse
import calendar
from datetime import date, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import image_notice

import notice_catalog
import notice_retention
import notice_source
import process_notice
import recovery_queue


RSS_URL = "https://www.boho.or.kr/kr/rss.do?bbsId=B0000133"
NOTICE_TIMEOUT = 120
# Reserve job time for bounded source probes, offline setup and D1 publication.
RUN_BUDGET = 15 * 60


def three_months_before(day: date) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 - 3, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def recent_notices() -> list[tuple[str, str, str]]:
    request = urllib.request.Request(
        RSS_URL,
        headers={"User-Agent": "kisa-notice-formatter/3.0 (+GitHub Actions)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            root = ET.fromstring(response.read())
    except (urllib.error.HTTPError, urllib.error.URLError, ET.ParseError) as error:
        print(f"WARNING: Could not read the KISA RSS feed: {error}", file=sys.stderr)
        return []

    notices: list[tuple[str, str, str]] = []
    for item in root.findall(".//item")[:30]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        try:
            _url, notice_id = process_notice.validate_notice_url(link)
        except RuntimeError as error:
            print(f"WARNING: Skipping an invalid RSS item: {error}", file=sys.stderr)
            continue
        if title:
            notices.append((notice_id, title, link))
    return notices


def is_complete(notice_id: str) -> bool:
    root = process_notice.SITE_ROOT / "notices" / notice_id
    try:
        for language in ("ko", "en"):
            for filename in ("index.html", "notice.txt"):
                if (root / language / filename).stat().st_size == 0:
                    return False
        metadata = json.loads((root / "metadata.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return (
        not notice_source.withdrawn(metadata)
        and not metadata.get("source_refresh_required")
        and metadata.get("notice_id") == notice_id
        and metadata.get("translation_status", "complete") == "complete"
        and not image_notice.has_missing_images(root, metadata.get("source_images", []))
    )


def reconcile(full_scan: bool, *, rss_only: bool = False, archive_only: bool = False) -> list[tuple[str, str, str]]:
    today = notice_retention.today()
    recent_since = today - timedelta(days=notice_retention.RECENT_NOTICE_DAYS)
    site = process_notice.SITE_ROOT

    def in_scope(notice_id: str) -> bool:
        metadata = notice_retention.metadata_for(site, notice_id)
        return notice_retention.is_archived(metadata, today) == archive_only

    if rss_only:
        discovered = recent_notices()
        # RSS is not a deletion feed. The first board page supplies a safe, complete
        # date interval; its oldest day is excluded because it can continue on page two.
        try:
            first_page = notice_catalog.fetch_page(1)
            numbered = [entry for entry in first_page if entry.ordinal is not None]
            if not numbered or any(a.ordinal != b.ordinal + 1 or a.published < b.published
                                   for a,b in zip(numbered,numbered[1:])):
                raise RuntimeError("The first source page changed during verification.")
            source_since = min(entry.published for entry in numbered) + timedelta(days=1)
            notice_source.reconcile(first_page, source_since, today)
            discovered.extend(entry.request() for entry in first_page if entry.ordinal is not None)
        except (OSError, RuntimeError, ValueError) as error:
            print(f"::warning::Source verification skipped; no removals applied: {error}")
    else:
        recovery_since = three_months_before(today) if full_scan or archive_only else recent_since
        since = notice_source.full_scan_since(today, recovery_since) if archive_only else recovery_since
        try:
            catalog = notice_catalog.official_notices(since, today)
            if catalog:
                notice_source.reconcile(catalog, since, today, archive_only=archive_only)
            if archive_only:
                # A missed notice within the backfill window also stays in the
                # daily queue if its translation needs another attempt.
                for entry in catalog:
                    if (recovery_since <= entry.published < recent_since and
                            not notice_retention.metadata_for(site, entry.notice_id)):
                        notice_source.write(site / "notices" / entry.notice_id / "metadata.json", {
                            "notice_id": entry.notice_id,
                            "title": entry.title,
                            "published_date": entry.published.isoformat(),
                            "source_url": entry.url,
                            "source_expected_title": entry.title,
                            "source_published_date": entry.published.isoformat(),
                            "source_archive_only": True,
                            "source_refresh_required": True,
                        })
            discovered = [entry.request() for entry in catalog
                          if entry.published >= recovery_since or archive_only]
        except (OSError, RuntimeError, ValueError) as error:
            print(f"::warning::Official KISA list scan failed: {error}. Trying recovery with the available sources.")
            discovered = [] if archive_only else recent_notices()

    # A retained document can be edited after it leaves the RSS/recent-discovery
    # window. Include changed bodies and any missing or damaged original images.
    for path in (process_notice.SITE_ROOT / "notices").glob("*/metadata.json"):
        metadata = notice_retention.metadata_for(process_notice.SITE_ROOT, path.parent.name)
        if (notice_retention.is_archived(metadata, today) != archive_only or
                notice_source.withdrawn(metadata) or notice_retention.is_expired(metadata)):
            continue
        if (not metadata.get("source_refresh_required") and
                not image_notice.has_missing_images(path.parent, metadata.get("source_images", []))):
            continue
        try:
            source_url, notice_id = process_notice.validate_notice_url(str(metadata.get("source_url") or ""))
        except RuntimeError:
            continue
        title = str(metadata.get("source_expected_title") or metadata.get("title") or "").strip()
        if title and notice_id == path.parent.name:
            discovered.append((notice_id, title, source_url))

    queued = recovery_queue.load_queue()
    active_queue, deferred_queue = [], []
    for notice in queued:
        (active_queue if in_scope(notice[0]) else deferred_queue).append(notice)
    candidates = {notice[0]: notice for notice in discovered if in_scope(notice[0])}
    for notice in active_queue:
        # New discoveries go first. Retries keep their order and use current source details.
        current = candidates.pop(notice[0], notice)
        candidates[notice[0]] = current
    missing = [notice for notice in candidates.values()
               if not notice_source.withdrawn(notice_retention.metadata_for(process_notice.SITE_ROOT, notice[0]))
               and not notice_retention.is_expired(notice_retention.metadata_for(process_notice.SITE_ROOT, notice[0]))
               and not is_complete(notice[0])]
    recovery_queue.write_queue(missing + deferred_queue)
    # Repair an index that is stale even when all document files are present.
    if discovered:
        process_notice.write_notice_index()
    return missing


def main(
    *, full_scan: bool = False, limit: int = 12,
    discover_only: bool = False, queued_only: bool = False, rss_only: bool = False,
    archive_only: bool = False,
) -> None:
    before_source = notice_source.publication_state() if discover_only else {}
    if queued_only:
        today = notice_retention.today()
        missing = [notice for notice in recovery_queue.load_queue()
                   if notice_retention.is_archived(
                       notice_retention.metadata_for(process_notice.SITE_ROOT, notice[0]), today) == archive_only]
    else:
        missing = reconcile(full_scan, rss_only=rss_only, archive_only=archive_only)
    if discover_only:
        recovery_queue.write_output("source_changes", str(before_source != notice_source.publication_state()).lower())
        recovery_queue.write_output("pending", str(len(missing)))
        print(f"Discovered {len(missing)} pending KISA notice(s).")
        return
    if not missing:
        print("No KISA notices need recovery.")
        return

    deadline = time.monotonic() + RUN_BUDGET
    env = {key: value for key, value in os.environ.items() if key != "GITHUB_OUTPUT"}
    recovered = 0
    attempted = 0
    for notice_id, title, link in missing[:limit]:
        if (notice_source.withdrawn(notice_retention.metadata_for(process_notice.SITE_ROOT, notice_id)) or
                notice_retention.is_expired(notice_retention.metadata_for(process_notice.SITE_ROOT, notice_id))):
            recovery_queue.remove_notice(notice_id)
            continue
        remaining = deadline - time.monotonic()
        if remaining < 10:
            break
        attempted += 1
        print(f"Recovering KISA notice {notice_id}: {title}")
        try:
            subprocess.run(
                [sys.executable, str(Path(process_notice.__file__).resolve())],
                env={**env, "NOTICE_URL": link, "NOTICE_TITLE": title},
                timeout=min(NOTICE_TIMEOUT, remaining),
                check=True,
            )
            if notice_retention.is_expired(notice_retention.metadata_for(process_notice.SITE_ROOT, notice_id)):
                recovery_queue.remove_notice(notice_id)
                continue
            if not is_complete(notice_id):
                raise RuntimeError("The complete bilingual files were not written.")
            recovery_queue.remove_notice(notice_id)
            recovered += 1
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            # Re-adding an item moves it behind untried requests.
            recovery_queue.add_notice(link, title)
            print(
                f"::warning::Notice {notice_id} is still queued for recovery: {error}",
                file=sys.stderr,
            )

    pending = len(recovery_queue.load_queue())
    report = f"Recovered {recovered}/{attempted} attempted notice(s); {pending} remain queued."
    print(report)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as output:
            output.write(report + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--full-scan", action="store_true")
    scope.add_argument("--rss-only", action="store_true")
    scope.add_argument("--archive-check", action="store_true")
    parser.add_argument("--limit", type=int, choices=range(1, 121), default=12, metavar="1..120")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--discover-only", action="store_true")
    mode.add_argument("--queued-only", action="store_true")
    args = parser.parse_args()
    main(
        full_scan=args.full_scan, limit=args.limit,
        discover_only=args.discover_only, queued_only=args.queued_only, rss_only=args.rss_only,
        archive_only=args.archive_check,
    )
