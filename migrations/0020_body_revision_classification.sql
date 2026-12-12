ALTER TABLE notice_revision_events ADD COLUMN body_changed INTEGER NOT NULL DEFAULT 1 CHECK(body_changed IN (0,1));

-- A proven non-body change can only suppress delivery; replay cannot enable it.
CREATE TRIGGER non_body_revision_insert AFTER INSERT ON notice_revision_events
WHEN NEW.body_changed=0
BEGIN
  UPDATE notice_revision_events SET notify_eligible=0 WHERE revision_id=NEW.revision_id;
END;

CREATE TRIGGER non_body_revision_update AFTER UPDATE OF body_changed ON notice_revision_events
WHEN NEW.body_changed=0
BEGIN
  UPDATE notice_revision_events SET notify_eligible=0 WHERE revision_id=NEW.revision_id;
  UPDATE deliveries SET status='skipped',last_error='no source body change'
    WHERE revision_id=NEW.revision_id AND status='pending';
  UPDATE discord_webhook_deliveries SET sent_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),skip_reason='no source body change'
    WHERE revision_id=NEW.revision_id AND sent_at IS NULL;
END;
