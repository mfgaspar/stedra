ALTER TABLE repo_settings
    ADD COLUMN backlog_providers_json TEXT NOT NULL DEFAULT '[]';
