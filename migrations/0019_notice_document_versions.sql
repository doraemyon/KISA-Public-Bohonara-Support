-- Immutable bilingual copies of documents replaced after source edits.
CREATE TABLE notice_document_versions (
  notice_id TEXT NOT NULL,
  version_id TEXT NOT NULL,
  replaced_at TEXT NOT NULL,
  ko_html TEXT NOT NULL,
  en_html TEXT NOT NULL,
  ko_text TEXT NOT NULL,
  en_text TEXT NOT NULL,
  PRIMARY KEY (notice_id, version_id),
  UNIQUE (notice_id, replaced_at)
);

-- Versions follow the parent notice's existing one-year/withdrawal policy.
-- A translation hold must keep the previous copy until the update is ready.
CREATE TRIGGER notice_versions_expired_insert AFTER INSERT ON notice_expirations
WHEN NEW.reason <> 'updating'
BEGIN
  DELETE FROM notice_document_versions WHERE notice_id=NEW.notice_id;
END;
CREATE TRIGGER notice_versions_expired_update AFTER UPDATE ON notice_expirations
WHEN NEW.reason <> 'updating'
BEGIN
  DELETE FROM notice_document_versions WHERE notice_id=NEW.notice_id;
END;
