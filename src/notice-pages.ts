import { NOTICE_ICON_PATH, publicSiteUrl } from "./config";
import { findNoticeDocument, findNoticeIndex, hasNoticeDocument } from "./notice-storage";
import { findNoticeRemoval } from "./notice-source";
import { findNoticeVersion, noticeVersions, renderNoticeVersions, versionTime, type NoticeVersion } from "./notice-versions";
import { noticeIdFromLink } from "./rss";
import { renderSiteHeader, SITE_SHELL_STYLESHEET } from "./site-header";
import type { Env, InlineKeyboard } from "./types";
import { NOTICE_IMAGE_PATH, serveNoticeImage } from "./notice-images";
import { renderServiceUpdates } from "./service-updates";

type Language = "ko" | "en";

const DOCUMENT_PATH = /^\/notices\/(\d{1,20})\/(ko|en)\/(notice\.txt)?$/;
const VERSION_PATH = /^\/notices\/(\d{1,20})\/revisions\/([0-9a-f]{64})\/(ko|en)\/(notice\.txt)?$/;
const PUBLICATION_PATH = /^\/notices\/(\d{1,20})\/status\.json$/;
const STYLE_PATH = "/assets/style.css";
const COPY_PATH = "/assets/app.js";
const STATUS_PATH = "/assets/notice-status.js";
const KISA_ORIGIN = "https://www.boho.or.kr";
const ARCHIVE_CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' https://www.boho.or.kr/utl/web/imageSrc.do; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";

const NOTICE_STATUS_SCRIPT = `"use strict";
const retry = document.getElementById("retry-button");
const status = document.getElementById("check-status");
const english = document.documentElement.lang === "en";
let timer;
let delay = 5000;
async function check() {
  if (retry.disabled) return;
  clearTimeout(timer);
  retry.disabled = true;
  status.textContent = english ? "Checking publication status…" : "게시 상태를 확인하고 있습니다…";
  try {
    const response = await fetch(new URL("../status.json", window.location.href), { cache: "no-store" });
    if (response.ok) {
      const url = new URL(window.location.href);
      url.searchParams.delete("check");
      url.searchParams.set("published", String(Date.now()));
      window.location.replace(url);
      return;
    }
    if (response.status === 410) { window.location.reload(); return; }
    if (response.status === 503) throw new Error("Archive temporarily unavailable.");
    status.textContent = english ? "This page checks again automatically." : "아직 준비 중입니다. 잠시 후 자동으로 확인합니다.";
  } catch {
    status.textContent = english ? "Could not check the page. Retrying shortly." : "확인하지 못했습니다. 잠시 후 다시 시도합니다.";
  } finally {
    retry.disabled = false;
    timer = setTimeout(check, delay);
    delay = Math.min(delay * 2, 60000);
  }
}
retry.addEventListener("click", check);
timer = setTimeout(check, 1200);
`;

export function noticeKeyboard(env: Env, sourceLink: string): InlineKeyboard {
  const keyboard: InlineKeyboard = [[{ text: "공지 열기", url: sourceLink }]];
  const base = publicSiteUrl(env);
  if (!base) return keyboard;
  try {
    const id = noticeIdFromLink(sourceLink);
    keyboard.push([
      { text: "국문 공지", url: `${base.origin}/notices/${id}/ko/` },
      { text: "영문 공지", url: `${base.origin}/notices/${id}/en/` },
    ]);
  } catch {
    // The original notice link remains available when its ID is missing.
  }
  return keyboard;
}

function archiveHeaders(contentType: string, cache = "no-store"): Headers {
  return new Headers({
    "Content-Type": `${contentType}; charset=utf-8`,
    "Cache-Control": cache,
    "Content-Security-Policy": ARCHIVE_CSP,
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "X-Robots-Tag": "noindex, noarchive",
  });
}

export function archiveLink(value: string, source: URL, base: URL): string | null {
  if (value.startsWith("#")) return value;
  try {
    const target = new URL(value, source);
    if (target.origin === base.origin && target.pathname.startsWith(base.pathname)) {
      const path = "/" + target.pathname.slice(base.pathname.length);
      if (path === "/" || path === "/index.html") return "/notices/";
      if (DOCUMENT_PATH.test(path) || VERSION_PATH.test(path) || NOTICE_IMAGE_PATH.test(path) || path === STYLE_PATH || path === COPY_PATH) return path;
    }
    if (target.origin === KISA_ORIGIN && !target.username && !target.password) {
      if (target.pathname.startsWith("/kr/")) return target.href;
      const params = target.searchParams;
      if (target.pathname === "/utl/web/imageSrc.do" && !target.hash &&
          [...params.keys()].length === 1 && params.getAll("urlEncrypt").length === 1 &&
          (params.get("urlEncrypt")?.length ?? 0) > 0 && (params.get("urlEncrypt")?.length ?? 0) <= 1600) return target.href;
    }
  } catch {
    // Malformed URLs are omitted from the mirrored page.
  }
  return null;
}

function archiveLabel(language: Language = "ko"): string {
  return language === "en" ? "Unofficial Notice Viewer" : "비공식 보호나라 보안공지";
}

function renderArchiveHtml(response: Response, source: URL, base: URL, language?: Language,
  versions: NoticeVersion[] = [], savedVersion?: NoticeVersion): Response {
  const noticeId = DOCUMENT_PATH.exec(source.pathname)?.[1];
  const history = noticeId && language && !savedVersion ? renderNoticeVersions(noticeId, versions, language) : "";
  const rewrite = new HTMLRewriter()
    .on("base", { element(element) { element.remove(); } })
    .on("meta[http-equiv]", { element(element) { element.remove(); } })
    .on("head", { element(element) { element.append(SITE_SHELL_STYLESHEET, { html: true }); } })
    .on("header.site-header", {
      element(element) {
        element.replace(
          renderSiteHeader(archiveLabel(language), "/notice", {
            alignWithArchive: !language,
            link: language ? undefined : "subscribe",
            english: language === "en",
          }),
          { html: true },
        );
      },
    })
    .on("main.page-shell", {
      element(element) {
        if (!language) return;
        const classes = element.getAttribute("class");
        element.setAttribute("class", `${classes} public-content`);
      },
    })
    .on("a[href]", {
      element(element) {
        const original = element.getAttribute("href") ?? "";
        let href = archiveLink(original, source, base);
        const document = href ? DOCUMENT_PATH.exec(href) : null;
        if (savedVersion && document && document[1] === noticeId) {
          href = `/notices/${noticeId}/revisions/${savedVersion.version_id}/${document[2]}/${document[3] ?? ""}`;
        }
        if (!href) element.removeAttribute("href");
        else if (href !== original) element.setAttribute("href", href);
        element.removeAttribute("ping");
      },
    })
    .on("link", {
      element(element) {
        if (element.getAttribute("rel") === "icon") {
          element.setAttribute("href", NOTICE_ICON_PATH);
        } else if (
          element.getAttribute("rel") === "stylesheet" &&
          archiveLink(element.getAttribute("href") ?? "", source, base) === STYLE_PATH
        ) {
          element.setAttribute("href", STYLE_PATH);
        } else {
          element.remove();
        }
      },
    })
    .on("img", {
      element(element) {
        element.removeAttribute("srcset");
        const src = archiveLink(element.getAttribute("src") ?? "",source,base);
        if (src && (src.startsWith("https://www.boho.or.kr/utl/web/imageSrc.do?") || NOTICE_IMAGE_PATH.test(src))) {
          element.setAttribute("src",src);
          element.setAttribute("referrerpolicy","no-referrer");
          element.setAttribute("loading","lazy");
          element.removeAttribute("onerror");
          element.removeAttribute("onload");
        } else element.remove();
      },
    })
    .on("script", {
      element(element) {
        if (archiveLink(element.getAttribute("src") ?? "", source, base) === COPY_PATH) {
          element.setAttribute("src", COPY_PATH);
        } else {
          element.remove();
        }
      },
    })
    .on("article.notice-card", {
      element(element) {
        if (history) element.append(history, {html:true});
      },
    })
    .on("header.notice-card__header", {
      element(element) {
        if (!savedVersion || !noticeId || !language) return;
        const english = language === "en";
        element.before(`<aside class="notice-attachments notice-version-banner"><strong>${english ? "Previous version" : "이전 버전"}</strong><p>${versionTime(savedVersion.replaced_at)} KST ${english ? "— saved before this change." : "변경 확인 전의 저장본입니다."} <a href="/notices/${noticeId}/${language}/">${english ? "Open the latest notice" : "최신 공지 보기"}</a></p></aside>`, {html:true});
      },
    });
  return rewrite.transform(response);
}

function pendingNotice(id: string, language: Language, status: number): Response {
  const english = language === "en";
  const title = english ? "Preparing the notice" : "공지 문서를 준비하고 있습니다";
  const description = english
    ? "This page opens automatically once both the Korean and English documents are published."
    : "국문·영문 문서 게시가 완료되면 이 페이지에서 자동으로 공지를 엽니다.";
  const original = `${KISA_ORIGIN}/kr/bbs/view.do?bbsId=B0000133&amp;menuNo=205020&amp;nttId=${id}`;
  return new Response(`<!doctype html>
<html lang="${language}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${title} · ${archiveLabel(language)}</title>
<link rel="icon" href="${NOTICE_ICON_PATH}"><link rel="stylesheet" href="${STYLE_PATH}">${SITE_SHELL_STYLESHEET}
<script src="${STATUS_PATH}" defer></script></head><body>
${renderSiteHeader(archiveLabel(language), "/notice", { english })}
<main class="page-shell public-content"><section class="pending-card">
<div class="pending-card__mark" aria-hidden="true"><svg viewBox="0 0 16 16"><path d="M8 1a7 7 0 1 0 0 14A7 7 0 0 0 8 1Zm0 1.5a5.5 5.5 0 1 1 0 11 5.5 5.5 0 0 1 0-11Zm-.75 2.25h1.5v3l2 1.5-.9 1.2-2.6-1.95Z"/></svg></div>
<p class="pending-card__eyebrow">Security notice</p><h1>${title}</h1>
<p class="pending-card__description">${description}</p>
<div class="pending-card__actions">
<button class="button button--primary" id="retry-button" type="button">${english ? "Check again" : "다시 확인"}</button>
<a class="button" href="${original}">${english ? "KISA source" : "KISA 원문"}</a>
</div><p class="pending-card__status" id="check-status" aria-live="polite"></p>
</section></main></body></html>`, { status, headers: archiveHeaders("text/html") });
}

function expiredNotice(id: string, language: Language, plain = false, removal?:{reason:string;replacement_id:string|null}): Response {
  const english = language === "en";
  const withdrawn = removal?.reason === "withdrawn";
  const replacement = withdrawn && /^\d{1,20}$/.test(removal?.replacement_id ?? "") ? removal!.replacement_id : null;
  const title = withdrawn
    ? (english ? "This notice is no longer available" : "현재 제공되지 않는 공지입니다")
    : (english ? "This notice has expired" : "공지 보관기간이 만료되었습니다");
  const description = withdrawn
    ? (english ? "This notice is no longer listed on the official KISA board. Please consult the latest notice." : "KISA 보안공지 목록에서 확인되지 않아 문서 제공을 중단했습니다. 최신 공지를 확인해 주세요.")
    : (english ? "Notices are available here for one year from their publication date. Please consult the original KISA notice." : "공지는 발행일로부터 1년간 보관합니다. 해당 공지는 KISA 원문에서 확인해 주세요.");
  const original = withdrawn
    ? (replacement ? `/notices/${replacement}/${language}/` : `${KISA_ORIGIN}/kr/bbs/list.do?bbsId=B0000133&menuNo=205020`)
    : `${KISA_ORIGIN}/kr/bbs/view.do?bbsId=B0000133&menuNo=205020&nttId=${id}`;
  const sourceLabel = replacement ? (english ? "Latest notice" : "최신 공지 열기") : withdrawn ? (english ? "KISA notice board" : "KISA 공지 목록") : (english ? "KISA source" : "KISA 원문");
  if (plain) return new Response(`${title}\n${description}\n${original}\n`, { status:410, headers:archiveHeaders("text/plain") });
  return new Response(`<!doctype html><html lang="${language}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${title} · ${archiveLabel(language)}</title>
<link rel="icon" href="${NOTICE_ICON_PATH}"><link rel="stylesheet" href="${STYLE_PATH}">${SITE_SHELL_STYLESHEET}
</head><body>${renderSiteHeader(archiveLabel(language), "/notices/", { english })}
<main class="page-shell public-content"><section class="pending-card">
<p class="pending-card__eyebrow">Notice archive</p><h1>${title}</h1>
<p class="pending-card__description">${description}</p><div class="pending-card__actions">
<a class="button button--primary" href="${original.replaceAll("&", "&amp;")}">${sourceLabel}</a>
<a class="button" href="/notices/">${english ? "Notice list" : "공지 목록"}</a>
</div></section></main></body></html>`, { status:410, headers:archiveHeaders("text/html") });
}

function publicationResponse(status: 200 | 404 | 410 | 503, withdrawn = false): Response {
  const state = status === 200 ? "ready" : status === 410 ? (withdrawn ? "withdrawn" : "expired") : status === 404 ? "pending" : "unavailable";
  return new Response(JSON.stringify({ state }), {
    status, headers: archiveHeaders("application/json"),
  });
}

export async function serveNoticePage(url: URL, env: Env): Promise<Response | null> {
  const path = url.pathname;
  // Service updates are read-only pages. They never enter the notice archive or delivery queue.
  if (path === "/updates" || path.startsWith("/updates/")) {
    const html = renderServiceUpdates(path);
    if (!html) return null;
    if (!path.endsWith("/")) return new Response(null, { status: 308, headers: { Location: path + "/" } });
    return new Response(html, { headers: archiveHeaders("text/html") });
  }
  if (path === "/notice" || path === "/notice/") {
    return new Response(null, { status: 308, headers: { Location: "/notices/" + url.search } });
  }
  if (path === "/notices" || /^\/notices\/\d{1,20}\/(?:revisions\/[0-9a-f]{64}\/)?(ko|en)$/.test(path)) {
    return new Response(null, { status: 308, headers: { Location: path + "/" } });
  }
  if (path === "/assets/notice-icon.svg") {
    return new Response(null, { status: 308, headers: { Location: NOTICE_ICON_PATH } });
  }
  if (path === STATUS_PATH) {
    return new Response(NOTICE_STATUS_SCRIPT, { headers: archiveHeaders("text/javascript", "public, max-age=300") });
  }
  const document = DOCUMENT_PATH.exec(path);
  if (NOTICE_IMAGE_PATH.test(path)) return serveNoticeImage(env.DB,path);
  const version = VERSION_PATH.exec(path);
  const statusId = PUBLICATION_PATH.exec(path)?.[1];
  const index = path === "/notices/";
  if (!document && !version && !statusId && !index) return null;

  const id = document?.[1] ?? version?.[1];
  const language = (document?.[2] ?? version?.[3]) as Language | undefined;
  const text = Boolean(document?.[3] ?? version?.[4]);
  const unavailable = (status: number) => id && language && !text
    ? version
      ? new Response("이전 공지 문서를 찾을 수 없습니다.", {status,headers:archiveHeaders("text/plain")})
      : pendingNotice(id, language, status)
    : new Response(status === 404 ? "문서를 찾을 수 없습니다." : "공지 문서를 확인하는 중입니다. 잠시 후 다시 시도해 주세요.", {
        status, headers: archiveHeaders("text/plain"),
      });

  try {
    if (statusId) {
      if (await hasNoticeDocument(env.DB,statusId)) return publicationResponse(200);
      const removal = await findNoticeRemoval(env.DB,statusId);
      return publicationResponse(removal?.reason === "updating" ? 404 : removal ? 410 : 404,removal?.reason === "withdrawn");
    }
    if (version) {
      const removal = await findNoticeRemoval(env.DB,id!);
      if (removal?.reason === "updating") return unavailable(503);
      if (removal) return expiredNotice(id!,language!,text,removal);
    }
    const body = index
      ? await findNoticeIndex(env.DB)
      : version ? await findNoticeVersion(env.DB,id!,version[2],language!,text)
        : await findNoticeDocument(env.DB, id!, language!, text);
    if (body === null) {
      const removal = id ? await findNoticeRemoval(env.DB,id) : null;
      if (removal?.reason === "updating") return unavailable(503);
      if (id && language && removal) return expiredNotice(id, language, text, removal);
      return unavailable(index ? 503 : 404);
    }
    const headers = archiveHeaders(text ? "text/plain" : "text/html");
    headers.set("X-Notice-Archive", "d1");
    const response = new Response(body, { headers });
    const base = new URL("/", url);
    if (text) return response;
    const versions = id ? await noticeVersions(env.DB,id) : [];
    const savedVersion = version ? versions.find(v => v.version_id === version[2]) : undefined;
    return renderArchiveHtml(response, new URL(index ? "/" : `/notices/${id}/${language}/`, base), base, language, versions, savedVersion);
  } catch (error) {
    console.error("Could not read the notice archive", error);
    return statusId ? publicationResponse(503) : unavailable(503);
  }
}
