ALTER TABLE notice_expirations ADD COLUMN reason TEXT NOT NULL DEFAULT 'retention';
ALTER TABLE notice_expirations ADD COLUMN replacement_id TEXT;
ALTER TABLE discord_webhook_deliveries ADD COLUMN skip_reason TEXT;
