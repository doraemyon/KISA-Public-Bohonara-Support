import { publicSiteUrl } from "./config";
import { isNoticePublisher } from "./github-oidc";
import { expiredNoticeBatch, expiredPublishedDate, retentionDay } from "./notice-retention";
import { sourceWithdrawals, sourceRefreshes } from "./notice-source";
import { parseNoticeRevision, revisionPublicationStatements } from "./notice-revisions";
import type { Env } from "./types";
import { storeNoticeImage } from "./notice-images";

const MAX_PUBLICATION_BYTES = 1_800_000;
const DOCUMENT_COLUMNS = {
  ko: { html: "ko_html", text: "ko_text" },
  en: { html: "en_html", text: "en_text" },
} as const;

export type NoticeLanguage = keyof typeof DOCUMENT_COLUMNS;

export async function findNoticeIndex(db: D1Database): Promise<string | null> {
  const row = await db.prepare("SELECT html FROM notice_archive_index WHERE id = 1").first<{ html: string }>();
  return row?.html ?? null;
}

export async function hasNoticeDocument(db: D1Database, noticeId: string): Promise<boolean> {
  return Boolean(await db.prepare(
    "SELECT 1 FROM notice_documents WHERE notice_id = ?1",
  ).bind(noticeId).first());
}

export async function findNoticeDocument(
  db: D1Database, noticeId: string, language: NoticeLanguage, plain: boolean,
): Promise<string | null> {
  const column = DOCUMENT_COLUMNS[language][plain ? "text" : "html"];
  const row = await db.prepare(
    `SELECT ${column} AS body FROM notice_documents WHERE notice_id = ?1`,
  ).bind(noticeId).first<{ body: string }>();
  return row?.body ?? null;
}

function json(body: unknown, status = 200): Response {
  return Response.json(body, { status, headers: { "Cache-Control": "no-store" } });
}

async function readPublication(request: Request): Promise<unknown> {
  const reader = request.body?.getReader();
  if (!reader) return null;
  const decoder = new TextDecoder();
  let bytes = 0;
  let body = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    bytes += value.byteLength;
    if (bytes > MAX_PUBLICATION_BYTES) {
      await reader.cancel();
      return null;
    }
    body += decoder.decode(value, { stream: true });
  }
  return JSON.parse(body + decoder.decode());
}

function nonempty(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

export async function handleNoticePublication(request: Request, env: Env): Promise<Response> {
  const repository = env.NOTICE_WORKFLOW_REPOSITORY;
  const site = publicSiteUrl(env);
  if (!repository || !site) return json({ ok: false }, 404);
  const audience = new URL("/internal/notice-publication", site).href;
  if (!await isNoticePublisher(request, repository, audience)) return json({ ok: false }, 401);

  if (request.method === "GET") {
    const [index, documents, expired, retention, versions, images] = await env.DB.batch<{ notice_id: string; digest: string; value: string; reason:string; expired_at:string; replaced_at:string; sha256:string }>([
      env.DB.prepare("SELECT digest FROM notice_archive_index WHERE id = 1"),
      env.DB.prepare("SELECT notice_id, digest FROM notice_documents"),
      env.DB.prepare("SELECT notice_id,reason,expired_at FROM notice_expirations"),
      env.DB.prepare("SELECT value FROM bot_state WHERE key = 'notice_retention_day'"),
      env.DB.prepare("SELECT notice_id,replaced_at FROM notice_document_versions"),
      env.DB.prepare("SELECT notice_id,sha256 FROM notice_images"),
    ]);
    return json({
      index: index.results[0]?.digest ?? "",
      expired: expired.results.filter(row => row.reason === "retention").map(row => row.notice_id),
      withdrawn: Object.fromEntries(expired.results.filter(row => row.reason === "withdrawn").map(row => [row.notice_id,row.expired_at])),
      updating: Object.fromEntries(expired.results.filter(row => row.reason === "updating").map(row => [row.notice_id,row.expired_at])),
      retentionDay: retention.results[0]?.value ?? "",
      documents: Object.fromEntries(documents.results.map((row) => [row.notice_id, row.digest])),
      versions: versions.results.map(row => `${row.notice_id}:${row.replaced_at}`),
      images: images.results.map(row => `${row.notice_id}:${row.sha256}`),
    });
  }
  if (request.method !== "POST") return json({ ok: false }, 405);

  let payload: unknown;
  try {
    payload = await readPublication(request);
  } catch {
    return json({ ok: false }, 400);
  }
  if (!payload || typeof payload !== "object") return json({ ok: false }, 400);
  const record = payload as Record<string, unknown>;
  const { digest } = record;
  if (typeof digest !== "string" || !/^[0-9a-f]{64}$/.test(digest)) return json({ ok: false }, 400);

  if (record.kind === "image") {
    if (expiredPublishedDate(record.publishedDate)) return json({ok:true,expired:true});
    return json({ok:await storeNoticeImage(env.DB,record)}, 200);
  } else if (record.kind === "index" && nonempty(record.html)) {
    const index = env.DB.prepare(
      `INSERT INTO notice_archive_index (id, digest, html) VALUES (1, ?1, ?2)
       ON CONFLICT (id) DO UPDATE SET digest = excluded.digest, html = excluded.html
       WHERE notice_archive_index.digest <> excluded.digest`,
    ).bind(digest, record.html);
    if (record.expired !== undefined || record.withdrawn !== undefined || record.updating !== undefined) {
      const expired = expiredNoticeBatch(record.expired ?? []);
      const withdrawn = sourceWithdrawals(record.withdrawn ?? []);
      const updating = sourceRefreshes(record.updating ?? []);
      if (!expired || !withdrawn || !updating) return json({ ok: false }, 400);
      const updatingIds = new Set(updating.map(item => item.id));
      if (withdrawn.some(item => updatingIds.has(item.id))) return json({ok:false},400);
      const encoded = JSON.stringify(expired);
      const source = JSON.stringify(withdrawn);
      // D1 batch is atomic: expiry records, deletion and the public index advance together.
      // Sent records stay intact; only unsent withdrawn notices are suppressed.
      await env.DB.batch([
        // Capture the last published pair before the translation hold deletes it.
        env.DB.prepare(`INSERT INTO notice_document_versions(notice_id,version_id,replaced_at,ko_html,en_html,ko_text,en_text)
          SELECT d.notice_id,d.digest,json_extract(j.value,'$.at'),d.ko_html,d.en_html,d.ko_text,d.en_text
          FROM notice_documents d JOIN json_each(?1) j ON d.notice_id=json_extract(j.value,'$.id')
          WHERE NOT EXISTS(SELECT 1 FROM notice_expirations e WHERE e.notice_id=d.notice_id AND e.reason<>'updating')
          ON CONFLICT DO NOTHING`).bind(JSON.stringify(updating)),
        env.DB.prepare(`INSERT INTO notice_expirations (notice_id, published_date, expired_at)
          SELECT json_extract(value, '$.id'), json_extract(value, '$.publishedDate'), ?2
          FROM json_each(?1) WHERE true ON CONFLICT (notice_id) DO UPDATE SET
          published_date=excluded.published_date,expired_at=excluded.expired_at,reason='retention',replacement_id=NULL
          WHERE notice_expirations.reason='updating'`)
          .bind(encoded, new Date().toISOString()),
        env.DB.prepare(`INSERT INTO notice_expirations (notice_id,published_date,expired_at,reason,replacement_id)
          SELECT json_extract(value,'$.id'),'',json_extract(value,'$.at'),'withdrawn',json_extract(value,'$.replacementId')
          FROM json_each(?1) WHERE true ON CONFLICT(notice_id) DO UPDATE SET expired_at=excluded.expired_at,
          replacement_id=excluded.replacement_id,reason='withdrawn' WHERE notice_expirations.reason IN ('withdrawn','updating') AND julianday(notice_expirations.expired_at) < julianday(excluded.expired_at)`).bind(source),
        env.DB.prepare(`INSERT INTO notice_expirations(notice_id,published_date,expired_at,reason)
          SELECT json_extract(value,'$.id'),'',json_extract(value,'$.at'),'updating' FROM json_each(?1) WHERE true
          ON CONFLICT(notice_id) DO UPDATE SET expired_at=excluded.expired_at,reason='updating',replacement_id=NULL
          WHERE notice_expirations.reason IN ('withdrawn','updating') AND julianday(notice_expirations.expired_at) < julianday(excluded.expired_at)`).bind(JSON.stringify(updating)),
        env.DB.prepare(`DELETE FROM notice_documents WHERE notice_id IN (SELECT json_extract(value,'$.id') FROM json_each(?1))`).bind(JSON.stringify(updating)),
        env.DB.prepare(`DELETE FROM notice_documents WHERE notice_id IN
          (SELECT json_extract(value,'$.id') FROM json_each(?1) UNION SELECT json_extract(value,'$.id') FROM json_each(?2))`).bind(encoded,source),
        env.DB.prepare(`UPDATE deliveries SET status='skipped',sent_at=?2,last_error='source withdrawn'
          WHERE status='pending' AND notice_id IN (SELECT json_extract(value,'$.id') FROM json_each(?1))`)
          .bind(source,new Date().toISOString()),
        env.DB.prepare(`UPDATE discord_webhook_deliveries SET sent_at=?2,skip_reason='source withdrawn'
          WHERE sent_at IS NULL AND notice_id IN (SELECT json_extract(value,'$.id') FROM json_each(?1))`)
          .bind(source,new Date().toISOString()),
        index,
        env.DB.prepare(`INSERT INTO bot_state (key, value) VALUES ('notice_retention_day', ?1)
          ON CONFLICT (key) DO UPDATE SET value = excluded.value`).bind(retentionDay()),
      ]);
    } else {
      await index.run();
    }
  } else if (record.kind === "version") {
    // Historical imports are data-only. They never touch delivery queues/events.
    const { id, version, replacedAt, koHtml, enHtml, koText, enText } = record;
    if (typeof id !== "string" || !/^\d{1,20}$/.test(id) ||
        typeof version !== "string" || !/^[0-9a-f]{64}$/.test(version) ||
        !parseNoticeRevision({id:version,observedAt:replacedAt,title:"Saved version"}) ||
        !nonempty(koHtml) || !nonempty(enHtml) || !nonempty(koText) || !nonempty(enText)) return json({ok:false},400);
    if (expiredPublishedDate(record.publishedDate)) return json({ok:true,expired:true});
    await env.DB.prepare(`INSERT INTO notice_document_versions(notice_id,version_id,replaced_at,ko_html,en_html,ko_text,en_text)
      SELECT ?1,?2,?3,?4,?5,?6,?7
      WHERE (EXISTS(SELECT 1 FROM notice_documents WHERE notice_id=?1) OR EXISTS(SELECT 1 FROM notice_expirations WHERE notice_id=?1 AND reason='updating'))
      AND NOT EXISTS(SELECT 1 FROM notice_expirations WHERE notice_id=?1 AND reason<>'updating')
      ON CONFLICT DO NOTHING`).bind(id,version,replacedAt,koHtml,enHtml,koText,enText).run();
  } else if (record.kind === "document") {
    const { id, koHtml, enHtml, koText, enText } = record;
    const revision = parseNoticeRevision(record.revision);
    if (record.revision !== undefined && !revision) return json({ ok: false }, 400);
    if (typeof id !== "string" || !/^\d{1,20}$/.test(id) ||
        !nonempty(koHtml) || !nonempty(enHtml) || !nonempty(koText) || !nonempty(enText)) {
      return json({ ok: false }, 400);
    }
    if (expiredPublishedDate(record.publishedDate)) return json({ ok: true, expired: true });
    if (revision) {
      const latest = await env.DB.prepare(
        "SELECT observed_at FROM notice_revision_events WHERE notice_id=?1 ORDER BY julianday(observed_at) DESC LIMIT 1",
      ).bind(id).first<{ observed_at: string }>();
      if (latest && Date.parse(latest.observed_at) > Date.parse(revision.observedAt)) {
        return json({ ok: true, stale: true });
      }
    }
    // Both languages and downloads become visible together in a single statement.
    // A stale publisher cannot resurrect an ID already retired by the daily cleanup.
    const document = env.DB.prepare(
      `INSERT INTO notice_documents (notice_id, digest, ko_html, en_html, ko_text, en_text)
       SELECT ?1, ?2, ?3, ?4, ?5, ?6
       WHERE NOT EXISTS (SELECT 1 FROM notice_expirations WHERE notice_id = ?1)
       ON CONFLICT (notice_id) DO UPDATE SET digest = excluded.digest,
         ko_html = excluded.ko_html, en_html = excluded.en_html,
         ko_text = excluded.ko_text, en_text = excluded.en_text
       WHERE notice_documents.digest <> excluded.digest`,
    ).bind(id, digest, koHtml, enHtml, koText, enText);
    const restored = record.restoreWithdrawnAt;
    const statements: D1PreparedStatement[] = [];
    if (revision?.bodyChanged === true) statements.push(env.DB.prepare(`INSERT INTO notice_document_versions(notice_id,version_id,replaced_at,ko_html,en_html,ko_text,en_text)
      SELECT notice_id,digest,?2,ko_html,en_html,ko_text,en_text FROM notice_documents
      WHERE notice_id=?1 AND (ko_text<>?3 OR en_text<>?4)
      AND NOT EXISTS(SELECT 1 FROM notice_revision_events WHERE revision_id=?5)
      AND NOT EXISTS(SELECT 1 FROM notice_expirations WHERE notice_id=?1)
      ON CONFLICT DO NOTHING`).bind(id,revision.observedAt,koText,enText,revision.id));
    if (typeof restored === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z$/.test(restored) &&
        Number.isFinite(Date.parse(restored)) && Date.parse(restored) <= Date.now()+60000) {
      statements.push(
        env.DB.prepare("DELETE FROM notice_expirations WHERE notice_id=?1 AND reason IN ('withdrawn','updating') AND julianday(expired_at) < julianday(?2)").bind(id,restored),
        document,
        env.DB.prepare(`UPDATE deliveries SET status='pending',sent_at=NULL,last_error=NULL,next_attempt_at=?2
          WHERE notice_id=?1 AND status='skipped' AND last_error='source withdrawn'
          AND NOT EXISTS(SELECT 1 FROM notice_expirations WHERE notice_id=?1)`)
          .bind(id,new Date().toISOString()),
        env.DB.prepare(`UPDATE discord_webhook_deliveries SET sent_at=NULL,skip_reason=NULL,next_attempt_at=?2
          WHERE notice_id=?1 AND skip_reason='source withdrawn'
          AND NOT EXISTS(SELECT 1 FROM notice_expirations WHERE notice_id=?1)`)
          .bind(id,new Date().toISOString()),
      );
    } else statements.push(document);
    if (revision) statements.push(...revisionPublicationStatements(env.DB, id, digest, record.publishedDate, revision));
    await env.DB.batch(statements);
  } else {
    return json({ ok: false }, 400);
  }
  return json({ ok: true });
}
