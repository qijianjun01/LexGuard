CREATE TABLE obligations (
    task_id uuid REFERENCES tasks ON DELETE CASCADE,
    obligation_id text NOT NULL,
    version uuid NOT NULL,
    decision_version int NOT NULL,
    status text NOT NULL CHECK(status IN ('unconfirmed','confirmed','dismissed')),
    due_date date,
    reminder_days int NOT NULL DEFAULT 3 CHECK(reminder_days BETWEEN 0 AND 365),
    updated_by text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (task_id, obligation_id)
);
CREATE INDEX obligations_due ON obligations(task_id, due_date);
