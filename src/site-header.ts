import { NOTICE_ICON_PATH } from "./config";

export const SITE_SHELL_STYLESHEET = '<script src="/assets/theme.js"></script>' +
  '<link rel="stylesheet" href="/assets/site-shell.css"><link rel="stylesheet" href="/assets/theme.css">';

export function renderSiteHeader(
  label: string,
  brandHref: string,
  { link, alignWithArchive = false }: { link?: "archive" | "subscribe"; alignWithArchive?: boolean } = {},
): string {
  const navigation = link === "archive"
    ? '<a class="topbar-link" href="/notices/">공지 목록</a>'
    : link === "subscribe" ? '<a class="topbar-link" href="/">구독하기</a>' : "";
  return `<header class="topbar">
    <div class="topbar__inner${alignWithArchive ? " site-header__inner" : ""}">
      <a class="brand" href="${brandHref}"><img src="${NOTICE_ICON_PATH}" width="20" height="20" alt="">${label}</a>
      <nav class="site-header__actions" aria-label="페이지 메뉴">
        ${navigation}
        <button class="theme-toggle" type="button" data-theme-toggle hidden aria-label="라이트 모드로 전환" title="라이트 모드로 전환">
          <svg class="theme-toggle__sun" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>
          <svg class="theme-toggle__moon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20.5 14.2A8.7 8.7 0 0 1 9.8 3.5a8.8 8.8 0 1 0 10.7 10.7Z"/></svg>
        </button>
      </nav>
    </div>
  </header>`;
}
