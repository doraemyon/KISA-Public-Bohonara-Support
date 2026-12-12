export interface NoticeRevision {
  id: string;
  observedAt: string;
  title: string;
  notify: boolean;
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
  return { id: revision.id, observedAt: revision.observedAt, title: revision.title.trim(), notify: revision.notify === true };
}

export function revisionNotification(title: string, observedAt: string): string {
  const date = new Date(Date.parse(observedAt) + 9 * 60 * 60 * 1000);
  const checked = Number.isFinite(date.getTime()) ? date.toISOString().slice(0, 16).replace("T", " ") + " KST" : "확인 중";
  return `[기존 공지 내용 수정]\n${title}\n앞서 안내드린 공지의 원문 내용이 변경되어 다시 안내드립니다.\n변경 확인: ${checked}`;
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
    db.prepare(`INSERT INTO notice_revision_events(revision_id,notice_id,observed_at,title,notify_eligible)
      SELECT ?1,?2,?3,?4,CASE WHEN ?6=1 AND julianday(?3)>=julianday(
        COALESCE((SELECT value FROM bot_state WHERE key='revision_notifications_started_at'),?3)) THEN 1 ELSE 0 END
      WHERE EXISTS(SELECT 1 FROM notice_documents WHERE notice_id=?2 AND digest=?5)
      AND NOT EXISTS(SELECT 1 FROM notice_expirations WHERE notice_id=?2)
      ON CONFLICT(revision_id) DO NOTHING`)
      .bind(revision.id, noticeId, revision.observedAt, revision.title, digest, revision.notify ? 1 : 0),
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
