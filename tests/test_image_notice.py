from __future__ import annotations
from pathlib import Path
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import image_notice
import process_notice
import publish_archive

IMAGE = "https://www.boho.or.kr/utl/web/imageSrc.do?urlEncrypt=example-image"
TEXT = "□ 보안점검 권고\no 관리자 계정에 다중인증을 적용하고 외부 노출 API의 인증과 권한을 점검하세요."
HTML = f'<section id="View"><div class="b_title"><h2>보안점검 권고</h2><span>2026-12-14</span></div><div class="content_html"><img src="{IMAGE}" alt="01"><img src="{IMAGE}2" alt="02"></div></section>'


class ImageNoticeTests(unittest.TestCase):
    def test_image_only_body_is_resolved_in_order_without_treating_alt_labels_as_text(self):
        notice = process_notice.parse_notice_document(HTML)
        self.assertEqual(notice.body, "")
        self.assertEqual(notice.source_images, [IMAGE,IMAGE+"2"])
        with mock.patch.object(image_notice,"extract",return_value=(TEXT,"gemini-image-ocr")) as extract:
            resolved = process_notice.resolve_image_document(notice,"333")
        self.assertEqual(resolved.body,TEXT)
        self.assertEqual(resolved.ocr_provider,"gemini-image-ocr")
        extract.assert_called_once_with("333",[IMAGE,IMAGE+"2"],"",allow_ocr=True)

    def test_external_urls_credentials_redirect_targets_and_unsupported_paths_are_rejected(self):
        for url in ["https://attacker.example/utl/web/imageSrc.do?urlEncrypt=x", "http://www.boho.or.kr/utl/web/imageSrc.do?urlEncrypt=x",
                    "https://user@www.boho.or.kr/utl/web/imageSrc.do?urlEncrypt=x", "https://www.boho.or.kr/admin?urlEncrypt=x",
                    IMAGE+"&redirect=https://attacker.example", IMAGE+"#fragment", IMAGE+"&urlEncrypt=duplicate"]:
            self.assertIsNone(image_notice.image_url(url))
        with self.assertRaisesRegex(RuntimeError,"empty"):
            process_notice.parse_notice_document(HTML.replace(IMAGE,"https://attacker.example/image.png"))

    def test_normal_html_notices_do_not_invoke_ocr_for_a_decorative_image(self):
        document=HTML.replace('<img src=', '<p>'+TEXT+'</p><img src=',1)
        notice=process_notice.parse_notice_document(document)
        self.assertEqual(notice.source_images,[])
        with mock.patch.object(image_notice,"extract") as extract:
            self.assertEqual(process_notice.resolve_image_document(notice,"333"),notice)
        extract.assert_not_called()

    def test_validated_text_is_reused_without_model_calls_and_changed_image_bytes_invalidate_it(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(image_notice,"CACHE_ROOT",Path(temp)), \
             mock.patch.object(image_notice,"download",return_value=("image/png",b"original")) as download, \
             mock.patch.object(image_notice,"gemini_pages",return_value=[TEXT]) as gemini, \
             mock.patch.object(image_notice,"cpu_pages") as cpu, \
             mock.patch.dict(os.environ,{"GEMINI_API_KEY":"test-only-key"}):
            self.assertEqual(image_notice.extract("333",[IMAGE],"")[0],TEXT)
            self.assertEqual(image_notice.extract("333",[IMAGE],"",allow_ocr=False)[0],TEXT)
            gemini.assert_called_once();cpu.assert_not_called()
            download.return_value=("image/png",b"replacement")
            with self.assertRaises(image_notice.ImageTextPending):
                image_notice.extract("333",[IMAGE],"",allow_ocr=False)
            self.assertEqual(gemini.call_count,1)
            self.assertNotIn("test-only-key",(Path(temp)/"333.json").read_text(encoding="utf-8"))

    def test_invalid_ocr_never_enters_the_cache_or_creates_a_partial_document(self):
        for pages in [[],[{"text":"01"}],[{"text":"English text without source Korean"}]]:
            with self.assertRaises(RuntimeError):image_notice.validate_pages(pages,1)
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(image_notice,"CACHE_ROOT",Path(temp)), \
             mock.patch.object(image_notice,"download",return_value=("image/png",b"original")), \
             mock.patch.object(image_notice,"gemini_pages",side_effect=RuntimeError("unavailable")), \
             mock.patch.object(image_notice,"cpu_pages",side_effect=RuntimeError("low quality")), \
             mock.patch.dict(os.environ,{"GEMINI_API_KEY":"test-only-key"}):
            with self.assertRaisesRegex(RuntimeError,"low quality"):
                image_notice.extract("333",[IMAGE],"")
            self.assertEqual(list(Path(temp).glob("*.json")),[])

    def test_original_image_links_are_outside_the_copyable_document_and_invalid_links_are_omitted(self):
        page=process_notice.render_page("ko","보안점검 권고",TEXT,"https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=333",source_images=[IMAGE,"javascript:alert(1)"])
        self.assertIn('id="notice-images-title"',page)
        self.assertIn(IMAGE,page)
        self.assertNotIn('javascript:',page)
        self.assertGreater(page.index('id="notice-images-title"'),page.index('id="notice-text"'))

    def test_silent_document_recovery_cannot_create_revision_notifications(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"333"
            for language in ("ko","en"):
                folder=root/language;folder.mkdir(parents=True)
                (folder/"index.html").write_text("<html>complete</html>",encoding="utf-8")
                (folder/"notice.txt").write_text("complete text",encoding="utf-8")
            metadata={"notice_id":"333","title":"Example","translation_status":"complete","revision_history":[{
                "observed_at":"2026-12-14T00:00:00Z","published_at":"2026-12-14T00:00:01Z","after_sha256":"c"*64,
                "before_body_sha256":"a"*64,"after_body_sha256":"b"*64,"notify_eligible":True}]}
            (root/"metadata.json").write_text(json.dumps(metadata),encoding="utf-8")
            with mock.patch.dict(os.environ,{"NOTICE_SILENT":"true"}):
                self.assertFalse(json.loads(publish_archive.document(root)[1])["revision"]["notify"])

    def test_image_text_cache_follows_parent_retention(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(image_notice,"CACHE_ROOT",Path(temp)/"cache"):
            image_notice.CACHE_ROOT.mkdir()
            cache=image_notice.CACHE_ROOT/"333.json"
            cache.write_text('{"source":"old public image text"}',encoding="utf-8")
            process_notice.notice_retention.retire(Path(temp)/"site","333",{"notice_id":"333","published_date":"2025-01-01"})
            self.assertFalse(cache.exists())
            with self.assertRaises(ValueError):image_notice.remove_cache("../outside")

