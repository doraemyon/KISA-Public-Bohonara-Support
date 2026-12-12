from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import notice_revisions
import notice_versions
import process_notice


class PreviousVersionTests(unittest.TestCase):
    def test_restores_the_matching_bilingual_pair_without_changing_its_text(self):
        ko = process_notice.korean_document("Example", "□ 개요\no Previous body")
        en = "Title:\nExample\n\nSummary:\nPrevious summary\n\nBody:\n□ Overview\no Previous body\n"
        title, body = process_notice.korean_document_parts(ko)
        before = notice_revisions.content_fingerprint(process_notice.notice_fingerprint(title, body), [])
        metadata = {"source_url":"https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=333", "published_date":"2026-12-01", "attachments":[]}

        def run(command, **_):
            if command[1] == "log":
                return SimpleNamespace(stdout="a" * 40 + "\n")
            file = command[-1].split(":", 1)[1]
            return SimpleNamespace(stdout={"site/notices/333/metadata.json":json.dumps(metadata),
                                          "site/notices/333/ko/notice.txt":ko,
                                          "site/notices/333/en/notice.txt":en}[file])

        with mock.patch.object(notice_versions.subprocess, "run", side_effect=run):
            event = {"observed_at":"2026-12-10T00:00:00Z", "before_sha256":before}
            saved = notice_versions.previous_version(Path("333"), event)
            self.assertEqual(saved["koText"], ko)
            self.assertEqual(saved["enText"], en)
            self.assertIn("Previous body", saved["enHtml"])
            self.assertNotIn("revision", saved)
            event["before_sha256"] = "0" * 64
            self.assertIsNone(notice_versions.previous_version(Path("333"), event))

    def test_rejects_invalid_paths_and_missing_fingerprints_before_reading_git(self):
        with mock.patch.object(notice_versions.subprocess, "run") as git:
            self.assertIsNone(notice_versions.previous_version(Path("invalid"), {}))
            self.assertIsNone(notice_versions.previous_version(Path("333"), {}))
            git.assert_not_called()
