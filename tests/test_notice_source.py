from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import notice_catalog
import notice_source
import notice_retention
import process_notice
import publish_archive
import recover_missing_notices

class NoticeSourceTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.site=Path(self.temp.name)/"site"
  self.patch=mock.patch.object(process_notice,"SITE_ROOT",self.site);self.patch.start()
  self.clock=mock.patch.object(notice_retention,"today",return_value=date(2026,12,4));self.clock.start()
  self.now=datetime(2026,12,4,0,0,tzinfo=timezone.utc)
 def tearDown(self): self.clock.stop();self.patch.stop();self.temp.cleanup()
 def save(self,id,title="Spring",body="CVE-1 / version 1 / version 2",published="2026-12-03",number=2664):
  directory=self.site/"notices"/id;directory.mkdir(parents=True)
  meta={"notice_id":id,"title":title,"english_title":title,"published_date":published,"board_number":number,
        "source_url":f"https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId={id}","translation_status":"complete"}
  (directory/"metadata.json").write_text(json.dumps(meta),encoding="utf-8")
  for language in ("ko","en"):
   folder=directory/language;folder.mkdir()
   (folder/"index.html").write_text("<html>body</html>",encoding="utf-8")
   (folder/"notice.txt").write_text(process_notice.korean_document(title,body),encoding="utf-8")
 def entry(self,id="333",number=2664,title="Spring",published=date(2026,12,3)):
  return notice_catalog.Notice(id,title,f"https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId={id}",published,number)
 def meta(self,id):return notice_retention.metadata_for(self.site,id)
 def reconcile(self,rows,seconds=0):return notice_source.reconcile(rows,date(2026,11,28),date(2026,12,4),now=self.now+timedelta(seconds=seconds))
 def test_repost_keeps_current_id_and_retires_old_duplicate_after_two_spaced_checks(self):
  self.save("111");self.save("222",title="CISA",body="CVE-2 other body");self.save("333")
  rows=[self.entry()]
  self.assertEqual(self.reconcile(rows),[])
  self.assertEqual(self.reconcile(rows,30),[])
  self.assertTrue((self.site/"notices/111/ko/notice.txt").exists())
  self.assertEqual(self.reconcile(rows,61),["111","222"])
  self.assertEqual(self.meta("111")["replacement_notice_id"],"333")
  self.assertIsNone(self.meta("222")["replacement_notice_id"])
  self.assertEqual(self.meta("222")["title"],"CISA")
  self.assertFalse((self.site/"notices/111/ko/notice.txt").exists())
  self.assertTrue((self.site/"notices/333/en/notice.txt").exists())
  self.assertEqual([row["notice_id"] for row in process_notice.stored_notice_entries()],["333"])
 def test_same_title_with_different_body_is_never_declared_a_replacement(self):
  self.save("111",body="version 1 / version 2");self.save("333",body="version 3 / version 4")
  self.reconcile([self.entry()]);self.reconcile([self.entry()],61)
  self.assertIsNone(self.meta("111")["replacement_notice_id"])
 def test_temporarily_missing_notice_recovers_without_deletion_and_stable_scan_does_not_commit_churn(self):
  self.save("111");self.save("333")
  self.reconcile([self.entry()]);self.reconcile([self.entry("111",2665),self.entry()],61)
  self.assertEqual(self.meta("111")["source_status"],"active")
  self.assertNotIn("source_missing_since",self.meta("111"))
  before=(self.site/"notices/111/metadata.json").read_text()
  self.reconcile([self.entry("111",2665),self.entry()],120)
  self.assertEqual(before,(self.site/"notices/111/metadata.json").read_text())
 def test_empty_or_duplicate_snapshot_cannot_delete_any_files(self):
  self.save("111")
  for rows in ([],[self.entry(),self.entry("444")],[self.entry(),self.entry()]):
   with self.assertRaises(RuntimeError):self.reconcile(rows)
  self.assertTrue((self.site/"notices/111/ko/notice.txt").exists())
  self.assertNotIn("source_status",self.meta("111"))
 def test_partial_oldest_day_is_excluded_and_dates_are_repaired_without_translation(self):
  self.save("111",published="2026-11-27");self.save("333",published="2026-12-04")
  with mock.patch.object(process_notice,"english_document") as translate:
   self.reconcile([self.entry()]);self.reconcile([self.entry()],61)
   self.assertNotIn("source_status",self.meta("111"))
   self.assertEqual(self.meta("333")["published_date"],"2026-12-03")
   translate.assert_not_called()
 def test_restored_source_is_queued_again_and_a_withdrawn_manual_request_never_translates(self):
  self.save("111");self.save("333")
  self.reconcile([self.entry()]);self.reconcile([self.entry()],61)
  with mock.patch.dict("os.environ",{"NOTICE_URL":self.entry("111").url}),mock.patch.object(process_notice,"fetch_notice") as fetch:
   process_notice.main();fetch.assert_not_called()
  self.reconcile([self.entry("111",2665),self.entry()],122)
  self.assertEqual(self.meta("111")["source_status"],"active")
  self.assertIn("source_restored_at",self.meta("111"))
  self.assertFalse(recover_missing_notices.is_complete("111"))
 def test_title_changes_in_the_current_board_force_refresh(self):
  self.save("333",title="Old title")
  self.reconcile([self.entry()])
  self.assertTrue(self.meta("333")["source_refresh_required"])
  self.assertFalse(recover_missing_notices.is_complete("333"))
 def test_partial_renumbering_never_displays_duplicate_ordinals_or_deletes_valid_documents(self):
  self.save("111",body="different earlier notice");self.save("333")
  for id,stamp in (("111","2026-12-03T00:00:00Z"),("333","2026-12-04T00:00:00Z")):
   metadata=self.meta(id);metadata.update(source_status="active",source_verified_at=stamp)
   notice_source.write(self.site/"notices"/id/"metadata.json",metadata)
  entries={entry["notice_id"]:entry for entry in process_notice.stored_notice_entries()}
  self.assertEqual(entries["333"]["board_number"],"2664")
  self.assertEqual(entries["111"]["board_number"],"—")
  self.assertEqual(len(entries),2)
  self.assertTrue((self.site/"notices/111/ko/notice.txt").exists())

 def test_publisher_does_not_upload_retired_source_files_even_if_they_are_recreated(self):
  self.save("111");self.save("333")
  self.reconcile([self.entry()]);self.reconcile([self.entry()],61)
  source=self.site/"notices/111/ko/index.html";source.write_text("stale checkout",encoding="utf-8")
  requests=[]
  def request(url,token,body=None,*,stage):
   if stage=="GitHub OIDC token request":return {"value":"jwt"}
   if stage=="D1 archive manifest":return {"documents":{},"index":"","expired":[],"retentionDay":"2026-12-04","withdrawn":{}}
   requests.append(json.loads(body));return {"ok":True}
  with mock.patch.dict("os.environ",{"PUBLIC_BASE_URL":"https://alerts.example.test","ACTIONS_ID_TOKEN_REQUEST_URL":"https://oidc.test","ACTIONS_ID_TOKEN_REQUEST_TOKEN":"test"}),mock.patch.object(publish_archive,"request_json",side_effect=request):publish_archive.main()
  self.assertEqual([row["id"] for row in requests if row["kind"]=="document"],["333"])
  self.assertEqual(requests[-1]["withdrawn"][0]["id"],"111")
  self.assertNotIn('data-notice-id="111"',requests[-1]["html"])

if __name__=="__main__":unittest.main()
