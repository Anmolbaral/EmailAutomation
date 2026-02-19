
-- 1. Core table
CREATE TABLE IF NOT EXISTS processed_emails (
    id          uuid DEFAULT gen_random_uuid() PRIMARY KEY,
    message_id  text UNIQUE NOT NULL,
    thread_id   text,
    sender      text NOT NULL,
    subject     text NOT NULL,
    status      text NOT NULL DEFAULT 'processing',
    account     text DEFAULT '',
    created_at  timestamptz DEFAULT now() NOT NULL,
    updated_at  timestamptz DEFAULT now() NOT NULL
);

-- 2. All columns (idempotent)
ALTER TABLE processed_emails ADD COLUMN IF NOT EXISTS account        text DEFAULT '';
ALTER TABLE processed_emails ADD COLUMN IF NOT EXISTS summary        text DEFAULT '';
ALTER TABLE processed_emails ADD COLUMN IF NOT EXISTS draft          text DEFAULT '';
ALTER TABLE processed_emails ADD COLUMN IF NOT EXISTS full_email     text DEFAULT '';
ALTER TABLE processed_emails ADD COLUMN IF NOT EXISTS urgency        text DEFAULT 'Low';
ALTER TABLE processed_emails ADD COLUMN IF NOT EXISTS sender_name    text DEFAULT '';
ALTER TABLE processed_emails ADD COLUMN IF NOT EXISTS tone           text DEFAULT '';
ALTER TABLE processed_emails ADD COLUMN IF NOT EXISTS thread_context text DEFAULT '';

-- 3. Drop legacy column
ALTER TABLE processed_emails DROP COLUMN IF EXISTS notion_page_id;

-- 4. Status constraint (processing → summarized → drafted → sent)
UPDATE processed_emails SET status = 'drafted' WHERE status = 'approved';
DO $$
DECLARE r RECORD;
BEGIN
    FOR r IN (
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'processed_emails'::regclass
        AND contype = 'c'
        AND pg_get_constraintdef(oid) LIKE '%status%'
    ) LOOP
        EXECUTE format('ALTER TABLE processed_emails DROP CONSTRAINT %I', r.conname);
    END LOOP;
END $$;
ALTER TABLE processed_emails ADD CONSTRAINT processed_emails_status_check
    CHECK (status IN ('processing', 'summarized', 'drafted', 'sent', 'seen'));

-- 5. Indexes
CREATE INDEX IF NOT EXISTS idx_processed_emails_message_id ON processed_emails (message_id);
CREATE INDEX IF NOT EXISTS idx_processed_emails_status     ON processed_emails (status);

-- 6. Config table
CREATE TABLE IF NOT EXISTS agent_config (
    key   text PRIMARY KEY,
    value text NOT NULL
);

-- 7. Auto-update timestamp trigger
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$ BEGIN NEW.updated_at = now(); RETURN NEW; END; $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_updated_at ON processed_emails;
CREATE TRIGGER trg_updated_at BEFORE UPDATE ON processed_emails FOR EACH ROW EXECUTE FUNCTION update_updated_at();

-- 8. RLS policies
ALTER TABLE processed_emails ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Allow all for anon" ON processed_emails;
CREATE POLICY "Allow all for anon" ON processed_emails FOR ALL USING (true) WITH CHECK (true);

ALTER TABLE agent_config ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Allow all for anon" ON agent_config;
CREATE POLICY "Allow all for anon" ON agent_config FOR ALL USING (true) WITH CHECK (true);
