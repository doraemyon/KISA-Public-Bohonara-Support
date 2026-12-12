ALTER TABLE deliveries ADD COLUMN revision_id TEXT;
ALTER TABLE discord_webhook_deliveries ADD COLUMN revision_id TEXT;

-- Public source-change identifiers only; recipient data stays in the existing
-- subscription and delivery tables. A published revision is queued once.
CREATE TABLE notice_revision_events (
  revision_id TEXT PRIMARY KEY,
  notice_id TEXT NOT NULL REFERENCES notices(notice_id),
  observed_at TEXT NOT NULL,
  title TEXT NOT NULL,
  queued_at TEXT
);
CREATE INDEX notice_revision_events_notice ON notice_revision_events(notice_id, observed_at);
