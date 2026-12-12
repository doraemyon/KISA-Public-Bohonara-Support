-- Old publishers used the edit detection time when importing archive-only
-- notices. Such rows must not enter the normal Discord new-notice broadcast.
UPDATE notices SET discovered_at='1970-01-01T00:00:00.000Z'
WHERE EXISTS(SELECT 1 FROM notice_revision_events e
 WHERE e.notice_id=notices.notice_id AND e.notify_eligible=0 AND e.observed_at=notices.discovered_at);

UPDATE discord_webhook_deliveries
SET sent_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),skip_reason='historical revision baseline'
WHERE sent_at IS NULL AND revision_id IS NULL
 AND EXISTS(SELECT 1 FROM notices n WHERE n.notice_id=discord_webhook_deliveries.notice_id
 AND n.discovered_at='1970-01-01T00:00:00.000Z'
 AND EXISTS(SELECT 1 FROM notice_revision_events e WHERE e.notice_id=n.notice_id AND e.notify_eligible=0));

CREATE TRIGGER revision_archive_discovery_guard AFTER INSERT ON notice_revision_events
WHEN NEW.notify_eligible=0
BEGIN
 UPDATE notices SET discovered_at='1970-01-01T00:00:00.000Z'
 WHERE notice_id=NEW.notice_id AND discovered_at=NEW.observed_at;
END;
