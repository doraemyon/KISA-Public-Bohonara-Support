"""Optional, self-contained table downloads. No extra network calls or package installs."""
from __future__ import annotations

import base64
import html
from io import BytesIO
import re
import sys
import unicodedata
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import zlib

START_DATE = "2026-12-20"  # KST. Never opt in historical backfills.
MIN_ROWS = 30
FONT = "맑은 고딕"
NAVY = "003366"  # In the Excel 97–2003 palette.
STRIPE = "F0F5FA"
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XMLSS = "urn:schemas-microsoft-com:office:spreadsheet"


def span(value: str | None) -> int:
    return max(1, int(value)) if value and re.fullmatch(r"[0-9]{1,5}", value) else 1


def looks_like_header(values: list[str]) -> bool:
    # The KISA editor often emits ordinary td cells for the heading.
    return any(re.fullmatch(
        r"취약점(?:번호|명|ID)?|CVE(?:번호|ID|제목)?|제품(?:명|군|카테고리)?|구분|영향(?:받는)?버전|"
        r"해결버전|버전|중요도|영향|Product(?:Name)?|(?:Affected|Fixed)Version",
        re.sub(r"\s+", "", value), re.I) for value in values)


def translated_rows(ko: str, en: str) -> dict[str, str]:
    """Use only the paired rows already validated by the translation pipeline."""
    def lines(text, marker):
        return [line for line in text.partition(marker)[2].splitlines() if " / " in line]
    source = lines(ko, "\n\n본문:\n")
    target = lines(en, "\n\nBody:\n")
    return dict(zip(source, target)) if len(source) == len(target) else {}


def translate_cells(values: list[str], translations: dict[str, str]) -> list[str]:
    # An individual product name can contain " / " too. Keep its parts together.
    original = " / ".join(values)
    translated = translations.get(re.sub(" +", " ", original).strip())
    if not translated:
        if any(re.search("[가-힣]", value) for value in values):
            raise ValueError("unmatched translated row")
        return values
    parts = translated.split(" / ")
    counts = [1 + value.count(" / ") for value in values]
    if len(parts) != sum(counts):
        raise ValueError("ambiguous translated cells")
    result, start = [], 0
    for count in counts:
        result.append(" / ".join(parts[start:start + count]))
        start += count
    return result


def grid(table: dict, translations: dict | None = None) -> list[list[str]]:
    """Expand rowspan and colspan so filters keep the right product on each row."""
    rows = table["rows"]
    header_count = table["headers"]
    if not 0 <= header_count <= len(rows) - MIN_ROWS or len(rows) > 65530:
        raise ValueError("invalid table size")
    active, result = {}, []
    expanded_size = 0
    for index, row in enumerate(rows):
        values = [cell[0] for cell in row]
        if translations is not None:
            values = translate_cells(values, translations)
        active = {col: item for col, item in active.items() if item[0] > index}
        col = 0
        for value, (_, height, width) in zip(values, row):
            while col in active:
                col += 1
            if width < 1 or height < 1 or col + width > 255 or len(value) > 32767:
                raise ValueError("cell exceeds legacy Excel limits")
            for pos in range(col, col + width):
                if pos in active:
                    raise ValueError("overlapping merged cells")
                active[pos] = (index + height, value)
            col += width
        expanded_size += sum(len(value) for _, value in active.values())
        if expanded_size > 1_800_000 or (max(active) + 1) * len(rows) > 150_000:
            raise ValueError("table exceeds export budget")
        result.append([active.get(i, (0, ""))[1] for i in range(max(active) + 1)])
    width = max(map(len, result))
    for row in result:
        row.extend([""] * (width - len(row)))
    if header_count:
        labels = [" · ".join(dict.fromkeys(filter(None, column))) for column in zip(*result[:header_count])]
    else:
        labels = [""] * width
    prefix = "Column" if translations is not None else "열"
    return [[label or f"{prefix} {i}" for i, label in enumerate(labels, 1)], *result[header_count:]]


def column(number: int) -> str:
    result = ""
    while number:
        number, rem = divmod(number - 1, 26)
        result = chr(65 + rem) + result
    return result


def display_width(value: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in value)


def escaped(value: str) -> str:
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", value):
        raise ValueError("invalid XML character")
    return html.escape(value, quote=False)


def sheets(rows: list[list[str]], title: str, name: str) -> tuple[str, str]:
    """Build OOXML and Excel 2003 XML from the very same text cells and dimensions."""
    widths = [max(20, min(60, max(map(display_width, col)) + 6)) for col in zip(*rows)]
    end = column(len(widths) + 1)
    modern_cols = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
                          for i, w in enumerate([2.8, *widths], 1))
    legacy_cols = "".join(f'<Column ss:Width="{w * 6:.1f}"/>' for w in [2.8, *widths])
    modern_rows, legacy_rows = [], []
    for n, row in [(2, [title]), (3, [name]), *enumerate(rows, 5)]:
        style = {2: 1, 3: 2, 5: 3}.get(n, 4 if n % 2 == 0 else 5)
        height = 26 if n == 2 else 21 if n == 5 else 16
        if n >= 5:
            lines = max((display_width(v) // (w - 4) + 1) for v, w in zip(row, widths))
            if lines > 1:
                height = min(405, 17 * lines)
        modern, legacy = [], []
        for i, value in enumerate(row, 2):
            text = escaped(value)
            # OOXML reserves strings such as _x000D_. Keep them literal.
            literal = re.sub(r"_(?=x[0-9a-fA-F]{4}_)", "_x005F_", text)
            modern.append(f'<c r="{column(i)}{n}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{literal}</t></is></c>')
            legacy.append(f'<Cell ss:Index="{i}" ss:StyleID="s{style}"><Data ss:Type="String">{text}</Data></Cell>')
        modern_rows.append(f'<row r="{n}" ht="{height}" customHeight="1">{"".join(modern)}</row>')
        legacy_rows.append(f'<Row ss:Index="{n}" ss:Height="{height}">{"".join(legacy)}</Row>')
    modern = (
        f'<worksheet xmlns="{NS}"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
        '<sheetViews><sheetView workbookViewId="0" showGridLines="0">'
        '<pane ySplit="5" topLeftCell="A6" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        f'<cols>{modern_cols}</cols><sheetData>{"".join(modern_rows)}</sheetData>'
        f'<autoFilter ref="B5:{end}{4 + len(rows)}"/>'
        '<pageMargins left="0.25" right="0.25" top="0.25" bottom="0.25" header="0.1" footer="0.1"/>'
        '<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/></worksheet>')
    legacy = (
        f'<Worksheet ss:Name="{name}"><Table>{legacy_cols}{"".join(legacy_rows)}</Table>'
        '<WorksheetOptions xmlns="urn:schemas-microsoft-com:office:excel">'
        '<DoNotDisplayGridlines/><FreezePanes/><FrozenNoSplit/><SplitHorizontal>5</SplitHorizontal>'
        '<TopRowBottomPane>5</TopRowBottomPane><ActivePane>2</ActivePane></WorksheetOptions>'
        f'<AutoFilter x:Range="R5C2:R{len(rows)+4}C{len(widths)+1}" xmlns="urn:schemas-microsoft-com:office:excel"/>'
        '</Worksheet>')
    return modern, legacy.replace("</Row>", "</Row>\n")


def styles() -> tuple[str, str]:
    fonts, xfs, legacy = [], [], []
    # Default, title, subtitle, field headers, then alternating data rows.
    for i, (color, fill) in enumerate([("202B38", ""), (NAVY, ""), ("475569", ""),
                                       ("FFFFFF", NAVY), ("202B38", ""), ("202B38", STRIPE)]):
        size = 14 if i == 1 else 10
        bold = i in (1, 3)
        align = "center" if i == 3 else "left"
        fonts.append(f'<font>{"<b/>" if bold else ""}<sz val="{size}"/><color rgb="FF{color}"/><name val="{FONT}"/></font>')
        fill_id = 2 if i == 3 else 3 if i == 5 else 0
        xfs.append(f'<xf numFmtId="49" fontId="{i}" fillId="{fill_id}" borderId="0" xfId="0" '
                   f'applyFont="1" applyFill="1" applyNumberFormat="1" applyAlignment="1">'
                   f'<alignment horizontal="{align}" vertical="center" wrapText="{int(i>=3)}"/></xf>')
        interior = f'<Interior ss:Color="#{fill}" ss:Pattern="Solid"/>' if fill else ""
        legacy.append(f'<Style ss:ID="s{i}"><Alignment ss:Horizontal="{align.capitalize()}" ss:Vertical="Center" ss:WrapText="{int(i>=3)}"/>'
                      f'<Font ss:FontName="{FONT}" ss:Size="{size}" ss:Bold="{int(bold)}" ss:Color="#{color}"/>'
                      f'{interior}<NumberFormat ss:Format="@"/></Style>')
    fills = "".join(f'<fill><patternFill patternType="solid"><fgColor rgb="FF{c}"/></patternFill></fill>' for c in (NAVY, STRIPE))
    modern = (f'<styleSheet xmlns="{NS}"><fonts count="6">{"".join(fonts)}</fonts>'
              '<fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
              f'{fills}</fills><borders count="1"><border/></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              f'<cellXfs count="6">{"".join(xfs)}</cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    return modern, "<Styles>" + "".join(legacy) + "</Styles>"


def workbooks(tables: list[dict], title: str, translations: dict | None = None) -> tuple[bytes, str]:
    """Produce a reproducible Excel package and a UTF-8, macro-free text representation."""
    modern_style, legacy_style = styles()
    legacy = ['<?xml version="1.0" encoding="UTF-8"?>\n<?mso-application progid="Excel.Sheet"?>\n'
              f'<Workbook xmlns="{XMLSS}" xmlns:ss="{XMLSS}" xmlns:x="urn:schemas-microsoft-com:office:excel">',
              legacy_style]
    parts = {"xl/styles.xml": modern_style}
    sheet_list = []
    types = {"workbook.xml": "sheet.main", "styles.xml": "styles"}
    relations = {"styles.xml": "styles"}
    for i, table in enumerate(tables, 1):
        name = ("Table " if translations is not None else "표 ") + str(i)
        modern, xml = sheets(grid(table, translations), title, name)
        legacy.append(xml)
        path = f"worksheets/sheet{i}.xml"
        types[path] = relations[path] = "worksheet"
        parts["xl/" + path] = modern
        sheet_list.append(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i+1}"/>')
    legacy.append("</Workbook>")
    parts["xl/workbook.xml"] = (f'<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets>{"".join(sheet_list)}</sheets></workbook>')
    parts["[Content_Types].xml"] = (
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>' +
        "".join(f'<Override PartName="/xl/{path}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.{kind}+xml"/>'
                for path, kind in types.items()) + '</Types>')
    for path, targets in [("_rels/.rels", {"xl/workbook.xml": "officeDocument"}), ("xl/_rels/workbook.xml.rels", relations)]:
        parts[path] = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
                       "".join(f'<Relationship Id="rId{i}" Type="{REL}/{kind}" Target="{target}"/>'
                               for i, (target, kind) in enumerate(targets.items(), 1)) + '</Relationships>')
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for path, text in parts.items():
            archive.writestr(ZipInfo(path), text.encode("utf-8"), compress_type=ZIP_DEFLATED)
    return stream.getvalue(), "\n".join(legacy)


def panel(language, stem, tables, binary, text, original=False):
    en = language == "en"
    count = sum(len(t["rows"]) - t["headers"] for t in tables)
    label = (f"Tables · {count:,} rows" if en else f"표 데이터 · {count:,}행")
    if original:
        label += " (Korean source)"
    xlsx = base64.b64encode(binary).decode("ascii")
    xml = base64.b64encode(zlib.compress(text.encode("utf-8"))).decode("ascii")
    help_text = ("Save the text as table.xml in UTF-8. Open it in Excel and save as Excel 97–2003 Workbook (.xls)."
                 if en else "메모장에서 파일 형식을 ‘모든 파일’로 선택하고 표.xml로 저장하세요. 인코딩은 UTF-8을 선택하세요. Excel에서 열고 ‘Excel 97–2003 통합 문서(.xls)’로 저장하면 됩니다.")
    return f'''<section class="table-export" hidden data-name="{html.escape(stem, quote=True)}">
        <template data-xlsx>{xlsx}</template><template data-xml>{xml}</template>
        <div class="table-export__bar"><strong>{label}</strong>
          <button type="button" class="button" data-save-xlsx>{"Download Excel" if en else "엑셀 저장"} (.xlsx)</button>
        </div>
        <details><summary>{"Formatted text for older Excel" if en else "구형 Excel용 서식 텍스트"}</summary>
          <p>{help_text}</p>
          <div class="table-export__actions">
            <button type="button" class="button" data-copy-xml>{"Copy XML" if en else "XML 복사"}</button>
            <button type="button" class="button" data-save-xml>{"Save text" if en else "서식 텍스트 저장"} (.txt)</button>
          </div>
          <span role="status"></span>
        </details>
      </section>'''


def panels(directory, metadata, safe_filename):
    """An optional export must never block translation or the normal D1 publication."""
    try:
        tables = metadata["export_tables"]
        ko, en = [(directory / lang / "notice.txt").read_text(encoding="utf-8") for lang in ("ko", "en")]
        title = metadata["title"]
        korean = workbooks(tables, title)
        result = {"ko": panel("ko", safe_filename(title)[:-4], tables, *korean)}
        try:
            title_en = metadata["english_title"]
            english = workbooks(tables, title_en, translated_rows(ko, en))
            result["en"] = panel("en", safe_filename(title_en)[:-4], tables, *english)
        except ValueError:
            result["en"] = panel("en", safe_filename(title)[:-4], tables, *korean, original=True)
        return result
    except (ValueError, TypeError, OSError, KeyError, IndexError) as error:
        print(f"::warning::Table export unavailable for {directory.name}: {type(error).__name__}", file=sys.stderr)
        return {}
