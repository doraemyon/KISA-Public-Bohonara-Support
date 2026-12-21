import { NOTICE_ICON_PATH } from "./config";
import { renderSiteHeader, SITE_SHELL_STYLESHEET } from "./site-header";

type Language = "ko" | "en";
type Article = { title: string; body: string };
type Update = { id: number; date: string; ko: Article; en: Article };

// Newest first. Keep published IDs stable so shared URLs continue to work.
const updates: readonly Update[] = [
  {
    id: 1,
    date: "2026-12-21",
    ko: {
      title: "보안공지 표 엑셀 저장 및 첨부파일 참조 기능 추가",
      body: `<p>이제 보안공지의 긴 표를 엑셀로 저장하고, 표를 제외한 안내문을 따로 복사할 수 있습니다. 국문 공지에서는 국문 표를, 영문 공지에서는 영문 표를 제공합니다.</p>
        <h2>어떤 공지에 적용되나요?</h2>
        <p>2026년 12월 20일부터 새로 등록된 공지 중 머리글과 빈 행을 뺀 데이터가 <strong>한 표에 30행 이상</strong>이면 엑셀 메뉴가 표시됩니다. 해당하는 표가 여러 개면 한 파일에 시트별로 나누어 저장합니다.</p>
        <h2>표를 파일로 첨부해 보낼 때</h2>
        <ol>
          <li><strong>엑셀 저장 (.xlsx)</strong>을 눌러 표를 저장합니다.</li>
          <li>다운로드 버튼 아래의 <strong>첨부파일 사용</strong>을 켜고 <strong>전체 내용 복사</strong>를 누릅니다.</li>
          <li>안내문을 붙여넣고 저장한 엑셀 파일을 직접 첨부합니다.</li>
        </ol>
        <blockquote>□ 영향을 받는 제품 및 해결 방안<br>- 첨부파일 참조</blockquote>
        <p>기본값은 꺼짐입니다. 켜면 엑셀에 담긴 표만 위 문구로 바뀌며, 작은 표와 참고 링크는 그대로 남습니다.</p>
        <h2>텍스트로 엑셀 서식 옮기기</h2>
        <p><strong>엑셀용 XML 복사</strong>를 누른 뒤 메모장에 붙여넣으세요. 파일 형식은 <strong>모든 파일</strong>, 인코딩은 <strong>UTF-8</strong>로 선택해 <code>표.xml</code>로 저장합니다. Excel에서 열면 셀 테두리, 머리글 색상, 필터가 유지됩니다. 구버전용 파일이 필요하면 <strong>다른 이름으로 저장</strong>에서 Excel 97–2003 통합 문서(.xls)를 선택하세요.</p>`,
    },
    en: {
      title: "Save long tables in Excel and reference them as attachments",
      body: `<p>You can now save long tables as an Excel workbook and copy the notice without those tables. The workbook uses the language of the notice you open.</p>
        <h2>Which notices qualify?</h2>
        <p>For notices first published here from December 20, 2026, the Excel options appear when <strong>a single table has at least 30 data rows</strong>, excluding headings and blank rows. Each qualifying table gets its own worksheet.</p>
        <h2>Send a notice with an attachment</h2>
        <ol>
          <li>Select <strong>Download Excel (.xlsx)</strong> to save the workbook.</li>
          <li>Turn on <strong>Use attachment</strong> below the download button, then select <strong>Copy all text</strong>.</li>
          <li>Paste the notice into your message and attach the workbook yourself.</li>
        </ol>
        <blockquote>□ Affected Products and Solutions<br>- See the attachment</blockquote>
        <p>The switch is off by default. When enabled, it replaces only the exported tables with a reference to the attachment. Smaller tables and links stay in the text.</p>
        <h2>Transfer the formatted workbook as text</h2>
        <p>Select <strong>Copy Excel XML</strong> and paste into Notepad. Choose <strong>All files</strong> and <strong>UTF-8</strong>, then save as <code>table.xml</code>. Open it in Excel to retain cell borders, header colors and filters. For older versions, use <strong>Save As</strong> and choose Excel 97–2003 Workbook (.xls).</p>`,
    },
  },
];

function page(lang: Language, title: string, content: string, list = false): string {
  const english = lang === "en";
  const brand = english ? "Unofficial Notice Viewer" : "비공식 보호나라 보안공지";
  return `<!doctype html>
<html lang="${lang}"><head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex,noarchive">
  <title>${title} · ${brand}</title>
  <link rel="icon" href="${NOTICE_ICON_PATH}">
  <link rel="stylesheet" href="/assets/style.css">
  ${SITE_SHELL_STYLESHEET}
</head><body>
  ${renderSiteHeader(brand, "/notices/", { link: "updates", alignWithArchive: list, english })}
  <main class="page-shell${list ? "" : " public-content"}">${content}</main>
  ${list ? '<script src="/assets/app.js" defer></script>' : ""}
</body></html>`;
}

function updateList(): string {
  const rows = updates.map(({ id, date, ko }) => `
    <div class="notice-list__row" data-notice-id="${id}">
      <span class="notice-list__number">${id}</span>
      <a class="notice-list__title" href="/updates/${id}/ko/">${ko.title}</a>
      <time class="notice-list__date" datetime="${date}">${date}</time>
      <div class="notice-list__documents">
        <a class="button button--compact" href="/updates/${id}/ko/">국문</a>
        <a class="button button--compact" href="/updates/${id}/en/" hreflang="en">영문</a>
      </div>
    </div>`).join("");
  return page("ko", "서비스 업데이트", `
    <section class="list-heading">
      <div><p class="list-heading__eyebrow">Service updates</p><h1>서비스 업데이트</h1></div>
      <div class="list-heading__tools">
        <label class="list-search" hidden>
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
            <circle cx="6.75" cy="6.75" r="4.5"/><path d="m10 10 4 4" stroke-linecap="round"/>
          </svg>
          <input id="notice-search" type="search" placeholder="제목 또는 번호 검색" aria-label="업데이트 제목 또는 번호 검색">
        </label>
        <span id="notice-count" class="list-count" role="status">총 ${updates.length}건</span>
      </div>
    </section>
    <section class="notice-list updates-list" aria-label="서비스 업데이트 목록">
      <div class="notice-list__header" aria-hidden="true"><span>번호</span><span>제목</span><span>게시일</span><span>문서</span></div>
      ${rows}
      <div id="notice-search-empty" class="notice-list__empty" hidden>검색 결과가 없습니다.</div>
    </section>
    <p class="updates-note">서비스 변경 사항은 이 게시판에서만 안내합니다.</p>`, true);
}

function updateArticle(update: Update, lang: Language): string {
  const { title, body } = update[lang];
  const english = lang === "en";
  const other = english ? "ko" : "en";
  return page(lang, title, `
    <nav class="breadcrumbs" aria-label="${english ? "Breadcrumb" : "현재 위치"}">
      <a class="breadcrumbs__link" href="/updates/">${english ? "Service updates" : "서비스 업데이트"}</a>
      <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6 3l5 5-5 5" stroke="currentColor" stroke-width="1.5" fill="none"/></svg>
      <span class="breadcrumbs__strong">${english ? "English" : "한국어"}</span>
    </nav>
    <article class="notice-card update-article">
      <header class="notice-card__header">
        <div class="notice-heading">
          <h1>${title}</h1>
          <div class="notice-meta"><time datetime="${update.date}">${english ? "Published" : "게시일"} ${update.date}</time></div>
        </div>
        <a class="button" lang="${other}" hreflang="${other}" href="/updates/${update.id}/${other}/">${english ? "한국어" : "English"}</a>
      </header>
      <div class="update-body">${body}</div>
    </article>
    <a class="updates-back" href="/updates/">← ${english ? "All updates" : "업데이트 목록"}</a>`);
}

export function renderServiceUpdates(path: string): string | null {
  if (path === "/updates/" || path === "/updates") return updateList();
  const match = /^\/updates\/([1-9]\d*)\/(ko|en)\/?$/.exec(path);
  if (!match) return null;
  const entry = updates.find(({ id }) => String(id) === match[1]);
  return entry ? updateArticle(entry, match[2] as Language) : null;
}
