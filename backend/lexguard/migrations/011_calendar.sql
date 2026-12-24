-- Manual entries and changes to extracted entries. Each contract version keeps its own records.
CREATE TABLE calendar_entries (
    id text PRIMARY KEY,
    owner text NOT NULL,
    task_id uuid REFERENCES tasks(id) ON DELETE CASCADE,
    version uuid,
    revision bigint NOT NULL CHECK (revision > 0),
    payload bytea NOT NULL,
    deleted boolean NOT NULL DEFAULT false,
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((task_id IS NULL) = (version IS NULL))
);
CREATE INDEX calendar_entries_scope ON calendar_entries(task_id, version);
CREATE INDEX calendar_entries_owner ON calendar_entries(owner) WHERE task_id IS NULL;
CREATE TABLE calendar_history (
    entry_id text NOT NULL REFERENCES calendar_entries(id) ON DELETE CASCADE,
    revision bigint NOT NULL,
    payload bytea NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(entry_id, revision)
);
CREATE TABLE calendar_requests (
    owner text NOT NULL,
    task_id uuid REFERENCES tasks(id) ON DELETE CASCADE,
    request_key text NOT NULL,
    fingerprint text NOT NULL,
    response bytea NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL DEFAULT now() + interval '24 hours',
    PRIMARY KEY(owner, request_key)
);
CREATE INDEX calendar_requests_expiry ON calendar_requests(expires_at);
