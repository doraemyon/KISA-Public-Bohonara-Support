-- Preserve history while allowing only changes on the original publication day (KST).
CREATE TRIGGER revision_same_day_insert AFTER INSERT ON notice_revision_events
WHEN NEW.notify_eligible=1 AND NOT EXISTS(
  SELECT 1 FROM notices n WHERE n.notice_id=NEW.notice_id
  AND date(n.published_at)=date(NEW.observed_at,'+9 hours'))
BEGIN UPDATE notice_revision_events SET notify_eligible=0 WHERE revision_id=NEW.revision_id; END;
CREATE TRIGGER revision_same_day_update AFTER UPDATE OF notify_eligible ON notice_revision_events
WHEN NEW.notify_eligible=1 AND NOT EXISTS(
  SELECT 1 FROM notices n WHERE n.notice_id=NEW.notice_id
  AND date(n.published_at)=date(NEW.observed_at,'+9 hours'))
BEGIN UPDATE notice_revision_events SET notify_eligible=0 WHERE revision_id=NEW.revision_id; END;
UPDATE notice_revision_events SET notify_eligible=0 WHERE notify_eligible=1 AND NOT EXISTS(
  SELECT 1 FROM notices n WHERE n.notice_id=notice_revision_events.notice_id
  AND date(n.published_at)=date(notice_revision_events.observed_at,'+9 hours')
  AND date(notice_revision_events.observed_at,'+9 hours')=date('now','+9 hours'));
UPDATE deliveries SET status='skipped',last_error='outside publication day'
WHERE revision_id IS NOT NULL AND status='pending'
AND NOT EXISTS(SELECT 1 FROM notice_revision_events r WHERE r.revision_id=deliveries.revision_id AND r.notify_eligible=1);
UPDATE discord_webhook_deliveries SET sent_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),skip_reason='outside publication day'
WHERE revision_id IS NOT NULL AND sent_at IS NULL
AND NOT EXISTS(SELECT 1 FROM notice_revision_events r WHERE r.revision_id=discord_webhook_deliveries.revision_id AND r.notify_eligible=1);
