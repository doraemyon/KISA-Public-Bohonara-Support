from __future__ import annotations
from pathlib import Path
import json
import base64
from hashlib import sha256
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import image_notice
import process_notice

IMAGE = "https://www.boho.or.kr/utl/web/imageSrc.do?urlEncrypt=source-image"
HTML = f'<section id="View"><div class="b_title"><h2>기업 보안점검 권고</h2><span>2026-12-14</span></div><div class="content_html"><img src="{IMAGE}" alt="01"><img src="{IMAGE}2" alt="02"></div></section>'


class OriginalImageNoticeTests(unittest.TestCase):
    def test_inline_rasters_remain_identical_and_do_not_inflate_bilingual_documents(self):
        raw = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a7r8AAAAASUVORK5CYII=")
        uri = "data:image/png;base64," + base64.b64encode(raw).decode()
        notice = process_notice.parse_notice_document(HTML.replace(IMAGE,uri).replace(uri+"2",uri))
        filename = sha256(raw).hexdigest()+".png"
        self.assertEqual(notice.embedded_images,{filename:raw})
        self.assertEqual(notice.source_images,["../images/"+filename])
        self.assertEqual(notice.body,"")
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(process_notice,"SITE_ROOT",Path(temp)/"site"):
            korean = process_notice.korean_document(notice.title,"")
            english = "Title:\nSecurity Check Advisory\n\nSummary:\nAn advisory.\n"
            process_notice.write_notice("333","https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=333",
                notice.title,"Security Check Advisory",notice.published_date,korean,english,"original-images",
                attachments=[],source_images=notice.source_images,embedded_images=notice.embedded_images)
            folder=process_notice.SITE_ROOT/"notices/333"
            self.assertEqual((folder/"images"/filename).read_bytes(),raw)
            for language in ("ko","en"):
                page=(folder/language/"index.html").read_text(encoding="utf-8")
                self.assertIn("../images/"+filename,page)
                self.assertNotIn("base64,",page)
                self.assertNotIn("본문 없음",(folder/language/"notice.txt").read_text(encoding="utf-8"))

    def test_inline_image_validation_rejects_svg_mismatched_types_and_corrupt_base64(self):
        for source in ["data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=", "data:image/png;base64,SGVsbG8=",
                       "data:image/png;base64,!!!", "data:image/png;base64,"+"A"*1_700_000]:
            self.assertIsNone(image_notice.embedded_image(source))

    def test_image_only_parser_keeps_original_urls_without_reading_pixels(self):
        with mock.patch.object(process_notice.urllib.request,"urlopen",side_effect=AssertionError("Image data must not be fetched")):
            notice=process_notice.parse_notice_document(HTML)
        self.assertEqual(notice.source_images,[IMAGE,IMAGE+"2"])
        self.assertEqual(notice.body,"")
        self.assertNotIn("01\n",notice.body)

    def test_only_official_image_paths_are_embedded(self):
        for value in ["javascript:alert(1)","https://attacker.example/utl/web/imageSrc.do?urlEncrypt=x",
                      "http://www.boho.or.kr/utl/web/imageSrc.do?urlEncrypt=x",IMAGE+"&redirect=external"]:
            self.assertIsNone(image_notice.image_url(value))
        page=process_notice.render_page("ko","Example", "body","https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=333",source_images=[IMAGE,"javascript:alert(1)"])
        self.assertIn(f'<img src="{IMAGE}"',page)
        self.assertNotIn("javascript:",page)

    def test_image_source_is_identical_on_both_language_pages(self):
        for language in ("ko","en"):
            page=process_notice.render_page(language,"Example","body","https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=333",source_images=[IMAGE,IMAGE+"2"])
            self.assertEqual(page.count('<img src="https://www.boho.or.kr/utl/web/imageSrc.do'),2)
            self.assertIn('referrerpolicy="no-referrer"',page)
            self.assertIn('id="notice-text"',page)
            self.assertIn('id="copy-all"',page)
            self.assertNotIn('<figcaption>',page)

    def test_empty_body_is_a_separate_centered_note_and_copy_includes_title_and_summary_only(self):
        text=process_notice.korean_document("기업 보안점검 권고","")
        self.assertEqual(process_notice.korean_document_parts(text),("기업 보안점검 권고",""))
        page=process_notice.render_page("ko","기업 보안점검 권고",text,"https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=333",source_images=[IMAGE])
        parser=process_notice.DocumentParser();parser.feed(page)
        copy=next(n for n in process_notice.walk(parser.root) if n.attrs.get("id")=="notice-text")
        lines=[process_notice.plain_inline(n) for n in process_notice.walk(copy) if process_notice.has_class(n,"line-content")]
        self.assertEqual("\n".join(lines),text.rstrip())
        self.assertNotIn("본문", "\n".join(lines))
        self.assertNotIn(IMAGE,"\n".join(lines))
        self.assertIn('&lt;본문 없음&gt;',page)
        self.assertGreater(page.index('class="notice-body-empty"'),page.index('id="notice-text"'))
        self.assertIn('id="copy-all"',page)

    def test_mixed_notices_keep_real_text_and_images_without_reading_image_contents(self):
        mixed=HTML.replace('<img src=', '<p>□ 정보 공유</p><p>보안점검 결과를 안내드립니다.</p><img src=',1)
        notice=process_notice.parse_notice_document(mixed)
        self.assertIn('보안점검 결과',notice.body)
        self.assertEqual(len(notice.source_images),2)
        page=process_notice.render_page("ko",notice.title,process_notice.korean_document(notice.title,notice.body),"https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=333",source_images=notice.source_images)
        self.assertIn('보안점검 결과',page)
        self.assertNotIn('notice-body-empty',page)
        self.assertEqual(page.count('<img src="https://www.boho.or.kr/utl/web/imageSrc.do'),2)

    def test_replaces_previously_transcribed_content_without_model_calls_or_revision_notifications(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(process_notice,"SITE_ROOT",Path(temp)/"site"):
            directory=process_notice.SITE_ROOT/"notices/333"
            for language in ("ko","en"):
                folder=directory/language;folder.mkdir(parents=True)
                (folder/"notice.txt").write_text("Old transcribed image text",encoding="utf-8")
            metadata={"notice_id":"333","title":"기업 보안점검 권고","english_title":"Enterprise Security Check Advisory",
                      "source_url":"https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=333","published_date":"2026-12-14",
                      "source_body_format":"image-ocr","source_ocr_provider":"old-transcriber","source_observed_content_sha256":"a"*64,
                      "source_revision_baseline_version":1,"source_revision_baseline_repository":"example/project",
                      "source_revision_baseline_at":"2026-12-14T00:00:00Z","source_revision_baseline_sha256":"a"*64,
                      "board_number":1,"revision_history":[]}
            (directory/"metadata.json").write_text(json.dumps(metadata),encoding="utf-8")
            with mock.patch.dict("os.environ",{"NOTICE_URL":metadata["source_url"],"NOTICE_TITLE":metadata["title"],"GITHUB_REPOSITORY":"example/project","GITHUB_OUTPUT":""}), \
                 mock.patch.object(process_notice,"fetch_notice",return_value=process_notice.parse_notice_document(HTML)), \
                 mock.patch.object(process_notice,"english_document",side_effect=AssertionError("No image translation")), \
                 mock.patch.object(process_notice,"translate_with_gemini",side_effect=AssertionError("No image model calls")):
                process_notice.main()
            saved=json.loads((directory/"metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["source_body_format"],"original-images")
            self.assertNotIn("source_ocr_provider",saved)
            self.assertEqual(saved["revision_history"],[])
            for language in ("ko","en"):
                self.assertNotIn("Old transcribed",(directory/language/"notice.txt").read_text(encoding="utf-8"))
                self.assertIn(f'<img src="{IMAGE}"',(directory/language/"index.html").read_text(encoding="utf-8"))
