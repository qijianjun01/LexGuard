-- A new contract version restarts its review revision at zero. Keep all old
-- decisions and associate them with the version in effect when saved.
ALTER TABLE decisions ADD COLUMN version uuid;

UPDATE decisions d SET version = COALESCE(
    (SELECT v.version FROM task_versions v
     WHERE v.task_id=d.task_id AND v.created_at<=d.created_at
     ORDER BY v.created_at DESC LIMIT 1),
    (SELECT v.version FROM task_versions v
     WHERE v.task_id=d.task_id ORDER BY v.created_at LIMIT 1),
    t.version
)
FROM tasks t WHERE d.task_id=t.id;

ALTER TABLE decisions ALTER COLUMN version SET NOT NULL;
ALTER TABLE decisions DROP CONSTRAINT decisions_pkey;
ALTER TABLE decisions ADD PRIMARY KEY (task_id, version, revision);
