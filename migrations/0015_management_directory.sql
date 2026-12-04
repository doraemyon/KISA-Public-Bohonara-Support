-- Private runtime records only. This migration contains no subscriber data.
ALTER TABLE applications ADD COLUMN admin_message_id INTEGER;
ALTER TABLE discord_webhook_subscriptions ADD COLUMN admin_message_id INTEGER;
CREATE TABLE directory_records (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 platform TEXT NOT NULL CHECK(platform IN ('telegram','discord')),
 source_id TEXT NOT NULL,
 user_id TEXT NOT NULL,
 channel_id TEXT,
 applicant_name TEXT,
 display_name TEXT,
 username TEXT,
 status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected','revoked')),
 requested_at TEXT NOT NULL,
 decided_at TEXT,
 ended_at TEXT,
 UNIQUE(platform,source_id)
);
CREATE INDEX directory_status ON directory_records(status,id);
CREATE INDEX directory_platform ON directory_records(platform,id);
CREATE INDEX directory_private_retention ON directory_records(ended_at)
 WHERE applicant_name IS NOT NULL OR display_name IS NOT NULL OR username IS NOT NULL;
CREATE TABLE management_audit (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 record_id INTEGER NOT NULL,
 action TEXT NOT NULL,
 actor TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE INDEX management_audit_age ON management_audit(created_at);
CREATE TRIGGER directory_application_insert AFTER INSERT ON applications BEGIN
 INSERT INTO directory_records(platform,source_id,user_id,applicant_name,display_name,username,status,requested_at,decided_at,ended_at)
 VALUES('telegram',NEW.chat_id,NEW.chat_id,NEW.applicant_name,
 NULLIF(NEW.display_name,''),NEW.username,
 NEW.status,NEW.requested_at,NEW.decided_at,CASE WHEN NEW.status='rejected' THEN NEW.decided_at END)
 ON CONFLICT(platform,source_id) DO UPDATE SET
 applicant_name=COALESCE(excluded.applicant_name,directory_records.applicant_name),
 display_name=COALESCE(excluded.display_name,directory_records.display_name),
 username=COALESCE(excluded.username,directory_records.username),
 status=excluded.status,requested_at=excluded.requested_at,decided_at=excluded.decided_at,ended_at=excluded.ended_at;
 END;
CREATE TRIGGER directory_application_update AFTER UPDATE ON applications BEGIN
 INSERT INTO directory_records(platform,source_id,user_id,applicant_name,display_name,username,status,requested_at,decided_at,ended_at)
 VALUES('telegram',NEW.chat_id,NEW.chat_id,COALESCE(NEW.applicant_name,OLD.applicant_name),
 COALESCE(NULLIF(NEW.display_name,''),NULLIF(OLD.display_name,'')),COALESCE(NEW.username,OLD.username),
 NEW.status,NEW.requested_at,NEW.decided_at,CASE WHEN NEW.status='rejected' THEN NEW.decided_at END)
 ON CONFLICT(platform,source_id) DO UPDATE SET
 applicant_name=COALESCE(excluded.applicant_name,directory_records.applicant_name),
 display_name=COALESCE(excluded.display_name,directory_records.display_name),
 username=COALESCE(excluded.username,directory_records.username),
 status=excluded.status,requested_at=excluded.requested_at,decided_at=excluded.decided_at,ended_at=excluded.ended_at;
 END;
CREATE TRIGGER directory_telegram_join AFTER INSERT ON subscribers BEGIN
 INSERT INTO directory_records(platform,source_id,user_id,status,requested_at,decided_at)
 VALUES('telegram',NEW.chat_id,NEW.chat_id,'approved',NEW.joined_at,NEW.joined_at)
 ON CONFLICT(platform,source_id) DO UPDATE SET status='approved',ended_at=NULL,decided_at=NEW.joined_at;
 END;
CREATE TRIGGER directory_telegram_leave AFTER DELETE ON subscribers BEGIN
 UPDATE directory_records SET status='revoked',ended_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE platform='telegram' AND source_id=OLD.chat_id;
 END;
CREATE TRIGGER directory_application_removed AFTER DELETE ON applications BEGIN
 UPDATE directory_records SET status='revoked',ended_at=COALESCE(ended_at,strftime('%Y-%m-%dT%H:%M:%fZ','now'))
 WHERE platform='telegram' AND source_id=OLD.chat_id AND status='pending';
 END;
CREATE TRIGGER directory_discord_insert AFTER INSERT ON discord_webhook_subscriptions
 WHEN NEW.applicant_name IS NOT NULL OR NEW.approved_at IS NOT NULL BEGIN
 INSERT INTO directory_records(platform,source_id,user_id,channel_id,applicant_name,status,requested_at,decided_at)
 VALUES('discord',CAST(NEW.id AS TEXT),NEW.discord_user_id,NEW.channel_id,NEW.applicant_name,
 CASE WHEN NEW.approved_at IS NULL THEN 'pending' ELSE 'approved' END,NEW.requested_at,NEW.approved_at)
 ON CONFLICT(platform,source_id) DO UPDATE SET
 user_id=excluded.user_id,channel_id=excluded.channel_id,
 applicant_name=COALESCE(excluded.applicant_name,directory_records.applicant_name),
 status=excluded.status,decided_at=excluded.decided_at,ended_at=NULL;
 END;
CREATE TRIGGER directory_discord_update AFTER UPDATE ON discord_webhook_subscriptions
 WHEN NEW.applicant_name IS NOT NULL OR OLD.applicant_name IS NOT NULL OR NEW.approved_at IS NOT NULL BEGIN
 INSERT INTO directory_records(platform,source_id,user_id,channel_id,applicant_name,status,requested_at,decided_at)
 VALUES('discord',CAST(NEW.id AS TEXT),NEW.discord_user_id,NEW.channel_id,COALESCE(NEW.applicant_name,OLD.applicant_name),
 CASE WHEN NEW.approved_at IS NULL THEN 'pending' ELSE 'approved' END,NEW.requested_at,NEW.approved_at)
 ON CONFLICT(platform,source_id) DO UPDATE SET
 user_id=excluded.user_id,channel_id=excluded.channel_id,
 applicant_name=COALESCE(excluded.applicant_name,directory_records.applicant_name),
 status=excluded.status,decided_at=excluded.decided_at,ended_at=NULL;
 END;
CREATE TRIGGER directory_discord_removed AFTER DELETE ON discord_webhook_subscriptions BEGIN
 UPDATE directory_records SET status=CASE WHEN OLD.approved_at IS NULL THEN 'rejected' ELSE 'revoked' END,
 ended_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE platform='discord' AND source_id=CAST(OLD.id AS TEXT);
 END;
INSERT INTO directory_records(platform,source_id,user_id,applicant_name,display_name,username,status,requested_at,decided_at,ended_at)
 SELECT 'telegram',chat_id,chat_id,applicant_name,NULLIF(display_name,''),username,status,requested_at,decided_at,
 CASE WHEN status='rejected' THEN decided_at END FROM applications;
INSERT INTO directory_records(platform,source_id,user_id,status,requested_at,decided_at)
 SELECT 'telegram',chat_id,chat_id,'approved',joined_at,joined_at FROM subscribers WHERE true
 ON CONFLICT(platform,source_id) DO UPDATE SET status='approved',ended_at=NULL;
INSERT INTO directory_records(platform,source_id,user_id,channel_id,applicant_name,status,requested_at,decided_at)
 SELECT 'discord',CAST(id AS TEXT),discord_user_id,channel_id,applicant_name,
 CASE WHEN approved_at IS NULL THEN 'pending' ELSE 'approved' END,requested_at,approved_at
 FROM discord_webhook_subscriptions WHERE approved_at IS NOT NULL OR applicant_name IS NOT NULL;

CREATE TABLE management_action_limits (
 actor TEXT PRIMARY KEY,
 window_start INTEGER NOT NULL,
 hits INTEGER NOT NULL
);
