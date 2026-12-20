from datetime import date
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import notice_retention
import process_notice
import recover_missing_notices
import recovery_queue
import publish_archive

class NoticeRetentionTests(unittest.TestCase):
    def test_calendar_cutoff_and_unknown_dates(self):
        self.assertEqual(notice_retention.cutoff(date(2024,2,29)), date(2023,2,28))
        self.assertTrue(notice_retention.is_expired({"published_date":"2025-12-03"}, date(2026,12,4)))
        for value in ("2025-12-04", "", None, "2025-02-30", "2025-2-01", "2027-01-01"):
            self.assertFalse(notice_retention.is_expired({"published_date":value}, date(2026,12,4)))

    def test_removes_only_expired_files_keeps_metadata_and_excludes_from_index_and_recovery(self):
        with tempfile.TemporaryDirectory() as temp:
            site = Path(temp) / "site"
            for notice_id, published in (("111","2025-12-03"),("222","2025-12-04"),("333","")):
                directory = site / "notices" / notice_id
                directory.mkdir(parents=True)
                (directory / "metadata.json").write_text(json.dumps({"notice_id":notice_id,"title":"제목", "published_date":published}), encoding="utf-8")
                for relative in notice_retention.FILES:
                    path = directory / relative; path.parent.mkdir(exist_ok=True)
                    path.write_text("body",encoding="utf-8")
            with mock.patch.object(notice_retention, "today", return_value=date(2026,12,4)), mock.patch.object(process_notice, "SITE_ROOT", site):
                self.assertEqual(notice_retention.prune(site), ["111"])
                self.assertEqual(notice_retention.prune(site), ["111"])  # Safe to retry.
                self.assertEqual({entry["notice_id"] for entry in process_notice.stored_notice_entries()}, {"222","333"})
                old = notice_retention.metadata_for(site,"111")
                self.assertEqual(old["published_date"],"2025-12-03")
                self.assertTrue(old["retention_expired"])
                self.assertFalse((site/"notices/111/en/notice.txt").exists())
                self.assertTrue((site/"notices/222/en/notice.txt").exists())
                with mock.patch.object(recover_missing_notices.notice_catalog,"fetch_page",side_effect=RuntimeError("offline")), mock.patch.object(recovery_queue,"QUEUE_PATH",Path(temp)/"queue.json"), mock.patch.object(recover_missing_notices,"recent_notices",return_value=[("111","제목","https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=111")]):
                    self.assertEqual(recover_missing_notices.reconcile(False,rss_only=True),[])

    def test_manual_request_for_an_expired_notice_never_translates_or_creates_bilingual_pages(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.dict("os.environ", {"NOTICE_URL":"https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=111", "NOTICE_TITLE":"Old notice"}):
            site = Path(temp)/"site"
            with mock.patch.object(process_notice,"SITE_ROOT",site), mock.patch.object(process_notice,"fetch_notice",return_value=process_notice.NoticeDocument("Old notice","body","2025-12-03",[])), mock.patch.object(notice_retention,"today",return_value=date(2026,12,4)), mock.patch.object(process_notice,"english_document") as translate:
                process_notice.main()
                translate.assert_not_called()
                self.assertTrue(notice_retention.metadata_for(site,"111")["retention_expired"])
                self.assertNotIn('data-notice-id="111"',(site/"index.html").read_text(encoding="utf-8"))

    def test_publisher_skips_expired_files_and_completes_daily_cleanup_with_no_remaining_documents(self):
        with tempfile.TemporaryDirectory() as temp:
            site = Path(temp)/"site"; directory=site/"notices/111"; directory.mkdir(parents=True)
            (directory/"metadata.json").write_text(json.dumps({"notice_id":"111","published_date":"2025-12-03"}),encoding="utf-8")
            calls=[]
            def request(url, token, body=None, *, stage):
                if stage=="GitHub OIDC token request": return {"value":"jwt"}
                if stage=="D1 archive manifest": return {"documents":{},"index":"", "retentionDay":"2026-12-03", "expired":[]}
                calls.append(json.loads(body)); return {"ok":True}
            with mock.patch.dict("os.environ",{"PUBLIC_BASE_URL":"https://alerts.example.test", "ACTIONS_ID_TOKEN_REQUEST_URL":"https://oidc.example.test", "ACTIONS_ID_TOKEN_REQUEST_TOKEN":"test"}), mock.patch.object(process_notice,"SITE_ROOT",site), mock.patch.object(notice_retention,"today",return_value=date(2026,12,4)), mock.patch.object(publish_archive,"request_json",side_effect=request):
                publish_archive.main()
            self.assertEqual(len(calls),1)
            self.assertEqual(calls[0]["expired"],[{"id":"111","publishedDate":"2025-12-03"}])
            self.assertNotIn('data-notice-id="111"',calls[0]["html"])

    def test_missing_image_defers_only_its_notice_and_keeps_existing_public_links(self):
        with tempfile.TemporaryDirectory() as temp:
            site = Path(temp) / "site"
            image = "../images/" + "a" * 64 + ".png"
            for notice_id, images in (("111", [image]), ("222", []), ("333", [image])):
                directory = site / "notices" / notice_id
                directory.mkdir(parents=True)
                metadata = {"notice_id": notice_id, "title": notice_id,
                            "published_date": "2026-12-04", "source_images": images}
                (directory / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
                for relative in notice_retention.FILES:
                    path = directory / relative
                    path.parent.mkdir(exist_ok=True)
                    path.write_text("body", encoding="utf-8")
            calls = []

            def request(url, token, body=None, *, stage):
                if stage == "GitHub OIDC token request":
                    return {"value": "jwt"}
                if stage == "D1 archive manifest":
                    return {"documents": {"111": "old"}, "index": "", "retentionDay": "2026-12-04"}
                calls.append(json.loads(body))
                return {"ok": True}

            env = {"PUBLIC_BASE_URL": "https://alerts.example.test",
                   "ACTIONS_ID_TOKEN_REQUEST_URL": "https://oidc.example.test",
                   "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "test"}
            with (mock.patch.dict("os.environ", env),
                  mock.patch.object(process_notice, "SITE_ROOT", site),
                  mock.patch.object(notice_retention, "today", return_value=date(2026, 12, 4)),
                  mock.patch.object(publish_archive, "request_json", side_effect=request)):
                publish_archive.main()

            self.assertEqual([call["id"] for call in calls if call["kind"] == "document"], ["222"])
            index = next(call["html"] for call in calls if call["kind"] == "index")
            self.assertIn('data-notice-id="111"', index)
            self.assertIn('data-notice-id="222"', index)
            self.assertNotIn('data-notice-id="333"', index)

if __name__ == "__main__": unittest.main()
