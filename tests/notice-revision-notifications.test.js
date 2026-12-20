import { DatabaseSync } from "node:sqlite";
import { readFileSync, readdirSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { handleNoticePublication } from "../src/notice-storage";
import { revisionNotification, sameDayRevision, suppressLateRevisionDeliveries } from "../src/notice-revisions";
import { storeNoticeImage } from "../src/notice-images";
import { createHash } from "node:crypto";
import { discordNoticeMessage, processDiscordNotices } from "../src/discord";
import { findNoticeVersion, noticeVersions, renderNoticeVersions } from "../src/notice-versions";
import { serveNoticePage } from "../src/notice-pages";
import { sendTelegramMessage } from "../src/telegram";

vi.mock("../src/github-oidc", () => ({ isNoticePublisher: vi.fn(async () => true) }));
beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date("2026-12-10T01:00:00Z")); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

function database() {
  const sql = new DatabaseSync(":memory:");
  const directory = new URL("../migrations/", import.meta.url);
  for (const name of readdirSync(directory).filter(name => name.endsWith(".sql")).sort()) {
    sql.exec(readFileSync(new URL(name, directory), "utf8"));
  }
  const db = {
    sql, failQueue: false,
    prepare(query) {
      let values = [];
      const params = () => Object.fromEntries(values.map((value, i) => [String(i + 1), value instanceof ArrayBuffer ? Buffer.from(value) : value]));
      return {
        bind(...args) { values = args; return this; },
        async first() { return sql.prepare(query).get(params()) ?? null; },
        async all() { return { results:sql.prepare(query).all(params()) }; },
        async run() { return { meta:{changes:Number(sql.prepare(query).run(params()).changes)} }; },
        execute() {
          if (db.failQueue && query.includes("INSERT INTO discord_webhook_deliveries")) throw new Error("Queue unavailable");
          return { results: sql.prepare(query).all(params()) };
        },
      };
    },
    async batch(statements) {
      sql.exec("BEGIN");
      try { const results = statements.map(s => s.execute()); sql.exec("COMMIT"); return results; }
      catch (error) { sql.exec("ROLLBACK"); throw error; }
    },
  };
  sql.exec(`UPDATE bot_state SET value='2026-12-01T00:00:00Z' WHERE key='revision_notifications_started_at';
    INSERT INTO notices VALUES('73307','Original title','https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=73307','2026-12-09','2026-12-09T00:00:00Z');
    INSERT INTO notice_documents VALUES('73307','old','old-ko','old-en','old-ko-text','old-en-text');
    INSERT INTO subscribers VALUES('101','2026-12-01'),('102','2026-12-01');
    INSERT INTO deliveries(notice_id,chat_id,status,next_attempt_at,sent_at) VALUES('73307','101','sent','2026-12-09','2026-12-09'),('73307','102','sent','2026-12-09','2026-12-09');
    INSERT INTO discord_webhook_subscriptions(discord_user_id,channel_id,sealed_webhook,requested_at,notify_after,approved_at)
      VALUES('123456789012345671','123456789012345672','sealed','2026-12-01','2026-12-01','2026-12-01'),
      ('123456789012345673','123456789012345674','sealed-pending','2026-12-01','2026-12-01',NULL);
    INSERT INTO discord_webhook_deliveries(subscription_id,notice_id,next_attempt_at,sent_at) VALUES(1,'73307','2026-12-09','2026-12-09');`);
  return db;
}
const origin = "https://alerts.example.test";
const envFor = db => ({ DB:db, PUBLIC_BASE_URL:origin, NOTICE_WORKFLOW_REPOSITORY:"example/publisher" });
const request = payload => new Request(origin+"/internal/notice-publication", {method:"POST",body:JSON.stringify(payload)});
const payload = () => ({ kind:"document", id:"73307", digest:"a".repeat(64), publishedDate:"2026-12-10",
  koHtml:"updated-ko", enHtml:"updated-en", koText:"updated-ko-text", enText:"updated-en-text",
  revision:{id:"b".repeat(64),observedAt:"2026-12-10T00:00:00Z",title:"Microsoft 제품 보안 업데이트 권고",notify:true,
    beforeBodySha256:'1'.repeat(64),afterBodySha256:'2'.repeat(64)} });

describe("existing-notice revision notifications", () => {
  it("skips queued, new and revised notices on both platforms while paused, with no replay", async () => {
    const db = database();
    const pending = () => db.sql.prepare(`SELECT
      (SELECT COUNT(*) FROM deliveries WHERE status='pending') AS telegram,
      (SELECT COUNT(*) FROM discord_webhook_deliveries WHERE sent_at IS NULL) AS discord`).get();
    const queueNew = id => {
      db.sql.prepare("INSERT INTO notices VALUES(?, 'New','url','2026-12-10','2026-12-10')").run(id);
      db.sql.prepare("INSERT INTO deliveries(notice_id,chat_id,next_attempt_at) VALUES(?,'101','2026-12-10')").run(id);
      db.sql.prepare("INSERT INTO discord_webhook_deliveries(subscription_id,notice_id,next_attempt_at) VALUES(1,?,'2026-12-10')").run(id);
    };
    queueNew("73308");
    expect(pending()).toEqual({telegram:1, discord:1});
    db.sql.exec("INSERT OR REPLACE INTO bot_state(key,value) VALUES('notice_delivery_paused','1')");
    expect(pending()).toEqual({telegram:0, discord:0});
    queueNew("73309");
    expect((await handleNoticePublication(request(payload()),envFor(db))).status).toBe(200);
    expect(db.sql.prepare("SELECT ko_text FROM notice_documents").get().ko_text).toBe("updated-ko-text");
    expect(db.sql.prepare("SELECT COUNT(*) n FROM deliveries WHERE last_error='notice delivery paused'").get().n).toBe(4);
    expect(db.sql.prepare("SELECT COUNT(*) n FROM discord_webhook_deliveries WHERE skip_reason='notice delivery paused'").get().n).toBe(3);
    db.sql.exec("DELETE FROM bot_state WHERE key='notice_delivery_paused'");
    await handleNoticePublication(request(payload()),envFor(db));
    db.sql.exec("INSERT OR IGNORE INTO discord_webhook_deliveries(subscription_id,notice_id,next_attempt_at) VALUES(1,'73309','2026-12-10')");
    expect(pending()).toEqual({telegram:0, discord:0});
    queueNew("73310");
    expect(pending()).toEqual({telegram:1, discord:1});
    db.sql.close();
  });

  it("uses KST publication days and cancels pending corrections at midnight on both platforms", async () => {
    expect(sameDayRevision('2026-12-10','2026-12-10T14:59:59Z','2026-12-10T14:59:59Z')).toBe(true);
    expect(sameDayRevision('2026-12-10','2026-12-10T15:00:00Z','2026-12-10T15:00:00Z')).toBe(false);
    const db=database();
    await handleNoticePublication(request(payload()),envFor(db));
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE status='pending'").get().n).toBe(2);
    await suppressLateRevisionDeliveries(db,'2026-12-10T15:00:00Z');
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE status='pending'").get().n).toBe(0);
    expect(db.sql.prepare("SELECT skip_reason FROM discord_webhook_deliveries").get().skip_reason).toBe('outside publication day');
    db.sql.close();
  });

  it("uploads each original image once, serves unchanged bytes, and removes it with the notice", async () => {
    const db=database();const env=envFor(db);
    const bytes=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a7r8AAAAASUVORK5CYII=','base64');
    const hash=createHash('sha256').update(bytes).digest('hex');
    const image={kind:'image',id:'73307',digest:'e'.repeat(64),sha256:hash,contentType:'image/png',base64:bytes.toString('base64'),publishedDate:'2026-12-10'};
    expect((await handleNoticePublication(request(image),env)).status).toBe(200);
    await handleNoticePublication(request(image),env);
    expect(db.sql.prepare('SELECT COUNT(*) AS n FROM notice_images').get().n).toBe(1);
    expect(await storeNoticeImage(db,{...image,sha256:'f'.repeat(64)})).toBe(false);
    expect(await storeNoticeImage(db,{...image,contentType:'image/svg+xml'})).toBe(false);
    const response=await serveNoticePage(new URL('/notices/73307/images/'+hash+'.png',origin),env);
    expect(response.headers.get('Content-Type')).toBe('image/png');
    expect(Buffer.from(await response.arrayBuffer())).toEqual(bytes);
    db.sql.prepare("INSERT INTO notice_expirations(notice_id,published_date,expired_at,reason) VALUES('73307','2026-01-01','2026-12-10','withdrawn')").run();
    expect(db.sql.prepare('SELECT COUNT(*) AS n FROM notice_images').get().n).toBe(0);
    db.sql.close();
  });

  it("suppresses proven attachment-only revisions and hides their old version links, even after replay", async () => {
    const db=database();const env=envFor(db);db.sql.prepare('UPDATE notice_documents SET digest=?').run('3'.repeat(64));
    await handleNoticePublication(request(payload()),env);
    expect((await noticeVersions(db,'73307')).length).toBe(1);
    const nonBody=payload();nonBody.revision.beforeBodySha256=nonBody.revision.afterBodySha256;
    await handleNoticePublication(request(nonBody),env);
    expect(db.sql.prepare('SELECT body_changed,notify_eligible FROM notice_revision_events').get()).toEqual({body_changed:0,notify_eligible:0});
    expect(await noticeVersions(db,'73307')).toEqual([]);
    await handleNoticePublication(request(payload()),env);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE status='pending'").get().n).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM discord_webhook_deliveries WHERE sent_at IS NULL").get().n).toBe(0);
    db.sql.close();
  });

  it("requires proof of an actual body difference before enabling a notification", async () => {
    const db=database();const data=payload();delete data.revision.beforeBodySha256;delete data.revision.afterBodySha256;
    await handleNoticePublication(request(data),envFor(db));
    expect(db.sql.prepare('SELECT notify_eligible FROM notice_revision_events').get().notify_eligible).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE status='pending'").get().n).toBe(0);
    db.sql.close();
  });
  it("keeps the previous bilingual pair immutable before an edit and serves its UTF-8 downloads", async () => {
    const db=database();const env=envFor(db);const oldDigest='1'.repeat(64);
    db.sql.prepare("UPDATE notice_documents SET digest=?").run(oldDigest);
    await handleNoticePublication(request(payload()),env);
    const versions=await noticeVersions(db,'73307');
    expect(versions).toEqual([{version_id:oldDigest,replaced_at:'2026-12-10T00:00:00Z'}]);
    expect(await findNoticeVersion(db,'73307',oldDigest,'ko',true)).toBe('old-ko-text');
    expect(await findNoticeVersion(db,'73307',oldDigest,'en',true)).toBe('old-en-text');
    await handleNoticePublication(request(payload()),env);
    expect(await noticeVersions(db,'73307')).toEqual(versions);
    const download=await serveNoticePage(new URL(`/notices/73307/revisions/${oldDigest}/en/notice.txt`,origin),env);
    expect(download.status).toBe(200);
    expect(download.headers.get('Content-Type')).toContain('charset=utf-8');
    expect(await download.text()).toBe('old-en-text');
    expect(renderNoticeVersions('73307',versions,'ko')).toContain(`/revisions/${oldDigest}/ko/`);
    db.sql.close();
  });

  it("saves before a translation hold and removes old versions on verified withdrawal", async () => {
    const db=database();const env=envFor(db);
    db.sql.prepare("UPDATE notice_documents SET digest=?").run('1'.repeat(64));
    await handleNoticePublication(request({kind:'index',digest:'c'.repeat(64),html:'updating list',
      updating:[{id:'73307',at:'2026-12-10T00:00:00Z'}]}),env);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_documents").get().n).toBe(0);
    expect(await findNoticeVersion(db,'73307','1'.repeat(64),'ko',true)).toBe('old-ko-text');
    const held=await serveNoticePage(new URL(`/notices/73307/revisions/${'1'.repeat(64)}/ko/notice.txt`,origin),env);
    expect(held.status).toBe(503);
    await handleNoticePublication(request({kind:'index',digest:'d'.repeat(64),html:'withdrawn list',
      withdrawn:[{id:'73307',at:'2026-12-10T00:30:00Z',replacementId:null}]}),env);
    expect(await noticeVersions(db,'73307')).toEqual([]);
    const removed=await serveNoticePage(new URL(`/notices/73307/revisions/${'1'.repeat(64)}/ko/notice.txt`,origin),env);
    expect(removed.status).toBe(410);
    db.sql.close();
  });

  it("imports verified Git versions without queuing or altering current documents, and cannot overwrite them", async () => {
    const db=database();const env=envFor(db);
    const old={kind:'version',id:'73307',version:'1'.repeat(64),digest:'2'.repeat(64),replacedAt:'2026-12-10T00:00:00Z',
      publishedDate:'2026-12-09',koHtml:'prior-ko-html',enHtml:'prior-en-html',koText:'이전 국문',enText:'Previous English'};
    expect((await handleNoticePublication(request(old),env)).status).toBe(200);
    await handleNoticePublication(request({...old,koText:'overwrite attempt'}),env);
    expect(await findNoticeVersion(db,'73307',old.version,'ko',true)).toBe('이전 국문');
    expect(db.sql.prepare("SELECT ko_text FROM notice_documents").get().ko_text).toBe('old-ko-text');
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_revision_events").get().n).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE status='pending'").get().n).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM discord_webhook_deliveries WHERE sent_at IS NULL").get().n).toBe(0);
    expect((await handleNoticePublication(request({...old,version:'../invalid'}),env)).status).toBe(400);
    expect((await handleNoticePublication(request({...old,id:'missing'}),env)).status).toBe(400);
    expect((await handleNoticePublication(request({...old,enText:''}),env)).status).toBe(400);
    db.sql.close();
  });

  it("cleans up version contents at parent expiry and prevents their restoration", async () => {
    const db=database();const env=envFor(db);
    const old={kind:'version',id:'73307',version:'1'.repeat(64),digest:'2'.repeat(64),replacedAt:'2026-12-10T00:00:00Z',
      koHtml:'prior-ko-html',enHtml:'prior-en-html',koText:'prior-ko',enText:'prior-en'};
    await handleNoticePublication(request(old),env);
    await handleNoticePublication(request({kind:'index',digest:'d'.repeat(64),html:'retained list',
      expired:[{id:'73307',publishedDate:'2025-12-09'}]}),env);
    expect(await noticeVersions(db,'73307')).toEqual([]);
    await handleNoticePublication(request(old),env);
    expect(await noticeVersions(db,'73307')).toEqual([]);
    db.sql.close();
  });

  it("updates baseline documents without sending old changes or promoting their later replay", async () => {
    const db=database(); const env=envFor(db); const initial=payload();initial.revision.notify=false;
    await handleNoticePublication(request(initial),env);
    expect(db.sql.prepare("SELECT ko_html FROM notice_documents").get().ko_html).toBe("updated-ko");
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE status='pending'").get().n).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM discord_webhook_deliveries WHERE sent_at IS NULL").get().n).toBe(0);
    await handleNoticePublication(request(payload()),env);
    expect(db.sql.prepare("SELECT notify_eligible FROM notice_revision_events").get().notify_eligible).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE status='pending'").get().n).toBe(0);
    db.sql.close();
  });

  it("treats old publishers without baseline proof as non-notifying", async () => {
    const db=database();const data=payload();delete data.revision.notify;
    await handleNoticePublication(request(data),envFor(db));
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE status='pending'").get().n).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM discord_webhook_deliveries WHERE sent_at IS NULL").get().n).toBe(0);
    db.sql.close();
  });

  it("does not queue corrections observed before the activation cutoff", async () => {
    const db=database();
    db.sql.exec("UPDATE bot_state SET value='2026-12-10T00:30:00Z' WHERE key='revision_notifications_started_at'");
    await handleNoticePublication(request(payload()),envFor(db));
    expect(db.sql.prepare("SELECT notify_eligible FROM notice_revision_events").get().notify_eligible).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE status='pending'").get().n).toBe(0);
    db.sql.close();
  });

  it("guards against an older Worker directly requeueing a historical event", () => {
    const db=database();
    db.sql.exec(`INSERT INTO notice_revision_events(revision_id,notice_id,observed_at,title)
      VALUES('legacy','73307','2026-12-01','Old change');
      UPDATE deliveries SET status='pending',revision_id='legacy' WHERE chat_id='101';
      UPDATE discord_webhook_deliveries SET sent_at=NULL,revision_id='legacy' WHERE subscription_id=1;`);
    expect(db.sql.prepare("SELECT status,last_error FROM deliveries WHERE chat_id='101'").get())
      .toEqual({status:'skipped',last_error:'historical revision baseline'});
    expect(db.sql.prepare("SELECT skip_reason FROM discord_webhook_deliveries WHERE subscription_id=1").get().skip_reason)
      .toBe('historical revision baseline');
    db.sql.exec("UPDATE deliveries SET status='pending',revision_id=NULL WHERE chat_id='102'");
    expect(db.sql.prepare("SELECT status FROM deliveries WHERE chat_id='102'").get().status).toBe('pending');
    db.sql.close();
  });

  it("updates an older retained notice and its history without notifying", async () => {
    const db=database();const data=payload();data.publishedDate='2026-01-01';
    await handleNoticePublication(request(data),envFor(db));
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE status='pending'").get().n).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM discord_webhook_deliveries WHERE sent_at IS NULL").get().n).toBe(0);
    expect(db.sql.prepare("SELECT ko_text FROM notice_documents").get().ko_text).toBe('updated-ko-text');
    db.sql.close();
  });

  it("does not turn a silent archive update into a normal Discord old-notice broadcast", async () => {
    const db=database();const data=payload();data.id='74444';data.publishedDate='2026-01-01';data.revision.notify=false;
    const env={...envFor(db),DISCORD_CLIENT_ID:'123456789012345670',DISCORD_CLIENT_SECRET:'test-oauth-settings-secret',
      DISCORD_WEBHOOK_KEY:'11'.repeat(32),ADMIN_TELEGRAM_USER_ID:'100'};
    db.sql.exec("INSERT INTO bot_state VALUES('rss_initialized','2026-12-01T00:00:00Z')");
    await handleNoticePublication(request(data),env);
    expect(db.sql.prepare("SELECT discovered_at FROM notices WHERE notice_id='74444'").get().discovered_at)
      .toBe('1970-01-01T00:00:00.000Z');
    const network=vi.fn(()=>{throw new Error('Historical baseline must not send messages');});
    vi.stubGlobal('fetch',network);
    await processDiscordNotices(env);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM discord_webhook_deliveries WHERE notice_id='74444'").get().n).toBe(0);
    expect(network).not.toHaveBeenCalled();
    db.sql.close();
  });

  it("also suppresses the normal-broadcast path of an older archive publisher", () => {
    const db=database();
    db.sql.exec(`INSERT INTO notices VALUES('74444','Old archive','https://www.boho.or.kr/','2026-01-01','2026-12-10T00:00:00Z');
      INSERT INTO notice_revision_events(revision_id,notice_id,observed_at,title)
      VALUES('legacy-archive','74444','2026-12-10T00:00:00Z','Old archive');`);
    expect(db.sql.prepare("SELECT discovered_at FROM notices WHERE notice_id='74444'").get().discovered_at)
      .toBe('1970-01-01T00:00:00.000Z');
    db.sql.close();
  });

  it("stores both languages and queues only active subscriptions atomically", async () => {
    const db=database();
    expect((await handleNoticePublication(request(payload()),envFor(db))).status).toBe(200);
    expect(db.sql.prepare("SELECT ko_html,en_html FROM notice_documents").get()).toEqual({ko_html:"updated-ko",en_html:"updated-en"});
    const telegram=db.sql.prepare("SELECT status,revision_id FROM deliveries").all();
    expect(telegram).toHaveLength(2);
    expect(telegram.every(d=>d.status==="pending"&&d.revision_id==="b".repeat(64))).toBe(true);
    expect(db.sql.prepare("SELECT subscription_id,revision_id,sent_at FROM discord_webhook_deliveries").all())
      .toEqual([{subscription_id:1,revision_id:"b".repeat(64),sent_at:null}]);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_revision_events WHERE queued_at IS NOT NULL").get().n).toBe(1);
    db.sql.close();
  });

  it("does not requeue a sent revision on repeated document publication", async () => {
    const db=database(); const env=envFor(db);
    await handleNoticePublication(request(payload()),env);
    db.sql.exec("UPDATE deliveries SET status='sent',sent_at='2026-12-10'; UPDATE discord_webhook_deliveries SET sent_at='2026-12-10'");
    await handleNoticePublication(request(payload()),env);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE status='pending'").get().n).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM discord_webhook_deliveries WHERE sent_at IS NULL").get().n).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_revision_events").get().n).toBe(1);
    db.sql.close();
  });

  it("queues a later source change using the same notice ID and its latest revision", async () => {
    const db=database(); const env=envFor(db);
    await handleNoticePublication(request(payload()),env);
    const next=payload();next.digest="c".repeat(64);next.revision.id="d".repeat(64);next.revision.observedAt="2026-12-10T00:30:00Z";
    await handleNoticePublication(request(next),env);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notices").get().n).toBe(1);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_revision_events").get().n).toBe(2);
    expect(db.sql.prepare("SELECT revision_id FROM deliveries LIMIT 1").get().revision_id).toBe(next.revision.id);
    db.sql.close();
  });

  it("rolls back document changes and queue creation together on failure", async () => {
    const db=database(); db.failQueue=true;
    await expect(handleNoticePublication(request(payload()),envFor(db))).rejects.toThrow("Queue unavailable");
    expect(db.sql.prepare("SELECT ko_html FROM notice_documents").get().ko_html).toBe("old-ko");
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_revision_events").get().n).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_document_versions").get().n).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE status='sent'").get().n).toBe(2);
    db.sql.close();
  });

  it("does not overwrite a newer correction or send an older source revision again", async () => {
    const db=database();const env=envFor(db);
    await handleNoticePublication(request(payload()),env);
    const older=payload();older.digest="f".repeat(64);older.koHtml="stale-ko";
    older.revision.id="e".repeat(64);older.revision.observedAt="2026-12-09T23:00:00Z";
    expect(await (await handleNoticePublication(request(older),env)).json()).toEqual({ok:true,stale:true});
    expect(db.sql.prepare("SELECT ko_html FROM notice_documents").get().ko_html).toBe("updated-ko");
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_revision_events").get().n).toBe(1);
    db.sql.close();
  });

  it("rejects invalid revision metadata without changing published documents", async () => {
    const db=database();const data=payload();data.revision.observedAt="2099-01-01T00:00:00Z";
    expect((await handleNoticePublication(request(data),envFor(db))).status).toBe(400);
    expect(db.sql.prepare("SELECT ko_html FROM notice_documents").get().ko_html).toBe("old-ko");
    db.sql.close();
  });

  it("does not notify for a withdrawn notice that cannot be restored", async () => {
    const db=database();const env=envFor(db);
    expect((await handleNoticePublication(request({kind:"index",digest:"e".repeat(64),html:"current list",
      withdrawn:[{id:"73307",at:"2026-12-10T00:00:00Z",replacementId:null}]}),env)).status).toBe(200);
    await handleNoticePublication(request(payload()),env);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_documents").get().n).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM notice_revision_events").get().n).toBe(0);
    expect(db.sql.prepare("SELECT COUNT(*) AS n FROM deliveries WHERE status='pending'").get().n).toBe(0);
    db.sql.close();
  });

  it("uses the exact agreed wording and keeps the updated document buttons", () => {
    const text=revisionNotification("Microsoft 제품 보안 업데이트 권고","2026-12-10T00:00:00Z");
    expect(text).toBe("[공지 본문 변경 알림]\nMicrosoft 제품 보안 업데이트 권고\n2026-12-10 09:00");
    const message=discordNoticeMessage({PUBLIC_BASE_URL:origin},{title:"Microsoft 제품 보안 업데이트 권고",
      link:"https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=73307",published_at:"2026-12-09",
      discord_user_id:"123456789012345671",revision_id:"b".repeat(64),revision_observed_at:"2026-12-10T00:00:00Z"});
    expect(message.embeds[0].title).toBe("[공지 본문 변경 알림]\nMicrosoft 제품 보안 업데이트 권고");
    expect(message.embeds[0].description).toBe("2026-12-10 09:00");
    expect(message.content).toBeUndefined();
    expect(message.components[0].components.map(button=>button.url)).toContain(origin+"/notices/73307/ko/");
    expect(message.components[0].components.map(button=>button.url)).toContain(origin+"/notices/73307/en/");
  });

  it("bolds only the Telegram heading using entities without interpreting title markup", async () => {
    const network=vi.fn(async()=>Response.json({ok:true,result:{message_id:1}}));
    vi.stubGlobal('fetch',network);
    const message=revisionNotification('Example <b>literal</b> & product','2026-12-10T00:00:00Z');
    await sendTelegramMessage({TELEGRAM_BOT_TOKEN:'unit-test-token'},'101',message,[],{boldHeading:true});
    const body=JSON.parse(network.mock.calls[0][1].body);
    expect(body.text).toBe(message);
    expect(body.entities).toEqual([{type:'bold',offset:0,length:'[공지 본문 변경 알림]'.length}]);
    expect(body.parse_mode).toBeUndefined();
  });
});
