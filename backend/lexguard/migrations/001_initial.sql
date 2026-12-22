CREATE TABLE tasks (
    id uuid PRIMARY KEY,
    owner text NOT NULL,
    version uuid NOT NULL UNIQUE,
    mode text NOT NULL CHECK(mode IN ('full','single','dual','rules')),
    status text NOT NULL DEFAULT 'queued'
        CHECK(status IN ('queued','processing','review','confirmed','failed')),
    step text NOT NULL DEFAULT 'queued',
    decision_version int NOT NULL DEFAULT 0,
    cycle int NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    source bytea NOT NULL,
    document bytea NOT NULL,
    mapping bytea,
    report bytea,
    draft bytea,
    exported bytea
);
CREATE INDEX tasks_owner_time ON tasks(owner,created_at DESC);
CREATE INDEX tasks_pending ON tasks(created_at) WHERE status IN ('queued','processing');
CREATE INDEX tasks_expiry ON tasks(expires_at);

CREATE TABLE parts (
    task_id uuid REFERENCES tasks ON DELETE CASCADE,
    branch text NOT NULL,
    cycle int NOT NULL,
    payload bytea NOT NULL,
    PRIMARY KEY (task_id,branch)
);
CREATE TABLE decisions (
    task_id uuid REFERENCES tasks ON DELETE CASCADE,
    revision int NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    payload bytea NOT NULL,
    PRIMARY KEY (task_id,revision)
);
