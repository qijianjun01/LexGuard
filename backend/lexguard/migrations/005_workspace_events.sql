CREATE TABLE workspace_events (
    id uuid PRIMARY KEY,
    task_id uuid REFERENCES tasks ON DELETE CASCADE,
    actor text NOT NULL,
    action text NOT NULL,
    version uuid NOT NULL,
    decision_version int NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    payload bytea NOT NULL
);
CREATE INDEX workspace_events_task_time ON workspace_events(task_id, created_at DESC);
