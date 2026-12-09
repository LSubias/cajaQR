BEGIN;
ALTER TABLE cajaqr.categories ADD COLUMN IF NOT EXISTS icon TEXT NOT NULL DEFAULT 'box';
CREATE TABLE IF NOT EXISTS cajaqr.store_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    industry TEXT NOT NULL
);
ALTER TABLE cajaqr.store_settings ENABLE ROW LEVEL SECURITY;
GRANT SELECT, INSERT, UPDATE ON cajaqr.store_settings TO cajaqr_app;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'cajaqr'
        AND tablename = 'store_settings' AND policyname = 'cajaqr_app_access') THEN
        CREATE POLICY cajaqr_app_access ON cajaqr.store_settings
        TO cajaqr_app USING (true) WITH CHECK (true);
    END IF;
END;
$$;
COMMIT;
