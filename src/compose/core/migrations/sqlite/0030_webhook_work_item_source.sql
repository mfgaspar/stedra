-- Store the provider kind for project-owned webhook imports.
ALTER TABLE work_items RENAME TO work_items_before_webhook_source;
DROP INDEX work_items_repo;
CREATE TABLE work_items (
    id            TEXT PRIMARY KEY,
    number        INTEGER NOT NULL UNIQUE,
    repo_id       TEXT NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
    type          TEXT NOT NULL CHECK (type IN ('feature','bug')),
    title         TEXT NOT NULL,
    spec          TEXT NOT NULL,
    priority      TEXT NOT NULL DEFAULT 'P2' CHECK (priority IN ('P0','P1','P2')),
    start_mode    TEXT NOT NULL DEFAULT 'manual' CHECK (start_mode IN ('manual','auto')),
    engine        TEXT NOT NULL DEFAULT 'auto'
                  CHECK (engine IN ('auto','claude','copilot','cursor','codex','antigravity')),
    inputs_json   TEXT NOT NULL DEFAULT '{}',
    source        TEXT NOT NULL DEFAULT 'manual'
                  CHECK (source IN ('manual','jira','azure_devops','github','webhook','rest')),
    source_key    TEXT,
    created_by    TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    feature_id    TEXT REFERENCES features(id) ON DELETE SET NULL,
    run_ids_json  TEXT NOT NULL DEFAULT '[]',
    start_error   TEXT,
    abort_reason  TEXT,
    aborted_by    TEXT,
    workflow      TEXT NOT NULL DEFAULT '',
    archived      INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
    queued        INTEGER NOT NULL DEFAULT 1 CHECK (queued IN (0, 1)),
    manually_completed INTEGER NOT NULL DEFAULT 0,
    source_url    TEXT,
    source_integration_id TEXT
);
INSERT INTO work_items (
    id, number, repo_id, type, title, spec, priority, start_mode, engine, inputs_json,
    source, source_key, created_by, created_at, updated_at, feature_id, run_ids_json,
    start_error, abort_reason, aborted_by, workflow, archived, queued, manually_completed,
    source_url, source_integration_id
)
SELECT
    id, number, repo_id, type, title, spec, priority, start_mode, engine, inputs_json,
    source, source_key, created_by, created_at, updated_at, feature_id, run_ids_json,
    start_error, abort_reason, aborted_by, workflow, archived, queued, manually_completed,
    source_url, source_integration_id
FROM work_items_before_webhook_source;
DROP TABLE work_items_before_webhook_source;
CREATE INDEX work_items_repo ON work_items (repo_id, number);
