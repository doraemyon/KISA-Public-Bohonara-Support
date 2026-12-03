-- This table has no foreign keys: expiry must never remove notification history.
CREATE TABLE IF NOT EXISTS notice_expirations (
  notice_id TEXT PRIMARY KEY,
  published_date TEXT NOT NULL,
  expired_at TEXT NOT NULL
);
