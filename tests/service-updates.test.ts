import { afterEach, describe, expect, it, vi } from "vitest";
import worker from "../src/index";
import { renderSiteHeader } from "../src/site-header";
import type { Env } from "../src/types";

const origin = "https://example.test";
const database = vi.fn(() => { throw new Error("Updates must not access D1"); });
const outbound = vi.fn(() => { throw new Error("Updates must not send requests"); });
const waitUntil = vi.fn();

async function request(path: string, method = "GET") {
  vi.stubGlobal("fetch", outbound);
  const env = { PUBLIC_BASE_URL: origin, DB: { prepare: database, batch: database } } as unknown as Env;
  return worker.fetch(new Request(origin + path, { method }), env, { waitUntil } as unknown as ExecutionContext);
}

describe("web-only service updates", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    expect(database).not.toHaveBeenCalled();
    expect(outbound).not.toHaveBeenCalled();
    expect(waitUntil).not.toHaveBeenCalled();
  });

  it("links from signup and security notices to a separate searchable board", async () => {
    for (const link of ["archive", "subscribe"] as const) {
      expect(renderSiteHeader("보안공지", "/", { link })).toContain('href="/updates/"');
    }
    const response = await request("/updates/");
    expect(response.status).toBe(200);
    expect(response.headers.get("Content-Type")).toContain("text/html");
    expect(response.headers.get("X-Notice-Archive")).toBeNull();
    const page = await response.text();
    expect(page).toContain("서비스 업데이트");
    expect(page).toContain('id="notice-search"');
    expect(page).toContain('href="/updates/1/ko/"');
    expect(page).toContain('href="/updates/1/en/"');
    expect(page).toContain('href="/notices/"');
    expect(page).toContain('data-theme-toggle');
  });

  it.each([false, true])("uses a labelled outline bell with no visible text (English: %s)", english => {
    const header = renderSiteHeader("Notice", "/notices/", { link: "subscribe", english });
    const bell = header.match(/<a [^>]*href="\/updates\/"[^>]*>[\s\S]*?<\/a>/)?.[0] ?? "";
    const label = english ? "Service updates" : "서비스 업데이트";
    expect(bell).toContain(`aria-label="${label}"`);
    expect(bell).toContain(`title="${label}"`);
    expect(bell).toContain('fill="none" stroke="currentColor"');
    expect(bell.replace(/<[^>]+>/g, "").trim()).toBe("");
  });

  it.each(["ko", "en"])("serves the Excel update in %s with navigation and no delivery side effects", async lang => {
    const result = await request(`/updates/1/${lang}/`);
    expect(result.status).toBe(200);
    const page = await result.text();
    expect(page).toContain(`<html lang="${lang}">`);
    expect(page).toContain('datetime="2026-12-21"');
    expect(page).toContain(lang === "ko" ? "30행 이상" : "30 data rows");
    expect(page).toContain(lang === "ko" ? "첨부파일 사용" : "Use attachment");
    expect(page).toContain(lang === "ko" ? "엑셀용 XML 복사" : "Copy Excel XML");
    expect(page).toContain(`href="/updates/1/${lang === "ko" ? "en" : "ko"}/"`);
    expect(page).toContain('href="/updates/"');
    expect(page).not.toContain("/preview/");
  });

  it("normalizes valid links and rejects unknown posts and write requests", async () => {
    for (const path of ["/updates", "/updates/1/ko"]) {
      const response = await request(path);
      expect(response.status).toBe(308);
      expect(response.headers.get("Location")).toBe(path + "/");
    }
    for (const path of ["/updates/1000000/ko/", "/updates/1/fr/", "/updates/1/status.json"]) {
      expect((await request(path)).status).toBe(404);
    }
    expect((await request("/updates/1/ko/", "POST")).status).toBe(404);
  });
});
