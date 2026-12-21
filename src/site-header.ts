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
  const navigation = [
    link === "archive" || link === "updates"
      ? `<a class="topbar-link" href="/notices/">${english ? "Notices" : "공지 목록"}</a>` : "",
    link !== "updates"
      ? `<a class="topbar-link" href="/updates/" title="${english ? "Service updates" : "서비스 업데이트"}">${english ? "Updates" : "업데이트"}</a>` : "",
    link === "subscribe" || link === "updates"
      ? `<a class="topbar-link subscribe-link" href="/" aria-label="${subscribe}" title="${subscribe}">
          <span>${subscribe}</span>
          <svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path d="M18 9a6 6 0 0 0-12 0c0 6-3 6-3 8h18c0-2-3-2-3-8M10 21h4M12 3V2"/>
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
