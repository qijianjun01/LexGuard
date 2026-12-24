CREATE TABLE knowledge_items (
    id uuid PRIMARY KEY,
    owner_id text NOT NULL,
    team_id uuid REFERENCES teams(id) ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('clause','template','standard')),
    contract_type text NOT NULL CHECK (contract_type IN ('software','lease')),
    version int NOT NULL CHECK (version > 0),
    enabled boolean NOT NULL DEFAULT true,
    payload bytea NOT NULL,
    source_task_id uuid REFERENCES tasks(id) ON DELETE CASCADE,
    source_finding_id text,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX knowledge_scope ON knowledge_items(team_id, owner_id, contract_type, kind);
CREATE TABLE knowledge_versions (
    item_id uuid REFERENCES knowledge_items(id) ON DELETE CASCADE,
    version int NOT NULL,
    payload bytea NOT NULL,
    enabled boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (item_id,version)
);
CREATE TABLE knowledge_favorites (
    item_id uuid REFERENCES knowledge_items(id) ON DELETE CASCADE,
    user_id text NOT NULL,
    PRIMARY KEY (item_id,user_id)
);
ALTER TABLE tasks ADD COLUMN knowledge_team_id uuid REFERENCES teams(id) ON DELETE SET NULL;
ALTER TABLE tasks ADD COLUMN knowledge_snapshot bytea;
