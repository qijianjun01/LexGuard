CREATE TABLE task_members (
    task_id uuid REFERENCES tasks ON DELETE CASCADE,
    member text NOT NULL,
    role text NOT NULL CHECK(role IN ('owner','reviewer','approver')),
    status text NOT NULL DEFAULT 'active' CHECK(status IN ('active','revoked')),
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (task_id, member)
);
CREATE INDEX task_members_member ON task_members(member, task_id);

INSERT INTO task_members (task_id, member, role, created_by)
SELECT id, owner, 'owner', owner FROM tasks
ON CONFLICT (task_id, member) DO NOTHING;

CREATE TABLE task_assignments (
    task_id uuid REFERENCES tasks ON DELETE CASCADE,
    finding_id text NOT NULL,
    assignee text NOT NULL,
    status text NOT NULL CHECK(status IN ('open','in_review','approved','changes_requested')),
    version uuid NOT NULL,
    decision_version int NOT NULL,
    updated_by text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (task_id, finding_id)
);
CREATE INDEX task_assignments_assignee ON task_assignments(assignee, updated_at DESC);

CREATE TABLE task_approvals (
    task_id uuid PRIMARY KEY REFERENCES tasks ON DELETE CASCADE,
    status text NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','approved','changes_requested')),
    reviewer text,
    version uuid NOT NULL,
    decision_version int NOT NULL,
    note bytea,
    updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE comments ADD COLUMN parent_id uuid REFERENCES comments(id);
CREATE INDEX comments_parent ON comments(task_id, parent_id, created_at DESC);
