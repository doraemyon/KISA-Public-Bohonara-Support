import { NOTICE_ICON_PATH } from "./config";

export const SITE_SHELL_STYLESHEET = '<script src="/assets/theme.js"></script>' +
  '<link rel="stylesheet" href="/assets/site-shell.css"><link rel="stylesheet" href="/assets/theme.css">';

export function renderSiteHeader(
  label: string,
  brandHref: string,
  { link, alignWithArchive = false, english = false }: {
    link?: "archive" | "subscribe" | "updates"; alignWithArchive?: boolean; english?: boolean;
  } = {},
): string {
  const subscribe = english ? "Subscribe" : "구독하기";
  const updates = english ? "Service updates" : "서비스 업데이트";
  const navigation = [
    link === "archive" || link === "updates"
      ? `<a class="topbar-link" href="/notices/">${english ? "Notices" : "공지 목록"}</a>` : "",
    link === "subscribe" || link === "updates"
      ? `<a class="topbar-link subscribe-link" href="/" aria-label="${subscribe}" title="${subscribe}">
          <span>${subscribe}</span>
          <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="9" cy="7.5" r="4"/>
            <path d="M2 21v-1.5A4.5 4.5 0 0 1 6.5 15h5a4.5 4.5 0 0 1 4.5 4.5V21M19 7v6m-3-3h6"/>
          </svg>
        </a>` : "",
    link !== "updates"
      ? `<a class="topbar-link updates-link" href="/updates/" aria-label="${updates}" title="${updates}">
          <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
            <path d="M18.5 9a6.5 6.5 0 0 0-13 0c0 3.4-.8 5.1-2 6.7a1.1 1.1 0 0 0 .9 1.8h15.2a1.1 1.1 0 0 0 .9-1.8c-1.2-1.6-2-3.3-2-6.7ZM10 20.5a2.4 2.4 0 0 0 4 0"/>
          </svg>
        </a>` : "",
  ].join("");
  return `<header class="topbar">
    <div class="topbar__inner${alignWithArchive ? " site-header__inner" : ""}">
      <a class="brand" href="${brandHref}"><img src="${NOTICE_ICON_PATH}" width="20" height="20" alt="">${label}</a>
      <nav class="site-header__actions" aria-label="${english ? "Site navigation" : "페이지 메뉴"}">
        ${navigation}
        <button class="theme-toggle" type="button" data-theme-toggle hidden aria-label="라이트 모드로 전환" title="라이트 모드로 전환">
          <svg class="theme-toggle__sun" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>
          <svg class="theme-toggle__moon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20.5 14.2A8.7 8.7 0 0 1 9.8 3.5a8.8 8.8 0 1 0 10.7 10.7Z"/></svg>
        </button>
      </nav>
    </div>
  </header>`;
}
