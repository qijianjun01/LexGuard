-- Keys outlive version changes so a delayed retry cannot bind to a different document.
CREATE TABLE comparison_exports (
    task_id uuid REFERENCES tasks ON DELETE CASCADE,
    key_hash bytea NOT NULL,
    contract_version int NOT NULL,
    version uuid NOT NULL,
    decision_version int NOT NULL,
    result_hash bytea NOT NULL,
    revision_ids text[] NOT NULL,
    PRIMARY KEY (task_id, key_hash)
);

-- Decisions, reassignment and audit retry can all advance the revision.
CREATE FUNCTION reset_comparison_export() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.exported := NULL;
    RETURN NEW;
END;
$$;
CREATE TRIGGER reset_comparison_export
    BEFORE UPDATE OF version, decision_version ON tasks
    FOR EACH ROW WHEN (OLD.version <> NEW.version OR OLD.decision_version <> NEW.decision_version)
    EXECUTE FUNCTION reset_comparison_export();
