CREATE TABLE repo_integrations (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    config_json TEXT NOT NULL DEFAULT '{}',
    secret_env TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX repo_integrations_repo_id ON repo_integrations(repo_id);

ALTER TABLE work_items ADD COLUMN source_integration_id TEXT;

UPDATE repo_settings SET backlog_providers_json = '[]';
