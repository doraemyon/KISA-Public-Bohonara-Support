CREATE TABLE notice_images (
  notice_id TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  mime TEXT NOT NULL,
  data TEXT NOT NULL,
  PRIMARY KEY(notice_id, sha256)
);
CREATE TRIGGER expire_notice_images_insert AFTER INSERT ON notice_expirations
WHEN NEW.reason <> 'updating'
BEGIN DELETE FROM notice_images WHERE notice_id=NEW.notice_id; END;
CREATE TRIGGER expire_notice_images_update AFTER UPDATE OF reason ON notice_expirations
WHEN NEW.reason <> 'updating'
BEGIN DELETE FROM notice_images WHERE notice_id=NEW.notice_id; END;
