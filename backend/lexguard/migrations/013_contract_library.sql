ALTER TABLE tasks ADD COLUMN contract_meta bytea;

CREATE TABLE contract_folders (
    id uuid PRIMARY KEY,
    owner text NOT NULL,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(owner, name)
);
CREATE INDEX contract_folders_owner ON contract_folders(owner, created_at, id);

CREATE TABLE contract_favorites (
    owner text NOT NULL,
    task_id uuid NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(owner, task_id)
);
CREATE INDEX contract_favorites_task ON contract_favorites(task_id);

CREATE TABLE contract_folder_items (
    owner text NOT NULL,
    task_id uuid NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    folder_id uuid NOT NULL REFERENCES contract_folders(id) ON DELETE CASCADE,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(owner, task_id)
);
CREATE INDEX contract_folder_items_folder ON contract_folder_items(owner, folder_id, updated_at);
