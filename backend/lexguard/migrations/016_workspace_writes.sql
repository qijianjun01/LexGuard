-- Only fingerprints are retained. No plaintext decisions or request bodies.
CREATE TABLE workspace_writes (
    task_id uuid REFERENCES tasks ON DELETE CASCADE,
    key_hash bytea NOT NULL,
    request_hash bytea NOT NULL,
    PRIMARY KEY (task_id, key_hash)
);
