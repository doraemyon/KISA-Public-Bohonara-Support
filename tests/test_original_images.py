from __future__ import annotations
from pathlib import Path
import json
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
    def test_image_only_parser_keeps_original_urls_without_reading_pixels(self):
        with mock.patch.object(process_notice.urllib.request,"urlopen",side_effect=AssertionError("Image data must not be fetched")):
            notice=process_notice.parse_notice_document(HTML)
        self.assertEqual(notice.source_images,[IMAGE,IMAGE+"2"])
        self.assertIn("이미지로 게시된 공지",notice.body)
        self.assertIn(IMAGE,notice.body)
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
            self.assertNotIn('id="notice-text"',page)
            self.assertNotIn('id="copy-all"',page)
            self.assertNotIn('download=',page)
            self.assertNotIn('<figcaption>',page)
        self.assertIn("original Korean images",image_notice.image_body([IMAGE],"en"))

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
