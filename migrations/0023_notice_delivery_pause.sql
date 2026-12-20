-- Opt in per installation. Consume new deliveries during maintenance, including
-- revision UPSERTs, so that resuming does not broadcast a backlog.
CREATE TRIGGER pause_notice_telegram_insert AFTER INSERT ON deliveries
WHEN NEW.status='pending' AND EXISTS(SELECT 1 FROM bot_state WHERE key='notice_delivery_paused' AND value='1')
BEGIN
  UPDATE deliveries SET status='skipped',last_error='notice delivery paused'
    WHERE notice_id=NEW.notice_id AND chat_id=NEW.chat_id;
END;
CREATE TRIGGER pause_notice_telegram_update AFTER UPDATE OF status ON deliveries
WHEN NEW.status='pending' AND EXISTS(SELECT 1 FROM bot_state WHERE key='notice_delivery_paused' AND value='1')
BEGIN
  UPDATE deliveries SET status='skipped',last_error='notice delivery paused'
    WHERE notice_id=NEW.notice_id AND chat_id=NEW.chat_id;
END;
CREATE TRIGGER pause_notice_discord_insert AFTER INSERT ON discord_webhook_deliveries
WHEN NEW.sent_at IS NULL AND EXISTS(SELECT 1 FROM bot_state WHERE key='notice_delivery_paused' AND value='1')
BEGIN
  UPDATE discord_webhook_deliveries SET sent_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),skip_reason='notice delivery paused'
    WHERE notice_id=NEW.notice_id AND subscription_id=NEW.subscription_id;
END;
CREATE TRIGGER pause_notice_discord_update AFTER UPDATE OF sent_at ON discord_webhook_deliveries
WHEN NEW.sent_at IS NULL AND EXISTS(SELECT 1 FROM bot_state WHERE key='notice_delivery_paused' AND value='1')
BEGIN
  UPDATE discord_webhook_deliveries SET sent_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),skip_reason='notice delivery paused'
    WHERE notice_id=NEW.notice_id AND subscription_id=NEW.subscription_id;
END;

-- Use INSERT OR REPLACE to activate the pause and drain any existing queue
-- in the same transaction. No message or subscription data is deleted.
CREATE TRIGGER pause_notice_pending AFTER INSERT ON bot_state
WHEN NEW.key='notice_delivery_paused' AND NEW.value='1'
BEGIN
  UPDATE deliveries SET status='skipped',last_error='notice delivery paused' WHERE status='pending';
  UPDATE discord_webhook_deliveries SET sent_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),skip_reason='notice delivery paused'
    WHERE sent_at IS NULL;
END;
