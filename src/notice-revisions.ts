export interface NoticeRevision {
  id: string;
  observedAt: string;
  title: string;
  notify: boolean;
  beforeBodySha256?: string;
  afterBodySha256?: string;
  bodyChanged?: boolean;
}

export function parseNoticeRevision(value: unknown): NoticeRevision | null {
  if (!value || typeof value !== "object") return null;
  const revision = value as Partial<NoticeRevision>;
  if (typeof revision.id !== "string" || !/^[0-9a-f]{64}$/.test(revision.id) ||
      typeof revision.observedAt !== "string" ||
      !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z$/.test(revision.observedAt) ||
      !Number.isFinite(Date.parse(revision.observedAt)) || Date.parse(revision.observedAt) > Date.now() + 60_000 ||
      typeof revision.title !== "string" || !revision.title.trim() || revision.title.length > 600 ||
      (revision.notify !== undefined && typeof revision.notify !== "boolean")) return null;
  const {beforeBodySha256:before,afterBodySha256:after} = revision;
  if ((before !== undefined || after !== undefined) &&
      (typeof before !== "string" || !/^[0-9a-f]{64}$/.test(before) || typeof after !== "string" || !/^[0-9a-f]{64}$/.test(after))) return null;
  const bodyChanged = before !== undefined && after !== undefined ? before !== after : undefined;
  return { id: revision.id, observedAt: revision.observedAt, title: revision.title.trim(),
    beforeBodySha256:before,afterBodySha256:after,bodyChanged,notify:revision.notify === true && bodyChanged === true };
}

export function revisionNotification(title: string, observedAt: string): string {
  const date = new Date(Date.parse(observedAt) + 9 * 60 * 60 * 1000);
  const checked = Number.isFinite(date.getTime()) ? date.toISOString().slice(0, 16).replace("T", " ") : "확인 중";
  return `[공지 본문 변경 알림]\n${title}\n${checked}`;
}

export function sameDayRevision(published: unknown, observed: string, now = new Date().toISOString()): boolean {
  const day = (value: string) => {
    const stamp = Date.parse(value);
    return Number.isFinite(stamp) ? new Date(stamp + 9 * 3600_000).toISOString().slice(0,10) : null;
  };
  return typeof published === "string" && /^\d{4}-\d{2}-\d{2}$/.test(published) &&
    day(observed) === published && day(now) === published;
}

export async function suppressLateRevisionDeliveries(db: D1Database, now = new Date().toISOString()): Promise<void> {
  const allowed = `SELECT 1 FROM notice_revision_events r JOIN notices n ON n.notice_id=r.notice_id
    WHERE r.revision_id=revision_id AND r.notify_eligible=1 AND date(n.published_at)=date(r.observed_at,'+9 hours')
    AND date(r.observed_at,'+9 hours')=date(?1,'+9 hours')`;
  await db.batch([
    db.prepare(`UPDATE deliveries SET status='skipped',last_error='outside publication day'
      WHERE revision_id IS NOT NULL AND status='pending' AND NOT EXISTS(${allowed.replace('r.revision_id=revision_id','r.revision_id=deliveries.revision_id')})`).bind(now),
    db.prepare(`UPDATE discord_webhook_deliveries SET sent_at=?1,skip_reason='outside publication day'
      WHERE revision_id IS NOT NULL AND sent_at IS NULL AND NOT EXISTS(${allowed.replace('r.revision_id=revision_id','r.revision_id=discord_webhook_deliveries.revision_id')})`).bind(now),
  ]);
}

export function revisionPublicationStatements(
  db: D1Database, noticeId: string, digest: string, publishedDate: unknown, revision: NoticeRevision,
): D1PreparedStatement[] {
  const now = new Date().toISOString();
  const original = `https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&menuNo=205020&nttId=${noticeId}`;
  return [
    db.prepare(`INSERT INTO notices(notice_id,title,link,published_at,discovered_at)
      SELECT ?1,?2,?3,?4,?5 WHERE EXISTS(SELECT 1 FROM notice_documents WHERE notice_id=?1 AND digest=?6)
      ON CONFLICT(notice_id) DO UPDATE SET title=excluded.title,link=excluded.link,published_at=excluded.published_at`)
      // An archive-only parent must not look like a newly discovered RSS item.
      .bind(noticeId, revision.title, original, typeof publishedDate === "string" ? publishedDate : "", "1970-01-01T00:00:00.000Z", digest),
    db.prepare(`INSERT INTO notice_revision_events(revision_id,notice_id,observed_at,title,notify_eligible,body_changed)
      SELECT ?1,?2,?3,?4,CASE WHEN ?6=1 AND julianday(?3)>=julianday(
        COALESCE((SELECT value FROM bot_state WHERE key='revision_notifications_started_at'),?3)) THEN 1 ELSE 0 END,?7
      WHERE EXISTS(SELECT 1 FROM notice_documents WHERE notice_id=?2 AND digest=?5)
      AND NOT EXISTS(SELECT 1 FROM notice_expirations WHERE notice_id=?2)
      ON CONFLICT(revision_id) DO UPDATE SET body_changed=0,notify_eligible=0
      WHERE excluded.body_changed=0 AND notice_revision_events.body_changed<>0`)
      .bind(revision.id, noticeId, revision.observedAt, revision.title, digest,
        revision.notify && sameDayRevision(publishedDate,revision.observedAt,now) ? 1 : 0, revision.bodyChanged === false ? 0 : 1),
    db.prepare(`INSERT INTO deliveries(notice_id,chat_id,status,attempts,next_attempt_at,revision_id)
      SELECT ?1,s.chat_id,'pending',0,?2,?3 FROM subscribers s
      WHERE EXISTS(SELECT 1 FROM notice_revision_events WHERE revision_id=?3 AND queued_at IS NULL AND notify_eligible=1)
      ON CONFLICT(notice_id,chat_id) DO UPDATE SET status='pending',attempts=0,next_attempt_at=excluded.next_attempt_at,
      sent_at=NULL,last_error=NULL,revision_id=excluded.revision_id`)
      .bind(noticeId, now, revision.id),
    db.prepare(`INSERT INTO discord_webhook_deliveries(subscription_id,notice_id,attempts,next_attempt_at,revision_id)
      SELECT s.id,?1,0,?2,?3 FROM discord_webhook_subscriptions s WHERE s.approved_at IS NOT NULL
      AND EXISTS(SELECT 1 FROM notice_revision_events WHERE revision_id=?3 AND queued_at IS NULL AND notify_eligible=1)
      ON CONFLICT(subscription_id,notice_id) DO UPDATE SET attempts=0,next_attempt_at=excluded.next_attempt_at,
      sent_at=NULL,skip_reason=NULL,is_test=0,revision_id=excluded.revision_id`)
      .bind(noticeId, now, revision.id),
    // Mark suppressed revisions as consumed too: replay must not enable them.
    db.prepare("UPDATE notice_revision_events SET queued_at=?2 WHERE revision_id=?1 AND queued_at IS NULL")
      .bind(revision.id, now),
  ];
}
