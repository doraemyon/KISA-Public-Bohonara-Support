from __future__ import annotations

import sys
import json
import tempfile
from pathlib import Path
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import notice_revisions
import process_notice


class NoticeRevisionTests(unittest.TestCase):
    def test_current_difference_marker_clears_after_publication_even_with_real_history(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(process_notice,"SITE_ROOT",Path(temp)):
            directory=Path(temp)/"notices/333"
            for language in ("ko","en"):
                (directory/language).mkdir(parents=True)
                (directory/language/"index.html").write_text("page",encoding="utf-8")
            stored=process_notice.korean_document("Example","□ 개요\no Version 1")
            updated=process_notice.korean_document("Example","□ 개요\no Version 2")
            (directory/"ko/notice.txt").write_text(stored,encoding="utf-8")
            title,body=process_notice.korean_document_parts(updated)
            metadata={"notice_id":"333","title":"Example","source_refresh_required":True,
                      "source_body_verified_at":"2026-12-10T00:00:00Z",
                      "source_current_body_sha256":process_notice.notice_fingerprint(title,body),
                      "revision_history":[{"observed_at":"2026-12-10T00:00:00Z","before_body_sha256":"a"*64,"after_body_sha256":"b"*64}]}
            path=directory/"metadata.json"
            path.write_text(json.dumps(metadata),encoding="utf-8")
            self.assertTrue(process_notice.stored_notice_entries()[0]["has_revisions"])
            (directory/"ko/notice.txt").write_text(updated,encoding="utf-8")
            metadata["source_refresh_required"]=False
            path.write_text(json.dumps(metadata),encoding="utf-8")
            self.assertFalse(process_notice.stored_notice_entries()[0]["has_revisions"])
            self.assertTrue(notice_revisions.body_revision(metadata["revision_history"][0]))
            (directory/"ko/notice.txt").write_text(updated.replace("□ 개요", "\n□ 개요\n"),encoding="utf-8")
            self.assertFalse(process_notice.stored_notice_entries()[0]["has_revisions"])
            metadata["source_body_check_error"]="HTTP 429"
            (directory/"ko/notice.txt").write_text(stored,encoding="utf-8")
            path.write_text(json.dumps(metadata),encoding="utf-8")
            self.assertFalse(process_notice.stored_notice_entries()[0]["has_revisions"])

    def test_first_comparison_is_silent_and_only_subsequent_changes_notify(self):
        meta = {"published_date":"2026-12-04"}
        notice_revisions.record_change(meta, "a" * 64, "b" * 64, "2026-12-04T00:00:00Z")
        self.assertFalse(meta["revision_history"][0]["notify_eligible"])
        self.assertTrue(notice_revisions.has_baseline(meta))
        notice_revisions.record_change(meta, "a" * 64, "c" * 64, "2026-12-04T00:30:00Z")
        self.assertTrue(meta["revision_history"][1]["notify_eligible"])

    def test_revision_policy_uses_korean_midnight_and_blocks_next_day_retries(self):
        self.assertTrue(notice_revisions.same_day_revision("2026-12-16","2026-12-16T14:59:59Z","2026-12-16T14:59:59Z"))
        self.assertFalse(notice_revisions.same_day_revision("2026-12-16","2026-12-16T15:00:00Z"))
        self.assertFalse(notice_revisions.same_day_revision("2026-12-16","2026-12-16T14:59:59Z","2026-12-16T15:00:00Z"))
        self.assertTrue(notice_revisions.same_day_revision("2026-12-17","2026-12-16T15:00:00Z"))
        self.assertFalse(notice_revisions.same_day_revision(None,"2026-12-16T14:00:00Z"))

    def test_a_copied_repository_must_establish_its_own_silent_baseline(self):
        meta = {}
        with mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": "original/service"}):
            notice_revisions.record_change(meta, "a" * 64, "b" * 64, "2026-12-04T00:00:00Z")
        with mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": "other-team/service"}):
            self.assertFalse(notice_revisions.has_baseline(meta))
            notice_revisions.record_change(meta, "b" * 64, "c" * 64, "2026-12-04T01:00:00Z")
            self.assertFalse(meta["revision_history"][-1]["notify_eligible"])

    def test_revision_icon_only_marks_notices_with_change_history(self):
        entries = [{"notice_id":"333","title":"Changed","published_date":"2026-12-03",
                    "has_korean":True,"has_english":True,"has_revisions":True},
                   {"notice_id":"334","title":"Unchanged","published_date":"2026-12-03",
                    "has_korean":True,"has_english":True,"has_revisions":False}]
        page = process_notice.render_notice_index(entries)
        self.assertEqual(page.count('class="notice-list__revision"'), 1)
        self.assertIn('aria-label="원문과 본문이 달라 갱신 중"', page)
        self.assertIn('fill="#f0d891"', page)

    def test_initial_save_and_retries_do_not_create_duplicate_changes(self):
        meta = {}
        notice_revisions.record_change(meta, "", "a" * 64, "2026-12-04T00:00:00Z")
        self.assertNotIn("revision_history", meta)
        notice_revisions.record_change(meta, "a" * 64, "b" * 64, "2026-12-04T00:01:00Z")
        notice_revisions.record_change(meta, "a" * 64, "b" * 64, "2026-12-04T00:02:00Z")
        self.assertEqual(len(meta["revision_history"]), 1)
        notice_revisions.record_change(meta, "a" * 64, "a" * 64, "2026-12-04T00:03:00Z")
        self.assertEqual(len(meta["revision_history"]), 2)

    def test_only_the_published_revision_is_marked_complete(self):
        meta = {}
        notice_revisions.record_change(meta, "a" * 64, "b" * 64, "2026-12-04T00:00:00Z")
        notice_revisions.record_change(meta, "a" * 64, "c" * 64, "2026-12-04T00:01:00Z")
        notice_revisions.mark_published(meta, "c" * 64, "2026-12-04T00:03:00Z")
        self.assertNotIn("published_at", meta["revision_history"][0])
        self.assertEqual(meta["revision_history"][1]["published_at"], "2026-12-04T00:03:00Z")

    def test_history_is_bilingual_localized_and_outside_the_copyable_document(self):
        history = [{"observed_at": "2026-12-04T00:00:00Z", "before_body_sha256":"a"*64, "after_body_sha256":"b"*64}]
        for language, heading in (("ko", "변경 확인 이력"), ("en", "Change detection history")):
            page = process_notice.render_page(language, "Example", "Title\nBody", "https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=333", revision_history=history)
            self.assertIn(heading, page)
            self.assertIn("2026-12-04 09:00:00 KST", page)
            parser = process_notice.DocumentParser(); parser.feed(page)
            copyable = next(n for n in process_notice.walk(parser.root) if n.attrs.get("id") == "notice-text")
            self.assertNotIn(heading, process_notice.plain_inline(copyable))

    def test_invalid_or_untrusted_timestamp_is_not_inserted_into_html(self):
        self.assertEqual(notice_revisions.render_history("ko", [{"observed_at": '<script>alert(1)</script>'}]), "")
        self.assertEqual(notice_revisions.render_history("en", [{"observed_at": "2026-12-04T00:00:00"}]), "")
        self.assertEqual(notice_revisions.render_history("ko", None), "")

    def test_attachment_only_changes_never_become_body_revisions_or_notifications(self):
        meta = {}
        notice_revisions.record_change(meta,"", "a"*64,"2026-12-04T00:00:00Z",previous_body="",current_body="1"*64)
        notice_revisions.record_change(meta,"a"*64, "b"*64,"2026-12-04T00:30:00Z",previous_body="1"*64,current_body="1"*64)
        event = meta["revision_history"][0]
        self.assertFalse(event["notify_eligible"])
        self.assertFalse(notice_revisions.body_revision(event))
        self.assertEqual(notice_revisions.render_history("ko", [event]), "")

    def test_a_later_attachment_change_does_not_repeat_a_body_change_awaiting_translation(self):
        meta = {"published_date":"2026-12-04"}
        notice_revisions.record_change(meta,"", "a"*64,"2026-12-04T00:00:00Z",current_body="1"*64)
        notice_revisions.record_change(meta,"a"*64, "b"*64,"2026-12-04T00:30:00Z",previous_body="1"*64,current_body="2"*64)
        notice_revisions.record_change(meta,"a"*64, "c"*64,"2026-12-04T01:00:00Z",previous_body="1"*64,current_body="2"*64)
        self.assertTrue(meta["revision_history"][0]["notify_eligible"])
        self.assertFalse(meta["revision_history"][1]["notify_eligible"])
        self.assertFalse(notice_revisions.body_revision(meta["revision_history"][1]))


if __name__ == "__main__":
    unittest.main()
