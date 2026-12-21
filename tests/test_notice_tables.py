"""Exercise exports with synthetic records only. No KISA requests or bot calls."""
import base64
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
from zipfile import ZipFile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import notice_tables as nt
import notice_retention
import process_notice as pn
import publish_archive


def table(count, header="th"):
    label = ["제품명", "취약점", "영향받는 버전", "해결 버전"]
    heading = "".join(f"<{header}>{name}</{header}>" for name in label)
    rows = [f"<tr>{heading}</tr>", "<tr><td>&nbsp;</td></tr>"]
    for i in range(count):
        product = '<td rowspan="2">제품 A / B &amp; C</td>' if i == 0 else "" if i == 1 else f"<td>제품 {i}</td>"
        rows.append(f"<tr>{product}<td>CVE-2026-12345</td><td>001.02</td><td>1.10</td></tr>")
    return "<table>" + "".join(rows) + "</table>"


def parse(content, published=nt.START_DATE):
    return pn.parse_notice_document(
        f'<section id="View"><div class="b_title"><h2>테스트 제품 보안 업데이트 권고</h2>'
        f'<span>{published}</span></div><div class="content_html">{content}</div></section>')


def write(site, document):
    en_body = document.body
    for a, b in [("제품명", "Product name"), ("제품", "Product"), ("취약점", "CVE"),
                 ("영향받는 버전", "Affected version"), ("해결 버전", "Fixed version")]:
        en_body = en_body.replace(a, b)
    with patch.object(pn, "SITE_ROOT", site):
        pn.write_notice("99999", "https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=99999",
                        document.title, "Test product advisory", document.published_date,
                        pn.korean_document(document.title, document.body),
                        "Title:\nTest product advisory\n\nSummary:\nTest\n\nBody:\n" + en_body + "\n",
                        "test", attachments=[], tables=document.tables)
    return site / "notices/99999"


def unpack(page):
    def data(key):
        return base64.b64decode(re.search(f'<template data-{key}>([^<]+)</template>', page)[1], validate=True)
    return data("xlsx"), zlib.decompress(data("xml")).decode("utf-8")


class NoticeTableTests(unittest.TestCase):
    def test_attachment_ranges_only_cover_complete_exported_tables_in_each_language(self):
        doc = parse("<p>□ 영향을 받는 제품 및 해결 방안</p>" + table(30) +
                    "<p>※ [1] / [2]</p>" + table(3) + "<p>□ 기타 제품</p>" + table(31) +
                    "<p>□ 참고사이트</p><p>[1] https://example.com/</p>")
        with tempfile.TemporaryDirectory() as tmp:
            path = write(Path(tmp), doc)
            for lang in ("ko", "en"):
                page = (path / lang / "index.html").read_text("utf-8")
                lines = (path / lang / "notice.txt").read_text("utf-8").splitlines()
                label = "첨부파일 사용" if lang == "ko" else "Use attachment"
                self.assertIn(f'{label}<span aria-hidden="true"></span>', page)
                ranges = json.loads(re.search(r'data-attachment-mode="([^"]+)"', page)[1])
                self.assertEqual(len(ranges), 2)
                for (start, end), size in zip(ranges, [30, 31]):
                    self.assertTrue(lines[start].startswith("제품명 / " if lang == "ko" else "Product name / "))
                    self.assertEqual(sum("CVE-2026-" in line for line in lines[start:end]), size)
                    self.assertTrue(lines[end - 1].endswith("001.02 / 1.10"))
                for start, end in reversed(ranges):
                    del lines[start:end]
                self.assertEqual(sum("CVE-2026-" in line for line in lines), 3)
                self.assertIn("※ [1] / [2]", lines)
                self.assertIn("[1] https://example.com/", lines)

    def test_adjacent_tables_share_one_reference_and_unknown_text_is_never_removed(self):
        doc = parse(table(30) + table(31))
        ko = pn.korean_document(doc.title, doc.body)
        self.assertEqual(len(nt.table_ranges(ko, doc.tables)), 1)
        unexpected = ko.replace("제품 7 / ", "설명을 보존해야 합니다.\n제품 7 / ")
        self.assertEqual(nt.table_ranges(unexpected, doc.tables), [])

    def test_thin_grid_and_thick_perimeter_in_both_excel_formats(self):
        rows = parse(table(30)).tables[0]
        narrow = {"headers": 1, "rows": [row[:1] for row in rows["rows"]]}
        binary, xml = nt.workbooks([rows, narrow])
        legacy = ET.fromstring(xml)
        ss = "{" + nt.XMLSS + "}"
        legacy_styles = {s.get(ss + "ID"): s for s in legacy.findall("./{*}Styles/{*}Style")}
        with ZipFile(BytesIO(binary)) as archive:
            styles = ET.fromstring(archive.read("xl/styles.xml"))
            borders = styles.find("{*}borders")
            formats = styles.find("{*}cellXfs")
            for sheet_no, sheet in enumerate(legacy.findall("{*}Worksheet"), 1):
                modern = ET.fromstring(archive.read(f"xl/worksheets/sheet{sheet_no}.xml"))
                data = modern.findall(".//{*}row")[1:]
                xml_rows = sheet.findall(".//{*}Row")[1:]
                for r, row in enumerate(data):
                    for c, cell in enumerate(row):
                        xf = formats[int(cell.get("s"))]
                        border = borders[int(xf.get("borderId"))]
                        style = legacy_styles[xml_rows[r][c].get(ss + "StyleID")]
                        weights = {b.get(ss + "Position").lower(): b.get(ss + "Weight")
                                   for b in style.findall(".//{*}Border")}
                        edges = {"left": c == 0, "top": r == 0, "right": c == len(row) - 1, "bottom": r == len(data) - 1}
                        for side, outer in edges.items():
                            self.assertEqual(border.find("{*}" + side).get("style"), "thick" if outer else "thin")
                            self.assertEqual(weights[side], "3" if outer else "1")

    def test_threshold_per_table_not_cve_count_and_no_history(self):
        self.assertFalse(parse(table(29) + table(29)).tables)
        self.assertFalse(parse(table(33), "2026-12-19").tables)
        self.assertFalse(parse("<p>A / B / C</p>" * 80).tables)
        self.assertEqual(len(parse(table(30, "td") + table(31) + table(1)).tables), 2)
        self.assertFalse(parse(table(29, "td")).tables)
        no_header = "<table>" + "<tr><td>01</td><td>01.10</td></tr>" * 30 + "</table>"
        self.assertEqual(nt.grid(parse(no_header).tables[0])[1], ["01", "01.10"])

    def test_native_cells_and_spans(self):
        rows = nt.grid(parse(table(30)).tables[0])
        self.assertEqual(len(rows), 31)
        self.assertEqual(rows[1], ["제품 A / B & C", "CVE-2026-12345", "001.02", "1.10"])
        self.assertEqual(rows[2], rows[1])
        header = ('<thead><tr><th rowspan="2">Product</th><th colspan="2">Versions</th></tr>'
                  '<tr><th>From</th><th>To</th></tr></thead>')
        data = '<tr><td>App</td><td>01</td><td>02</td></tr>'
        sheet = nt.grid(parse("<table>" + header + data * 30 + "</table>").tables[0])
        self.assertEqual(sheet[0], ["Product", "Versions · From", "Versions · To"])

    def test_english_preserves_blank_cells_and_single_cell_rows(self):
        header = "<tr><th>제품명</th><th>영향받는 버전</th><th>해결 버전</th></tr>"
        pair = ("<tr><td rowspan='2'>제품 A / B</td><td rowspan='2'>001</td><td>제품 2</td></tr>"
                "<tr><td>제품 3</td></tr>")
        blank = "<tr><td>제품 4</td><td></td><td>제품 5</td></tr>"
        with tempfile.TemporaryDirectory() as tmp:
            doc = parse("<table>" + header + pair * 15 + blank + "</table>")
            path = write(Path(tmp), doc)
            page = (path / "en/index.html").read_text("utf-8")
            _, xml = unpack(page)
            rows = ET.fromstring(xml).findall(".//{*}Row")
            def cells(row):
                return [v.text or "" for v in row.findall(".//{*}Data")]
            self.assertEqual(cells(rows[1]), ["Product name", "Affected version", "Fixed version"])
            self.assertEqual(cells(rows[3]), ["Product A / B", "001", "Product 3"])
            self.assertEqual(cells(rows[-1]), ["Product 4", "", "Product 5"])

    def test_paragraph_wrapping_does_not_shift_english_table(self):
        translations = nt.translated_rows(
            "\n\n본문:\n앞 문단\n제품명 / 버전\n제품 가 / 1\n2 이상\n제품 나 / 3",
            "\n\nBody:\nIntroductory\nparagraph\nProduct / Version\nA / 1\n2 or later\nB / 3",
        )
        self.assertEqual(nt.translate_cells(["2 이상"], translations), ["2 or later"])
        self.assertEqual(nt.translate_cells(["제품 나", "3"], translations), ["B", "3"])

    def test_invalid_english_mapping_is_never_replaced_by_korean(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(Path(tmp), parse(table(30)))
            metadata = json.loads((path / "metadata.json").read_text("utf-8"))
            english = path / "en/notice.txt"
            english.write_text(english.read_text("utf-8").replace(" / ", " | "), "utf-8")
            with patch.object(sys, "stderr") as warnings:
                panels = nt.panels(path, metadata, pn.safe_text_filename)
            self.assertIn("ko", panels)
            self.assertNotIn("en", panels)
            self.assertIn("English table export unavailable", str(warnings.write.call_args_list))

    def test_only_new_notices_opt_in_and_later_revisions_can_cross_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp)
            path = write(site, parse(table(29)))
            self.assertNotIn("data-xlsx", (path / "ko/index.html").read_text("utf-8"))
            self.assertNotIn("data-attachment-mode", (path / "ko/index.html").read_text("utf-8"))
            write(site, parse(table(30)))
            self.assertIn("data-xlsx", (path / "ko/index.html").read_text("utf-8"))
            write(site, parse(table(29)))
            self.assertNotIn("data-xlsx", (path / "ko/index.html").read_text("utf-8"))
            meta = notice_retention.metadata_for(site, "99999")
            meta.pop("source_table_exports_enabled")
            (path / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
            write(site, parse(table(31)))
            self.assertNotIn("data-xlsx", (path / "ko/index.html").read_text("utf-8"))

    def test_roundtrip_both_languages_styles_and_no_formulas(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp)
            doc = parse(table(30).replace("제품 2<", "=1+1<") + table(31))
            path = write(site, doc)
            digest, payload = publish_archive.document(path)
            self.assertNotIn("revision", json.loads(payload))
            with patch.object(pn, "SITE_ROOT", site):
                pn.refresh_stored_notice_pages()
            self.assertEqual(digest, publish_archive.document(path)[0])
            for lang, product in (("ko", "제품"), ("en", "Product")):
                page = (path / lang / "index.html").read_text("utf-8")
                self.assertNotIn("data-xlsx", (path / lang / "notice.txt").read_text("utf-8"))
                self.assertLess(page.index("data-xlsx"), page.index('id="notice-text"'))
                self.assertIn("엑셀용 XML 복사" if lang == "ko" else "Copy Excel XML", page)
                self.assertNotIn("data-save-xml", page)
                binary, xml = unpack(page)
                with ZipFile(BytesIO(binary)) as archive:
                    self.assertIsNone(archive.testzip())
                    self.assertIn("xl/worksheets/sheet2.xml", archive.namelist())
                    for key in archive.namelist():
                        ET.fromstring(archive.read(key))
                    sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
                    self.assertIsNone(sheet.find(".//{*}f"))
                    self.assertEqual(sheet.find(".//{*}autoFilter").get("ref"), "B2:E32")
                    self.assertEqual(sheet.find(".//{*}pane").get("ySplit"), "2")
                    self.assertEqual(sheet.find(".//{*}row").get("ht"), "6")
                    self.assertEqual(sheet.find(".//{*}col").get("width"), "2")
                    self.assertEqual(sheet.find(".//{*}c").get("r"), "B2")
                    cells = [c.text for c in sheet.findall(".//{*}t")]
                    self.assertIn(product + " A / B & C", cells)
                    self.assertIn("=1+1", cells)
                    self.assertIn("001.02", cells)
                    self.assertIn(nt.FONT, archive.read("xl/styles.xml").decode())
                    self.assertIn(nt.HEADER_FILL, archive.read("xl/styles.xml").decode())
                    self.assertEqual(cells[0], "제품명" if lang == "ko" else "Product name")
                    if lang == "en":
                        self.assertNotRegex("".join(cells), "[가-힣]")
                root = ET.fromstring(xml)
                self.assertNotIn("ss:Formula", xml)
                self.assertIn(nt.HEADER_FILL, xml)
                self.assertIn(nt.FONT, xml)
                legacy = root.findall("{*}Worksheet")
                self.assertEqual(len(legacy), 2)
                self.assertIn('ss:Index="1" ss:Height="6"', xml)
                self.assertIn('ss:Width="10"', xml)
                self.assertIn('x:Range="R2C2:R32C5"', xml)
                self.assertEqual(legacy[0].find(".//{*}Cell").get(f"{{{nt.XMLSS}}}Index"), "2")
                self.assertEqual(cells, [v.text for v in legacy[0].findall(".//{*}Data")])
            notice_retention.retire(site, "99999", notice_retention.metadata_for(site, "99999"))
            self.assertNotIn("export_tables", notice_retention.metadata_for(site, "99999"))

    def test_unsupported_export_does_not_break_notices(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp)
            doc = parse(table(30).replace('<td rowspan="2">', '<td colspan="256">'))
            path = write(site, doc)
            for language in ("ko", "en"):
                page = (path / language / "index.html").read_text("utf-8")
                self.assertNotIn("data-xlsx", page)
                self.assertIn("CVE-2026-12345", page)

    def test_large_table_and_payload_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(Path(tmp), parse(table(1417)))
            _, payload = publish_archive.document(path)
            self.assertIn("data-xlsx", json.loads(payload)["koHtml"])
            with patch.object(publish_archive, "MAX_PUBLICATION_BYTES", len(payload) - 1):
                _, reduced = publish_archive.document(path)
            for lang in ("ko", "en"):
                page = json.loads(reduced)[lang + "Html"]
                self.assertNotIn("data-xlsx", page)
                self.assertNotIn("data-attachment-mode", page)
                self.assertIn("CVE-2026-12345", page)
            with patch.object(publish_archive, "MAX_PUBLICATION_BYTES", 100):
                with self.assertRaises(RuntimeError):
                    publish_archive.document(path)
