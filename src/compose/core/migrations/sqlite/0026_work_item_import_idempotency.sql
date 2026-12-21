CREATE TABLE work_item_import_requests (
    request_id TEXT PRIMARY KEY,
    payload_hash TEXT NOT NULL,
    work_item_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);
