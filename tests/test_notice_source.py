from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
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
  self.probe_patch=mock.patch.object(notice_source,"probe_source",side_effect=self.source_response)
  self.probe=self.probe_patch.start()
 def tearDown(self): self.probe_patch.stop();self.clock.stop();self.patch.stop();self.temp.cleanup()
 def source_response(self,url):
  _,id=process_notice.validate_notice_url(url)
  if id!="333":return notice_source.SourceProbe("removed",evidence="KISA empty notice template")
  text=(self.site/"notices/333/ko/notice.txt").read_text(encoding="utf-8")
  _,body=process_notice.korean_document_parts(text)
  return notice_source.SourceProbe("present",process_notice.NoticeDocument("Spring",body,"2026-12-03",[]),"valid source document")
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
 def test_repost_and_removed_source_are_reflected_in_the_same_periodic_check(self):
  self.save("111");self.save("222",title="CISA",body="CVE-2 other body");self.save("333")
  self.assertEqual(self.reconcile([self.entry()]),["111","222"])
  self.assertEqual(self.meta("111")["replacement_notice_id"],"333")
  self.assertIsNone(self.meta("222")["replacement_notice_id"])
  self.assertFalse((self.site/"notices/111/ko/notice.txt").exists())
  self.assertTrue((self.site/"notices/333/en/notice.txt").exists())
  self.assertEqual([row["notice_id"] for row in process_notice.stored_notice_entries()],["333"])
 def test_same_title_with_different_body_is_never_declared_a_replacement(self):
  self.save("111",body="version 1 / version 2");self.save("333",body="version 3 / version 4")
  self.reconcile([self.entry()]);self.reconcile([self.entry()],61)
  self.assertIsNone(self.meta("111")["replacement_notice_id"])
 def test_one_absence_retires_the_notice_and_reappearance_requires_a_new_generation(self):
  self.save("111");self.save("333")
  original=self.source_response
  self.probe.side_effect=lambda url: notice_source.SourceProbe("unknown",evidence="HTTP 503") if url.endswith("nttId=111") else original(url)
  self.reconcile([self.entry()])
  self.assertFalse((self.site/"notices/111/ko/notice.txt").exists())
  self.probe.side_effect=lambda url: notice_source.SourceProbe("present",process_notice.NoticeDocument("Spring","CVE-1 / version 1 / version 2","2026-12-03",[])) if url.endswith("nttId=111") else original(url)
  self.reconcile([self.entry("111",2665),self.entry()],61)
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
  original=self.source_response
  self.probe.side_effect=lambda url: notice_source.SourceProbe("present",process_notice.NoticeDocument("Spring","CVE-1 / version 1 / version 2","2026-12-03",[])) if url.endswith("nttId=111") else original(url)
  self.reconcile([self.entry("111",2665),self.entry()],122)
  self.assertEqual(self.meta("111")["source_status"],"active")
  self.assertIn("source_hold_at",self.meta("111"))
  self.assertNotIn("source_restored_at",self.meta("111"))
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

 def test_same_id_restored_with_identical_title_date_and_number_is_still_reverified(self):
  self.save("111");self.save("333")
  meta=self.meta("111");meta["source_identity_verified_for"]=notice_source.identity_key(self.entry("111"))
  notice_source.write(self.site/"notices/111/metadata.json",meta)
  self.reconcile([self.entry()]);self.probe.reset_mock()
  original=self.source_response
  self.probe.side_effect=lambda url: notice_source.SourceProbe("present",process_notice.NoticeDocument("Spring","CVE-999 / changed fixed version","2026-12-03",[])) if url.endswith("nttId=111") else original(url)
  self.reconcile([self.entry("111"),self.entry("333",2663)],300)
  self.assertTrue(any(call.args[0].endswith("nttId=111") for call in self.probe.call_args_list))
  meta=self.meta("111")
  self.assertTrue(meta["source_refresh_required"]);self.assertIn("source_hold_at",meta)
  self.assertNotEqual(meta["source_body_sha256"],meta["source_current_body_sha256"])

 def test_reused_number_always_checks_live_body_even_when_title_and_id_look_unchanged(self):
  self.save("111");self.save("333")
  self.probe.side_effect=lambda url: notice_source.SourceProbe("present",process_notice.NoticeDocument("Spring","CVE-999 / version 3 / version 4","2026-12-03",[])) if url.endswith("nttId=333") else notice_source.SourceProbe("removed",evidence="HTTP 404")
  self.reconcile([self.entry()])
  meta=self.meta("333")
  self.assertTrue(meta["source_refresh_required"])
  self.assertNotEqual(meta["source_current_body_sha256"],meta["source_body_sha256"])
  self.assertIsNone(self.meta("111")["replacement_notice_id"])
  self.assertFalse(recover_missing_notices.is_complete("333"))
  self.assertTrue(process_notice.stored_notice_entries()[0]["has_revisions"])
  with self.assertRaises(RuntimeError):publish_archive.document(self.site/"notices/333")

 def test_an_unverified_repost_is_not_restored_or_reused_during_a_source_outage(self):
  self.save("111");self.save("333")
  self.probe.return_value=notice_source.SourceProbe("unknown",evidence="HTTP 429");self.probe.side_effect=None
  self.assertEqual(self.reconcile([self.entry()]),["111"])
  self.assertTrue(self.meta("333")["source_verification_pending"])
  self.assertTrue(self.meta("333")["source_refresh_required"])
  self.assertEqual(self.meta("111")["source_status"],"withdrawn")
  self.assertFalse((self.site/"notices/111/en/notice.txt").exists())

 def test_stable_scans_do_not_refetch_bodies_or_call_translation(self):
  self.save("111");self.save("333");self.reconcile([self.entry()]);self.probe.reset_mock()
  before=(self.site/"notices/333/metadata.json").read_text()
  with mock.patch.object(process_notice,"english_document") as translation:
   self.reconcile([self.entry()],300)
  self.probe.assert_not_called();translation.assert_not_called()
  self.assertEqual(before,(self.site/"notices/333/metadata.json").read_text())

 def test_same_title_date_and_number_body_edit_is_detected_and_recorded_once(self):
  self.save("333")
  revised="CVE-1 / version 1 / version 3\nNew FAQ and affected-version information."
  self.probe.side_effect=None
  self.probe.return_value=notice_source.SourceProbe("present",process_notice.NoticeDocument("Spring",revised,"2026-12-03",[]))
  self.reconcile([self.entry()])
  meta=self.meta("333")
  self.assertTrue(meta["source_refresh_required"])
  self.assertEqual(len(meta["revision_history"]),1)
  event=meta["revision_history"][0]
  self.assertEqual(event["observed_at"],"2026-12-04T00:00:00.000Z")
  self.assertNotEqual(event["before_sha256"],event["after_sha256"])
  self.assertFalse(recover_missing_notices.is_complete("333"))
  self.reconcile([self.entry()],300)
  self.assertEqual(len(self.meta("333")["revision_history"]),1)
  process_notice.write_notice("333",self.entry().url,"Spring","Spring","2026-12-03",
   process_notice.korean_document("Spring",revised),"Title:\nSpring\n\nSummary:\nSummary\n\nBody:\nUpdated English", "test",attachments=[],board_number=2664,board_number_known=True)
  meta=self.meta("333")
  self.assertEqual(len(meta["revision_history"]),1)
  self.assertIn("published_at",meta["revision_history"][0])
  self.assertTrue(recover_missing_notices.is_complete("333"))
  for language in ("ko","en"):
   self.assertIn('class="notice-attachments notice-history"',(self.site/f"notices/333/{language}/index.html").read_text(encoding="utf-8"))
  self.assertEqual(json.loads(publish_archive.document(self.site/"notices/333")[1])["id"],"333")

 def test_unchanged_body_is_rechecked_only_after_the_interval(self):
  self.save("333")
  self.reconcile([self.entry()])
  self.probe.reset_mock()
  self.reconcile([self.entry()],300)
  self.probe.assert_not_called()
  self.reconcile([self.entry()],1800)
  self.probe.assert_called_once()
  self.assertFalse(self.meta("333").get("source_refresh_required",False))
  self.assertEqual(self.meta("333").get("revision_history",[]),[])

 def test_image_only_notice_with_no_body_remains_complete_without_repeat_recovery_or_alerts(self):
  self.save("333",body="")
  self.probe.side_effect=None
  self.probe.return_value=notice_source.SourceProbe("present",process_notice.NoticeDocument("Spring","","2026-12-03",[],["https://www.boho.or.kr/utl/web/imageSrc.do?urlEncrypt=source-image"]))
  self.reconcile([self.entry()]);self.reconcile([self.entry()],1800)
  meta=self.meta("333")
  self.assertFalse(meta.get("source_refresh_required",False))
  self.assertEqual(meta.get("revision_history",[]),[])
  self.assertTrue(recover_missing_notices.is_complete("333"))

 def test_source_recheck_saves_and_restores_original_images_when_body_is_unchanged(self):
  self.save("333")
  folder = self.site / "notices/333"
  original = b"\x89PNG\r\n\x1a\noriginal image"
  filename = sha256(original).hexdigest() + ".png"
  url = "../images/" + filename
  path = folder / "images" / filename
  self.probe.side_effect = None
  self.probe.return_value = notice_source.SourceProbe("present", process_notice.NoticeDocument(
   "Spring", "CVE-1 / version 1 / version 2", "2026-12-03", [], [url], {filename: original}))
  self.reconcile([self.entry()])
  self.assertEqual(path.read_bytes(), original)
  self.assertEqual(self.meta("333")["source_images"], [url])
  self.assertEqual(self.meta("333").get("revision_history", []), [])
  path.unlink()
  self.assertFalse(recover_missing_notices.is_complete("333"))
  self.reconcile([self.entry()], 1800)
  self.assertEqual(path.read_bytes(), original)
  self.assertTrue(recover_missing_notices.is_complete("333"))
  self.assertEqual(self.meta("333").get("revision_history", []), [])

 def test_same_title_image_only_notices_are_not_assumed_to_have_identical_contents(self):
  self.save("111",body="");self.save("333",body="")
  self.probe.side_effect=None
  self.probe.return_value=notice_source.SourceProbe("present",process_notice.NoticeDocument("Spring","","2026-12-03",[],["https://www.boho.or.kr/utl/web/imageSrc.do?urlEncrypt=different-image"]))
  self.reconcile([self.entry()])
  self.assertEqual(self.meta("111")["source_status"],"withdrawn")
  self.assertIsNone(self.meta("111").get("replacement_notice_id"))

 def test_body_check_failure_keeps_a_valid_published_document_available(self):
  self.save("333")
  self.probe.side_effect=None; self.probe.return_value=notice_source.SourceProbe("unknown",evidence="HTTP 429")
  self.reconcile([self.entry()])
  meta=self.meta("333")
  self.assertEqual(meta["source_status"],"active")
  self.assertFalse(meta.get("source_refresh_required",False))
  self.assertEqual(meta["source_body_check_error"],"HTTP 429")
  self.assertTrue(recover_missing_notices.is_complete("333"))


 def test_attachment_list_change_updates_the_footer_without_a_body_revision(self):
  self.save("333")
  self.probe.side_effect=None
  self.probe.return_value=notice_source.SourceProbe("present",process_notice.NoticeDocument("Spring","CVE-1 / version 1 / version 2","2026-12-03",["Updated guide.pdf"]))
  self.reconcile([self.entry()])
  meta=self.meta("333")
  self.assertFalse(meta.get("source_refresh_required",False))
  self.assertEqual(meta["attachments"],["Updated guide.pdf"])
  self.assertFalse(meta["revision_history"][0]["notify_eligible"])
  self.assertFalse(process_notice.notice_revisions.body_revision(meta["revision_history"][0]))
  self.assertFalse(process_notice.stored_notice_entries()[0]["has_revisions"])
  self.assertNotIn('notice-history',(self.site/"notices/333/ko/index.html").read_text(encoding="utf-8"))
  self.assertNotIn('notice-list__revision',process_notice.render_notice_index(process_notice.stored_notice_entries()))

 def test_stable_checks_share_a_bounded_budget_and_rotate_through_saved_documents(self):
  rows=[]
  for i in range(25):
   id=str(1000+i);self.save(id,number=2600+i);rows.append(self.entry(id,2600+i))
  self.probe.side_effect=lambda url:notice_source.SourceProbe("present",process_notice.NoticeDocument("Spring","CVE-1 / version 1 / version 2","2026-12-03",[]))
  self.reconcile(rows)
  self.assertEqual(self.probe.call_count,20)
  self.probe.reset_mock();self.reconcile(rows,300)
  self.assertEqual(self.probe.call_count,5)
  self.assertTrue(all(self.meta(row.notice_id).get("source_body_checked_at") for row in rows))

 def test_daily_check_covers_old_documents_outside_the_recent_board_range(self):
  self.save("333");self.save("444",published="2026-11-01",number=2600)
  self.probe.side_effect=lambda url:notice_source.SourceProbe("present",process_notice.NoticeDocument("Spring","Updated old notice with affected-version information","2026-11-01",[])) if url.endswith("nttId=444") else self.source_response(url)
  self.reconcile([self.entry()])
  self.assertFalse(any(call.args[0].endswith("nttId=444") for call in self.probe.call_args_list))
  self.probe.reset_mock()
  notice_source.reconcile([self.entry()], date(2026,11,28), date(2026,12,4), now=self.now, archive_only=True)
  self.probe.assert_called_once_with(self.entry("444",2600).url)
  self.assertTrue(self.meta("444")["source_refresh_required"])
  self.assertNotEqual(self.meta("444").get("source_status"),"withdrawn")
  self.assertEqual(len(self.meta("444")["revision_history"]),1)
  self.assertFalse(self.meta("444")["revision_history"][0]["notify_eligible"])

 def test_an_edited_old_document_stays_in_the_daily_recovery_queue(self):
  self.save("333");self.save("444",published="2026-11-01",number=2600)
  old = self.entry("444",2600,published=date(2026,11,1))
  self.probe.side_effect=lambda url:notice_source.SourceProbe("present",process_notice.NoticeDocument("Spring","Updated old notice with affected-version information","2026-11-01",[])) if url.endswith("nttId=444") else self.source_response(url)
  with (mock.patch.object(notice_catalog,"official_notices",return_value=[self.entry(),old]),
        mock.patch.object(notice_catalog,"fetch_page",return_value=[self.entry()]),
        mock.patch.object(recover_missing_notices,"recent_notices",return_value=[old.request()]),
        mock.patch.object(recover_missing_notices.recovery_queue,"QUEUE_PATH",Path(self.temp.name)/"queue.json")):
   self.assertEqual(recover_missing_notices.reconcile(False,archive_only=True),[old.request()])
   requests=recover_missing_notices.reconcile(False,rss_only=True)
   self.assertNotIn("444",[item[0] for item in requests])
   self.assertEqual(recover_missing_notices.recovery_queue.load_queue(),[old.request()])
   with mock.patch.object(recover_missing_notices.subprocess,"run") as translate:
    recover_missing_notices.main(queued_only=True)
    translate.assert_not_called()
   self.assertIn("444",[entry["notice_id"] for entry in process_notice.stored_notice_entries()])
  process_notice.write_notice(
   "444",old.url,"Spring","Spring","2026-11-01",
   process_notice.korean_document("Spring","Updated old notice with affected-version information"),
   "Title:\nSpring\n\nSummary:\nEnglish summary\n\nBody:\nUpdated English body","test",attachments=[])
  directory = self.site / "notices/444"
  published = json.loads(publish_archive.document(directory)[1])
  self.assertFalse(published["revision"]["notify"])
  self.assertIn("Updated old notice",published["koText"])
  self.assertIn("Updated English body",published["enText"])
  self.assertIn("notice-history",published["koHtml"])
  self.assertIn("notice-history",published["enHtml"])
  # Even a legacy notification flag cannot override archive-only publication.
  metadata = self.meta("444")
  metadata["revision_history"][0]["notify_eligible"] = True
  notice_source.write(directory / "metadata.json",metadata)
  with mock.patch.object(process_notice.notice_revisions,"same_day_revision",return_value=True):
   self.assertFalse(json.loads(publish_archive.document(directory)[1])["revision"]["notify"])

 def test_daily_archive_checks_more_than_the_recent_limit_and_skips_same_day_rechecks(self):
  rows = [self.entry()]
  self.save("333")
  for index in range(25):
   notice_id = str(1000+index)
   self.save(notice_id,published="2026-11-01",number=2600+index)
   rows.append(self.entry(notice_id,2600+index,published=date(2026,11,1)))
  self.probe.side_effect = None
  self.probe.return_value = notice_source.SourceProbe("present",process_notice.NoticeDocument(
   "Spring","CVE-1 / version 1 / version 2","2026-11-01",[]))
  notice_source.reconcile(rows,date(2026,11,1),date(2026,12,4),now=self.now,archive_only=True)
  self.assertEqual(self.probe.call_count,25)
  self.assertTrue(all(not call.args[0].endswith("nttId=333") for call in self.probe.call_args_list))
  self.probe.reset_mock()
  notice_source.reconcile(rows,date(2026,11,1),date(2026,12,4),
                          now=self.now+timedelta(hours=1),archive_only=True)
  self.probe.assert_not_called()

 def test_repost_verification_takes_priority_over_regular_body_checks(self):
  rows=[]
  for i in range(21):
   id=str(1000+i);self.save(id,number=2600+i);rows.append(self.entry(id,2600+i))
  rows[-1]=self.entry("1020",2620,"Revised title")
  self.probe.side_effect=lambda url:notice_source.SourceProbe("present",process_notice.NoticeDocument("Revised title" if url.endswith("nttId=1020") else "Spring","CVE-1 / version 1 / version 2","2026-12-03",[]))
  self.reconcile(rows)
  self.assertEqual(self.probe.call_count,20)
  self.assertTrue(any(call.args[0].endswith("nttId=1020") for call in self.probe.call_args_list))
  self.assertTrue(self.meta("1020")["source_refresh_required"])

 def test_repost_probe_budget_holds_unverified_active_records(self):
  rows=[]
  for index in range(25):
   id=str(1000+index);self.save(id,number=2600+index)
   rows.append(self.entry(id,2600+index,"Changed title"))
  self.probe.side_effect=None
  self.probe.return_value=notice_source.SourceProbe("present",process_notice.NoticeDocument("Changed title","new source body with revised versions","2026-12-03",[]))
  self.assertEqual(self.reconcile(rows),[])
  self.assertEqual(self.probe.call_count,notice_source.MAX_SOURCE_PROBES)
  self.assertEqual(sum(bool(self.meta(str(1000+i)).get("source_verification_pending")) for i in range(25)),5)

 def test_one_absence_removes_without_requiring_the_detail_page(self):
  self.save("111");self.save("333")
  self.probe.side_effect=None;self.probe.return_value=notice_source.SourceProbe("unknown",evidence="HTTP 503")
  self.assertEqual(self.reconcile([self.entry()]),["111"])
  self.assertFalse(any(call.args[0].endswith("nttId=111") for call in self.probe.call_args_list))
  self.assertEqual(self.meta("111")["source_status"],"withdrawn")

 def test_a_mismatched_board_title_prevents_generation_before_translation(self):
  self.save("333");meta=self.meta("333");meta["source_expected_title"]="Verified board title"
  notice_source.write(self.site/"notices/333/metadata.json",meta)
  with mock.patch.dict("os.environ",{"NOTICE_URL":self.entry().url,"NOTICE_TITLE":"RSS title"}),mock.patch.object(process_notice,"fetch_notice",return_value=process_notice.NoticeDocument("Different title","valid sufficiently long body","2026-12-03",[])),mock.patch.object(process_notice,"english_document") as translation:
   with self.assertRaisesRegex(RuntimeError,"title changed"):process_notice.main()
   translation.assert_not_called()

 def test_refresh_hold_is_cleared_only_after_writing_both_languages(self):
  self.save("333",title="Old title");self.reconcile([self.entry()])
  hold=self.meta("333")["source_hold_at"]
  process_notice.write_notice("333",self.entry().url,"Spring","Spring","2026-12-03",process_notice.korean_document("Spring","CVE-1 / version 1 / version 2"),"Title:\nSpring\nSummary:\nEnglish summary\nBody:\nValid English body", "test",attachments=[],board_number=2664,board_number_known=True)
  meta=self.meta("333")
  self.assertFalse(meta["source_refresh_required"])
  self.assertNotIn("source_hold_at",meta)
  self.assertGreater(datetime.fromisoformat(meta["source_restored_at"].replace("Z","+00:00")),datetime.fromisoformat(hold.replace("Z","+00:00")))
  self.assertTrue(recover_missing_notices.is_complete("333"))

 def test_an_unknown_html_error_is_not_a_deletion_but_kisa_empty_template_is(self):
  self.probe_patch.stop()
  response=mock.MagicMock();response.__enter__.return_value=response;response.geturl.return_value=self.entry().url
  with mock.patch.object(notice_source.urllib.request,"urlopen",return_value=response):
   response.read.return_value=b'<html>upstream unavailable</html>'
   self.assertEqual(notice_source.probe_source(self.entry().url).state,"unknown")
   response.read.return_value=b'<section id="View"><input name="nttId" value="0"></section>'
   self.assertEqual(notice_source.probe_source(self.entry().url).state,"removed")
  self.probe_patch.start()

 def test_generator_rejects_a_different_html_notice_id(self):
  response=mock.MagicMock();response.__enter__.return_value=response;response.geturl.return_value=self.entry().url
  response.read.return_value=b'<section id="View"><input name="nttId" value="444"></section>'
  with mock.patch.object(process_notice.urllib.request,"urlopen",return_value=response):
   with self.assertRaisesRegex(RuntimeError,"identity"):process_notice.fetch_notice(self.entry().url)

 def test_pending_source_list_verification_cannot_clear_a_refresh_hold(self):
  self.save("333");meta=self.meta("333");meta.update(source_status="missing",source_refresh_required=True,source_hold_at="2026-12-04T00:00:00Z")
  notice_source.write(self.site/"notices/333/metadata.json",meta)
  with mock.patch.dict("os.environ",{"NOTICE_URL":self.entry().url,"NOTICE_TITLE":"Spring"}),mock.patch.object(process_notice,"fetch_notice") as fetch:
   with self.assertRaisesRegex(RuntimeError,"source-list verification"):process_notice.main()
   fetch.assert_not_called()

 def test_old_pinned_rows_do_not_create_new_recovery_requests(self):
  self.save("333")
  pinned=self.entry("222",None,"Old pinned notice",date(2026,1,1))
  with mock.patch.object(notice_catalog,"fetch_page",return_value=[pinned,self.entry()]),mock.patch.object(recover_missing_notices,"recent_notices",return_value=[]),mock.patch.object(recover_missing_notices.recovery_queue,"QUEUE_PATH",Path(self.temp.name)/"queue.json"):
   self.assertEqual(recover_missing_notices.reconcile(False,rss_only=True),[])
   self.assertEqual(recover_missing_notices.recovery_queue.load_queue(),[])

 def test_http_429_and_503_are_deferred_but_404_is_removed(self):
  self.probe_patch.stop()
  import urllib.error
  for code,state in ((429,"unknown"),(503,"unknown"),(403,"unknown"),(404,"removed"),(410,"removed")):
   with mock.patch.object(notice_source.urllib.request,"urlopen",side_effect=urllib.error.HTTPError(self.entry().url,code,"test",{},None)):
    self.assertEqual(notice_source.probe_source(self.entry().url).state,state)
  self.probe_patch.start()

if __name__=="__main__":unittest.main()
