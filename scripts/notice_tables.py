"""Optional, self-contained table downloads. No extra network calls or package installs."""
from __future__ import annotations

import base64
import html
from io import BytesIO
import json
import re
import sys
import unicodedata
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import zlib

START_DATE = "2026-12-20"  # KST. Never opt in historical backfills.
MIN_ROWS = 30
FONT = "하나2.0 L"
HEADER_FILL = "D9F2E4"
HEADER_COLOR = "124537"
STRIPE = "F1F8F5"
BODY_COLOR = "20342F"
SIDES = ("left", "right", "top", "bottom")
StyleIds = dict[tuple[int, tuple[str, ...]], int]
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
        return [line.strip() for line in text.partition(marker)[2].splitlines() if line.strip()]
    source = lines(ko, "\n\n본문:\n")
    target = lines(en, "\n\nBody:\n")
    # Slash-delimited lines have already passed per-cell translation validation.
    source_rows = [i for i, line in enumerate(source) if " / " in line]
    target_rows = [i for i, line in enumerate(target) if " / " in line]
    if len(source_rows) != len(target_rows):
        raise ValueError("unmatched translated table")
    # A rowspan can leave just one cell between two such rows. Match those
    # intervals separately so rewrapped prose cannot shift the rest of the table.
    paired = {}
    start_ko = start_en = 0
    for i, j in zip([*source_rows, len(source)], [*target_rows, len(target)]):
        if i - start_ko == j - start_en:
            paired.update(zip(source[start_ko:i], target[start_en:j]))
        if i < len(source):
            paired[source[i]] = target[j]
        start_ko, start_en = i + 1, j + 1
    return paired


def translate_cells(values: list[str], translations: dict[str, str]) -> list[str]:
    # An individual product name can contain " / " too. Keep its parts together.
    original = re.sub(" +", " ", " / ".join(values)).strip()
    translated = translations.get(original)
    if not translated:
        if any(re.search("[가-힣]", value) for value in values):
            raise ValueError("unmatched translated row")
        return values
    if re.search("[가-힣]", translated):
        raise ValueError("untranslated cell")
    if len(values) == 1:
        return [translated]
    # The plain-text renderer collapses spaces around empty cells ("A / / B").
    parts = ([item.strip() for item in re.split(r"(?<!\S)/(?=\s|$)", translated)]
             if "" in values else translated.split(" / "))
    counts = [1 + value.count(" / ") for value in values]
    if len(parts) != sum(counts):
        raise ValueError("ambiguous translated cells")
    result, start = [], 0
    for value, count in zip(values, counts):
        cell = " / ".join(parts[start:start + count])
        if bool(value) != bool(cell):
            raise ValueError("translated empty cell moved")
        result.append(cell)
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


def sheets(rows: list[list[str]], name: str, style_ids: StyleIds) -> tuple[str, str]:
    """Build OOXML and Excel 2003 XML from the very same text cells and dimensions."""
    widths = [max(22, min(60, max(map(display_width, col)) + 6)) for col in zip(*rows)]
    end = column(len(widths) + 1)
    modern_cols = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
                          for i, w in enumerate([2, *widths], 1))
    legacy_cols = '<Column ss:Width="10"/>' + "".join(f'<Column ss:Width="{w * 6}"/>' for w in widths)
    modern_rows = ['<row r="1" ht="6" customHeight="1"/>']
    legacy_rows = ['<Row ss:Index="1" ss:Height="6" ss:AutoFitHeight="0"/>']
    for n, row in enumerate(rows, 2):
        band = 1 if n == 2 else 2 if n % 2 else 3
        lines = max(display_width(v) // (w - 4) + 1 for v, w in zip(row, widths))
        height = min(405, max(27 if n == 2 else 21, 18 * lines))
        modern, legacy = [], []
        for i, value in enumerate(row, 2):
            edges = (i == 2, i == len(row) + 1, n == 2, n == len(rows) + 1)
            outer = tuple(side for side, edge in zip(SIDES, edges) if edge)
            style = style_ids.setdefault((band, outer), len(style_ids) + 1)
            text = escaped(value)
            # OOXML reserves strings such as _x000D_. Keep them literal.
            literal = re.sub(r"_(?=x[0-9a-fA-F]{4}_)", "_x005F_", text)
            modern.append(f'<c r="{column(i)}{n}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{literal}</t></is></c>')
            legacy.append(f'<Cell ss:Index="{i}" ss:StyleID="s{style}"><Data ss:Type="String">{text}</Data></Cell>')
        modern_rows.append(f'<row r="{n}" ht="{height}" customHeight="1">{"".join(modern)}</row>')
        legacy_rows.append(f'<Row ss:Index="{n}" ss:Height="{height}" ss:AutoFitHeight="0">{"".join(legacy)}</Row>')
    modern = (
        f'<worksheet xmlns="{NS}"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
        '<sheetViews><sheetView workbookViewId="0" showGridLines="0">'
        '<pane ySplit="2" topLeftCell="A3" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        f'<cols>{modern_cols}</cols><sheetData>{"".join(modern_rows)}</sheetData>'
        f'<autoFilter ref="B2:{end}{1 + len(rows)}"/>'
        '<pageMargins left="0.25" right="0.25" top="0.25" bottom="0.25" header="0.1" footer="0.1"/>'
        '<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/></worksheet>')
    legacy = (
        f'<Worksheet ss:Name="{name}"><Table>{legacy_cols}{"".join(legacy_rows)}</Table>'
        '<WorksheetOptions xmlns="urn:schemas-microsoft-com:office:excel">'
        '<DoNotDisplayGridlines/><FreezePanes/><FrozenNoSplit/><SplitHorizontal>2</SplitHorizontal>'
        '<TopRowBottomPane>2</TopRowBottomPane><ActivePane>2</ActivePane></WorksheetOptions>'
        f'<AutoFilter x:Range="R2C2:R{len(rows)+1}C{len(widths)+1}" xmlns="urn:schemas-microsoft-com:office:excel"/>'
        '</Worksheet>')
    return modern, legacy.replace("</Row>", "</Row>\n")


def styles(style_ids: StyleIds) -> tuple[str, str]:
    fonts, xfs, legacy, borders = [], [], [], ["<border/>"]
    for color, bold in [(BODY_COLOR, False), (HEADER_COLOR, True)]:
        fonts.append(f'<font>{"<b/>" if bold else ""}<sz val="11"/><color rgb="FF{color}"/><name val="{FONT}"/></font>')
    # Share each combination of row shading and perimeter edges across all sheets.
    for (band, outer), i in [((0, ()), 0), *style_ids.items()]:
        bold = band == 1
        fill = HEADER_FILL if bold else STRIPE if band == 3 else ""
        color = HEADER_COLOR if bold else BODY_COLOR
        align = "center" if bold else "left"
        fill_id = 2 if bold else 3 if fill else 0
        xfs.append(f'<xf numFmtId="{49 if i else 0}" fontId="{int(bold)}" fillId="{fill_id}" borderId="{i}" xfId="0" '
                   f'applyFont="1" applyFill="1" applyBorder="1" applyNumberFormat="1" applyAlignment="1">'
                   f'<alignment horizontal="{align}" vertical="center" wrapText="{int(i>0)}"/></xf>')
        border = ""
        if i:
            modern_edges = "".join(
                f'<{side} style="{"thick" if side in outer else "thin"}"><color rgb="FF000000"/></{side}>'
                for side in SIDES)
            borders.append(f"<border>{modern_edges}</border>")
            legacy_edges = "".join(
                f'<Border ss:Position="{side.capitalize()}" ss:LineStyle="Continuous" '
                f'ss:Weight="{3 if side in outer else 1}" ss:Color="#000000"/>' for side in SIDES)
            border = f"<Borders>{legacy_edges}</Borders>"
        interior = f'<Interior ss:Color="#{fill}" ss:Pattern="Solid"/>' if fill else ""
        style_id = f'ss:ID="s{i}"' if i else 'ss:ID="Default" ss:Name="Normal"'
        number_format = '<NumberFormat ss:Format="@"/>' if i else ""
        legacy.append(f'<Style {style_id}><Alignment ss:Horizontal="{align.capitalize()}" ss:Vertical="Center" ss:WrapText="{int(i>0)}"/>'
                      f'{border}<Font ss:FontName="{FONT}" ss:Size="11" ss:Bold="{int(bold)}" ss:Color="#{color}"/>'
                      f'{interior}{number_format}</Style>')
    fills = "".join(f'<fill><patternFill patternType="solid"><fgColor rgb="FF{c}"/></patternFill></fill>' for c in (HEADER_FILL, STRIPE))
    modern = (f'<styleSheet xmlns="{NS}"><fonts count="2">{"".join(fonts)}</fonts>'
              '<fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
              f'{fills}</fills><borders count="{len(borders)}">{"".join(borders)}</borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              f'<cellXfs count="{len(xfs)}">{"".join(xfs)}</cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    return modern, "<Styles>" + "".join(legacy) + "</Styles>"


def workbooks(tables: list[dict], translations: dict | None = None) -> tuple[bytes, str]:
    """Produce a reproducible Excel package and a UTF-8, macro-free text representation."""
    style_ids: StyleIds = {}
    legacy = ['<?xml version="1.0" encoding="UTF-8"?>\n<?mso-application progid="Excel.Sheet"?>\n'
              f'<Workbook xmlns="{XMLSS}" xmlns:ss="{XMLSS}" xmlns:x="urn:schemas-microsoft-com:office:excel">']
    parts = {}
    sheet_list = []
    types = {"workbook.xml": "sheet.main", "styles.xml": "styles"}
    relations = {"styles.xml": "styles"}
    for i, table in enumerate(tables, 1):
        name = ("Table " if translations is not None else "표 ") + str(i)
        modern, xml = sheets(grid(table, translations), name, style_ids)
        legacy.append(xml)
        path = f"worksheets/sheet{i}.xml"
        types[path] = relations[path] = "worksheet"
        parts["xl/" + path] = modern
        sheet_list.append(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i+1}"/>')
    parts["xl/styles.xml"], legacy_style = styles(style_ids)
    legacy.insert(1, legacy_style)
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


def table_ranges(document: str, tables: list[dict], translations: dict | None = None) -> list[list[int]]:
    """Locate only complete exported tables in the displayed text, before span expansion.

    Ranges are zero-based and half-open. Do not abbreviate a notice if the
    original rows cannot be matched without also removing unrelated text.
    """
    marker = "Body:" if translations is not None else "본문:"
    lines = document.rstrip().splitlines()
    if marker not in lines:
        return []
    body = lines.index(marker) + 1
    visible = [(i, line) for i, line in enumerate(lines)
               if i >= body and line.strip(" /")]
    cursor = 0
    ranges = []
    for table in tables:
        expected = []
        for row in table["rows"]:
            line = re.sub(" +", " ", " / ".join(cell[0] for cell in row)).strip()
            if translations is not None:
                line = translations.get(line, line)
            if line.strip(" /"):
                expected.append(line)
        if not expected:
            return []
        while cursor + len(expected) <= len(visible):
            if visible[cursor][1] == expected[0] and all(
                    visible[cursor + j][1] == line for j, line in enumerate(expected)):
                break
            cursor += 1
        else:
            return []
        start = visible[cursor][0]
        cursor += len(expected)
        end = visible[cursor - 1][0] + 1
        if ranges and not any(lines[ranges[-1][1]:start]):
            ranges[-1][1] = end
        else:
            ranges.append([start, end])
    return ranges


def panel(language, stem, tables, binary, text, ranges):
    en = language == "en"
    count = sum(len(t["rows"]) - t["headers"] for t in tables)
    label = (f"Tables · {count:,} rows" if en else f"표 데이터 · {count:,}행")
    xlsx = base64.b64encode(binary).decode("ascii")
    xml = base64.b64encode(zlib.compress(text.encode("utf-8"))).decode("ascii")
    variant = ""
    if ranges:
        label_mode = "Use attachment" if en else "첨부파일 사용"
        hint = "Refer to the attachment instead of including the table" if en else "표를 ‘첨부파일 참조’로 표시"
        variant = f'''<template data-attachment-mode="{json.dumps(ranges)}">
          <button type="button" class="attachment-mode" role="switch" aria-checked="false"
                  aria-controls="notice-text" aria-label="{label_mode} · {hint}" title="{hint}">
            {label_mode}<span aria-hidden="true"></span>
          </button>
        </template>'''
    help_text = ("Paste the copied XML into Notepad. Choose Save As → All files, select UTF-8 and save as table.xml. "
                 "Open it in Excel. For older versions, save as Excel 97–2003 Workbook (.xls)."
                 if en else "복사한 XML을 메모장에 붙여넣고 ‘다른 이름으로 저장’을 누르세요. "
                 "파일 형식은 ‘모든 파일’, 인코딩은 UTF-8로 선택해 표.xml로 저장하세요. "
                 "Excel에서 열고 필요하면 ‘Excel 97–2003 통합 문서(.xls)’로 저장하세요.")
    return f'''<section class="table-export" hidden data-name="{html.escape(stem, quote=True)}">
        <template data-xlsx>{xlsx}</template><template data-xml>{xml}</template>{variant}
        <div class="table-export__bar"><strong>{label}</strong>
          <button type="button" class="button" data-save-xlsx>{"Download Excel" if en else "엑셀 저장"} (.xlsx)</button>
        </div>
        <button type="button" class="button" data-copy-xml>
          <svg viewBox="0 0 16 16" aria-hidden="true"><path fill-rule="evenodd" d="M2 1h12a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H2a1 1 0 0 1-1-1V2a1 1 0 0 1 1-1Zm.5 1.5v2h11v-2Zm0 3.5v3H6V6Zm5 0v3h6V6Zm0 4.5v3h6v-3Zm-5 0v3H6v-3Z"/></svg>
          <span>{"Copy Excel XML" if en else "엑셀용 XML 복사"}</span>
        </button>
        <details><summary>{"How to open the copied XML in Excel" if en else "복사한 XML을 엑셀에서 여는 방법"}</summary>
          <p>{help_text}</p>
        </details>
        <span role="status"></span>
      </section>'''


def panels(directory, metadata, safe_filename):
    """An optional export must never block translation or the normal D1 publication."""
    try:
        tables = metadata["export_tables"]
        ko, en = [(directory / lang / "notice.txt").read_text(encoding="utf-8") for lang in ("ko", "en")]
        title = metadata["title"]
        korean = workbooks(tables)
        result = {"ko": panel("ko", safe_filename(title)[:-4], tables, *korean, table_ranges(ko, tables))}
        try:
            title_en = metadata["english_title"]
            translations = translated_rows(ko, en)
            english = workbooks(tables, translations)
            result["en"] = panel("en", safe_filename(title_en)[:-4], tables, *english,
                                 table_ranges(en, tables, translations))
        except ValueError as error:
            # Never serve the Korean workbook as the English download.
            print(f"::warning::English table export unavailable for {directory.name}: {error}", file=sys.stderr)
        return result
    except (ValueError, TypeError, OSError, KeyError, IndexError) as error:
        print(f"::warning::Table export unavailable for {directory.name}: {type(error).__name__}", file=sys.stderr)
        return {}
