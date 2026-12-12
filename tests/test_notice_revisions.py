from __future__ import annotations

import sys
from pathlib import Path
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import notice_revisions
import process_notice


class NoticeRevisionTests(unittest.TestCase):
    def test_first_comparison_is_silent_and_only_subsequent_changes_notify(self):
        meta = {}
        notice_revisions.record_change(meta, "a" * 64, "b" * 64, "2026-12-04T00:00:00Z")
        self.assertFalse(meta["revision_history"][0]["notify_eligible"])
        self.assertTrue(notice_revisions.has_baseline(meta))
        notice_revisions.record_change(meta, "a" * 64, "c" * 64, "2026-12-04T00:30:00Z")
        self.assertTrue(meta["revision_history"][1]["notify_eligible"])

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
        self.assertIn('aria-label="원문 수정 이력 있음"', page)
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
        history = [{"observed_at": "2026-12-04T00:00:00Z"}]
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


if __name__ == "__main__":
    unittest.main()
