import { DatabaseSync } from "node:sqlite";
import { readFileSync, readdirSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { expiredNoticeBatch, expiredPublishedDate, retentionCutoff, retentionDay } from "../src/notice-retention";
import { handleNoticePublication } from "../src/notice-storage";
import { dispatchNoticePublication } from "../src/notice-dispatch";
import { serveNoticePage } from "../src/notice-pages";

vi.mock("../src/github-oidc", () => ({ isNoticePublisher: vi.fn(async () => true) }));
beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date("2026-12-04T01:00:00Z")); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

function database() {
  const sql = new DatabaseSync(":memory:");
  const directory = new URL("../migrations/", import.meta.url);
  for (const name of readdirSync(directory).filter(name => name.endsWith(".sql")).sort()) {
    sql.exec(readFileSync(new URL(name, directory), "utf8"));
  }
  const db = {
    sql, failIndex: false,
    prepare(query) {
      let values = [];
      return {
        bind(...args) { values = args; return this; },
        async first() { return sql.prepare(query).get(Object.fromEntries(values.map((value, i) => [String(i + 1), value]))) ?? null; },
        async run() { return sql.prepare(query).run(Object.fromEntries(values.map((value, i) => [String(i + 1), value]))); },
        execute() {
          if (db.failIndex && query.includes("INSERT INTO notice_archive_index")) throw new Error("Simulated failed publication");
          return { results: sql.prepare(query).all(Object.fromEntries(values.map((value, i) => [String(i + 1), value]))) };
        },
      };
    },
    async batch(statements) {
      sql.exec("BEGIN");
      try { const results = statements.map(statement => statement.execute()); sql.exec("COMMIT"); return results; }
      catch (error) { sql.exec("ROLLBACK"); throw error; }
    },
  };
  sql.exec(`INSERT INTO notice_documents VALUES ('111', 'old', 'ko-old', 'en-old', 'ko-text', 'en-text');
    INSERT INTO notice_documents VALUES ('222', 'current', 'ko-new', 'en-new', 'ko-text', 'en-text');
    INSERT INTO notices VALUES ('111', 'Old notice', 'https://www.boho.or.kr/', '2025-12-03', '2025-12-03');
    INSERT INTO subscribers VALUES ('1', '2025-01-01');
    INSERT INTO deliveries (notice_id,chat_id,status,next_attempt_at,sent_at) VALUES ('111','1','sent','2025-12-03','2025-12-03');
    INSERT INTO notice_archive_index VALUES (1, 'before', 'old list');`);
  return db;
}
const origin = "https://alerts.example.test";
const envFor = db => ({ DB:db, PUBLIC_BASE_URL:origin, NOTICE_WORKFLOW_REPOSITORY:"example/publisher" });
const request = payload => new Request(origin + "/internal/notice-publication", { method:"POST", body:JSON.stringify(payload) });
const expiry = () => ({ kind:"index", html:"retained list", digest:"a".repeat(64), expired:[{ id:"111", publishedDate:"2025-12-03" }] });

describe("one-year notice retention", () => {
  it("uses calendar years, Korea dates and a strict cutoff", () => {
    expect(retentionDay(new Date("2026-12-03T15:00:00Z"))).toBe("2026-12-04");
    expect(retentionCutoff("2024-02-29")).toBe("2023-02-28");
    expect(expiredPublishedDate("2025-12-03")).toBe(true);
    for (const date of ["2025-12-04", "2026-12-04", "2027-01-01", "", null, "2025-02-30", "2025-2-01"]) {
      expect(expiredPublishedDate(date)).toBe(false);
    }
    expect(expiredNoticeBatch([{ id:"111", publishedDate:"2025-12-04" }])).toBeNull();
    expect(expiredNoticeBatch([{ id:"../111", publishedDate:"2025-12-03" }])).toBeNull();
  });

  it("atomically removes both languages and replaces the list while keeping notification history", async () => {
    const db = database();
    const response = await handleNoticePublication(request(expiry()), envFor(db));
    expect(response.status).toBe(200);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_documents").get().n).toBe(1);
    expect(db.sql.prepare("SELECT notice_id FROM notice_documents").get().notice_id).toBe("222");
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notices").get().n).toBe(1);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries").get().n).toBe(1);
    expect(db.sql.prepare("SELECT html FROM notice_archive_index").get().html).toBe("retained list");
    expect(db.sql.prepare("SELECT value FROM bot_state WHERE key='notice_retention_day'").get().value).toBe("2026-12-04");
    const manifest = await handleNoticePublication(new Request(origin + "/internal/notice-publication"), envFor(db));
    expect(await manifest.json()).toMatchObject({ expired:["111"], retentionDay:"2026-12-04", documents:{ "222":"current" } });
    db.sql.close();
  });

  it("rolls back deletion and the completion date when publishing the list fails", async () => {
    const db = database(); db.failIndex = true;
    await expect(handleNoticePublication(request(expiry()), envFor(db))).rejects.toThrow("Simulated");
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_documents").get().n).toBe(2);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_expirations").get().n).toBe(0);
    expect(db.sql.prepare("SELECT value FROM bot_state WHERE key='notice_retention_day'").get()).toBeUndefined();
    db.sql.close();
  });

  it("rejects premature deletion and prevents stale publishers from restoring expired IDs", async () => {
    const db = database();
    const premature = expiry(); premature.expired[0].publishedDate = "2025-12-04";
    expect((await handleNoticePublication(request(premature), envFor(db))).status).toBe(400);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_documents").get().n).toBe(2);
    await handleNoticePublication(request(expiry()), envFor(db));
    const stale = { kind:"document", id:"111", digest:"b".repeat(64), koHtml:"old", enHtml:"old", koText:"old", enText:"old" };
    expect((await handleNoticePublication(request(stale), envFor(db))).status).toBe(200);
    expect(db.sql.prepare("SELECT 1 FROM notice_documents WHERE notice_id='111'").get()).toBeUndefined();
    expect((await handleNoticePublication(request({ ...stale, id:"333", publishedDate:"2025-12-03" }), envFor(db))).status).toBe(200);
    expect(db.sql.prepare("SELECT 1 FROM notice_documents WHERE notice_id='333'").get()).toBeUndefined();
    db.sql.close();
  });

  it("does not dispatch translation again for a retired notice, but still dispatches a new notice", async () => {
    const db = database(); await handleNoticePublication(request(expiry()), envFor(db));
    db.sql.exec("UPDATE notices SET discovered_at='2026-12-04T00:00:00.000Z' WHERE notice_id='111'");
    const network = vi.fn(async () => new Response(null, { status:204 }));
    vi.stubGlobal("fetch", network);
    const env = { ...envFor(db), NOTICE_WORKFLOW_TOKEN:"test-only" };
    await dispatchNoticePublication(env);
    expect(network).not.toHaveBeenCalled();
    db.sql.exec("INSERT INTO notices VALUES ('999','New notice','https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=999','2026-12-04','2026-12-04T00:00:00.000Z')");
    await dispatchNoticePublication(env);
    expect(network).toHaveBeenCalledOnce();
    expect(JSON.parse(network.mock.calls[0][1].body).inputs.notice_title).toBe("New notice");
    db.sql.close();
  });

  it("withdraws source documents atomically, blocks stale uploads and links only identical replacements", async () => {
    const db=database();
    db.sql.exec(`INSERT INTO subscribers VALUES ('2','2026-01-01');
      INSERT INTO deliveries(notice_id,chat_id,status,next_attempt_at) VALUES ('111','2','pending','2026-12-04');
      INSERT INTO discord_webhook_subscriptions(id,discord_user_id,channel_id,sealed_webhook,requested_at,notify_after,approved_at)
      VALUES (1,'123456789012345678','223456789012345678','test-only','2026-01-01','2026-01-01','2026-01-01');
      INSERT INTO discord_webhook_deliveries(subscription_id,notice_id,next_attempt_at) VALUES (1,'111','2026-12-04');`);
    const source={kind:"index",html:"current list",digest:"c".repeat(64),withdrawn:[{id:"111",at:"2026-12-04T00:00:00Z",replacementId:"222"}]};
    expect((await handleNoticePublication(request(source),envFor(db))).status).toBe(200);
    expect(db.sql.prepare("SELECT reason,replacement_id FROM notice_expirations WHERE notice_id='111'").get()).toMatchObject({reason:"withdrawn",replacement_id:"222"});
    const page=await serveNoticePage(new URL("/notices/111/ko/",origin),envFor(db));
    expect(page.status).toBe(410);const html=await page.text();expect(html).toContain("현재 제공되지 않는 공지");expect(html).toContain('/notices/222/ko/');
    const status=await serveNoticePage(new URL("/notices/111/status.json",origin),envFor(db));
    expect(await status.json()).toEqual({state:"withdrawn"});
    const stale={kind:"document",id:"111",digest:"d".repeat(64),koHtml:"ko",enHtml:"en",koText:"ko",enText:"en"};
    await handleNoticePublication(request(stale),envFor(db));
    expect(db.sql.prepare("SELECT 1 FROM notice_documents WHERE notice_id='111'").get()).toBeUndefined();
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notices").get().n).toBe(1);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries").get().n).toBe(2);
    expect(db.sql.prepare("SELECT status FROM deliveries WHERE chat_id='1'").get().status).toBe("sent");
    expect(db.sql.prepare("SELECT status FROM deliveries WHERE chat_id='2'").get().status).toBe("skipped");
    expect(db.sql.prepare("SELECT skip_reason FROM discord_webhook_deliveries").get().skip_reason).toBe("source withdrawn");
    await handleNoticePublication(request({...stale,restoreWithdrawnAt:"2026-12-04T00:01:00Z"}),envFor(db));
    expect(db.sql.prepare("SELECT 1 FROM notice_documents WHERE notice_id='111'").get()).toBeDefined();
    expect(db.sql.prepare("SELECT 1 FROM notice_expirations WHERE notice_id='111'").get()).toBeUndefined();
    expect(db.sql.prepare("SELECT status FROM deliveries WHERE chat_id='2'").get().status).toBe("pending");
    expect(db.sql.prepare("SELECT sent_at,skip_reason FROM discord_webhook_deliveries").get()).toMatchObject({sent_at:null,skip_reason:null});
    db.sql.close();
  });

  it("holds changed source pages, blocks stale translations and restores both languages together", async () => {
    const db=database();
    db.sql.exec("INSERT INTO notices VALUES('222','Current notice','https://www.boho.or.kr/','2026-12-04','2026-12-04'); INSERT INTO deliveries(notice_id,chat_id,status,next_attempt_at) VALUES('222','1','pending','2026-12-04');");
    const held={kind:"index",html:"verified list only",digest:"e".repeat(64),updating:[{id:"222",at:"2026-12-04T00:00:00.100Z"}]};
    expect((await handleNoticePublication(request(held),envFor(db))).status).toBe(200);
    expect(db.sql.prepare("SELECT 1 FROM notice_documents WHERE notice_id='222'").get()).toBeUndefined();
    expect(db.sql.prepare("SELECT status FROM deliveries WHERE notice_id='222'").get().status).toBe("pending");
    const page=await serveNoticePage(new URL("/notices/222/ko/",origin),envFor(db));
    expect(page.status).toBe(503);expect(await page.text()).toContain("공지 문서를 준비");
    const status=await serveNoticePage(new URL("/notices/222/status.json",origin),envFor(db));
    expect(status.status).toBe(404);expect(await status.json()).toEqual({state:"pending"});
    const manifest=await handleNoticePublication(new Request(origin+"/internal/notice-publication"),envFor(db));
    expect(await manifest.json()).toMatchObject({expired:[],updating:{"222":"2026-12-04T00:00:00.100Z"}});
    const stale={kind:"document",id:"222",digest:"f".repeat(64),koHtml:"new-ko",enHtml:"new-en",koText:"new-ko-text",enText:"new-en-text"};
    await handleNoticePublication(request(stale),envFor(db));
    expect(db.sql.prepare("SELECT 1 FROM notice_documents WHERE notice_id='222'").get()).toBeUndefined();
    await handleNoticePublication(request({...stale,restoreWithdrawnAt:"2026-12-04T00:00:00.099Z"}),envFor(db));
    expect(db.sql.prepare("SELECT 1 FROM notice_documents WHERE notice_id='222'").get()).toBeUndefined();
    expect((await handleNoticePublication(request({...stale,enText:"",restoreWithdrawnAt:"2026-12-04T00:00:00.101Z"}),envFor(db))).status).toBe(400);
    await handleNoticePublication(request({...stale,restoreWithdrawnAt:"2026-12-04T00:00:00.101Z"}),envFor(db));
    expect(db.sql.prepare("SELECT ko_html,en_html FROM notice_documents WHERE notice_id='222'").get()).toMatchObject({ko_html:"new-ko",en_html:"new-en"});
    expect(db.sql.prepare("SELECT 1 FROM notice_expirations WHERE notice_id='222'").get()).toBeUndefined();
    expect(db.sql.prepare("SELECT status FROM deliveries WHERE notice_id='111'").get().status).toBe("sent");
    db.sql.close();
  });

  it("rejects contradictory source states and allows retention to supersede a temporary update hold", async () => {
    const db=database();const at="2026-12-04T00:00:00Z";
    const held={kind:"index",html:"list",digest:"e".repeat(64),updating:[{id:"111",at}]};
    expect((await handleNoticePublication(request({...held,withdrawn:[{id:"111",at,replacementId:null}]}),envFor(db))).status).toBe(400);
    expect((await handleNoticePublication(request({...held,updating:[{id:"../111",at}]}),envFor(db))).status).toBe(400);
    await handleNoticePublication(request(held),envFor(db));await handleNoticePublication(request(expiry()),envFor(db));
    expect(db.sql.prepare("SELECT reason FROM notice_expirations WHERE notice_id='111'").get().reason).toBe("retention");
    db.sql.close();
  });

  it("returns an expiry page, source link and 410 for both languages, downloads and status without polling", async () => {
    const db = database(); await handleNoticePublication(request(expiry()), envFor(db));
    for (const language of ["ko", "en"]) {
      const page = await serveNoticePage(new URL(`/notices/111/${language}/`, origin), envFor(db));
      expect(page.status).toBe(410);
      const html = await page.text();
      expect(html).toContain(language === "ko" ? "보관기간이 만료" : "This notice has expired");
      expect(html).toContain("nttId=111");
      expect(html).not.toContain("notice-status.js");
      const download = await serveNoticePage(new URL(`/notices/111/${language}/notice.txt`, origin), envFor(db));
      expect(download.status).toBe(410);
      expect(await download.text()).toContain("nttId=111");
    }
    const status = await serveNoticePage(new URL("/notices/111/status.json", origin), envFor(db));
    expect(status.status).toBe(410); expect(await status.json()).toEqual({ state:"expired" });
    const pending = await serveNoticePage(new URL("/notices/999/ko/", origin), envFor(db));
    expect(pending.status).toBe(404); expect(await pending.text()).toContain("notice-status.js");
    db.sql.close();
  });
});
