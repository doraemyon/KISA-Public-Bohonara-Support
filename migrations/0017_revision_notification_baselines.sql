-- Existing detections were made without a current-source baseline. Keep their
-- history, but do not send pending or subsequently replayed historical alerts.
ALTER TABLE notice_revision_events ADD COLUMN notify_eligible INTEGER NOT NULL DEFAULT 0
  CHECK (notify_eligible IN (0,1));

INSERT INTO bot_state(key,value)
VALUES('revision_notifications_started_at',strftime('%Y-%m-%dT%H:%M:%fZ','now'))
ON CONFLICT(key) DO NOTHING;

UPDATE deliveries SET status='skipped',last_error='historical revision baseline'
WHERE revision_id IS NOT NULL AND status='pending';
UPDATE discord_webhook_deliveries
SET sent_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),skip_reason='historical revision baseline'
WHERE revision_id IS NOT NULL AND sent_at IS NULL;

-- Enforce the baseline policy even while an older publisher/Worker is running.
CREATE TRIGGER revision_telegram_insert_guard AFTER INSERT ON deliveries
WHEN NEW.revision_id IS NOT NULL AND NEW.status='pending'
 AND NOT EXISTS(SELECT 1 FROM notice_revision_events WHERE revision_id=NEW.revision_id AND notify_eligible=1)
BEGIN
 UPDATE deliveries SET status='skipped',last_error='historical revision baseline'
 WHERE notice_id=NEW.notice_id AND chat_id=NEW.chat_id;
END;
CREATE TRIGGER revision_telegram_update_guard AFTER UPDATE ON deliveries
WHEN NEW.revision_id IS NOT NULL AND NEW.status='pending'
 AND NOT EXISTS(SELECT 1 FROM notice_revision_events WHERE revision_id=NEW.revision_id AND notify_eligible=1)
BEGIN
 UPDATE deliveries SET status='skipped',last_error='historical revision baseline'
 WHERE notice_id=NEW.notice_id AND chat_id=NEW.chat_id;
END;
CREATE TRIGGER revision_discord_insert_guard AFTER INSERT ON discord_webhook_deliveries
WHEN NEW.revision_id IS NOT NULL AND NEW.sent_at IS NULL
 AND NOT EXISTS(SELECT 1 FROM notice_revision_events WHERE revision_id=NEW.revision_id AND notify_eligible=1)
BEGIN
 UPDATE discord_webhook_deliveries
 SET sent_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),skip_reason='historical revision baseline'
 WHERE notice_id=NEW.notice_id AND subscription_id=NEW.subscription_id;
END;
CREATE TRIGGER revision_discord_update_guard AFTER UPDATE ON discord_webhook_deliveries
WHEN NEW.revision_id IS NOT NULL AND NEW.sent_at IS NULL
 AND NOT EXISTS(SELECT 1 FROM notice_revision_events WHERE revision_id=NEW.revision_id AND notify_eligible=1)
BEGIN
 UPDATE discord_webhook_deliveries
 SET sent_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),skip_reason='historical revision baseline'
 WHERE notice_id=NEW.notice_id AND subscription_id=NEW.subscription_id;
END;
