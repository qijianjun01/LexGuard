CREATE TABLE task_versions (
    task_id uuid REFERENCES tasks ON DELETE CASCADE,
    version uuid NOT NULL,
    parent_version uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    label text NOT NULL DEFAULT '',
    status text NOT NULL,
    summary jsonb NOT NULL DEFAULT '{}'::jsonb,
    source bytea NOT NULL,
    document bytea NOT NULL,
    report bytea,
    draft bytea,
    PRIMARY KEY (task_id, version)
);
CREATE INDEX task_versions_time ON task_versions(task_id, created_at DESC);

CREATE TABLE comments (
    id uuid PRIMARY KEY,
    task_id uuid REFERENCES tasks ON DELETE CASCADE,
    finding_id text,
    author text NOT NULL,
    version uuid NOT NULL,
    decision_version int NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    payload bytea NOT NULL
);
CREATE INDEX comments_task_time ON comments(task_id, created_at DESC);
