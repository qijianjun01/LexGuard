ALTER TABLE tasks ADD COLUMN approval_required boolean NOT NULL DEFAULT false;

UPDATE tasks SET approval_required=true
WHERE EXISTS (SELECT 1 FROM task_members m WHERE m.task_id=tasks.id AND m.role='approver');

-- Preserve the requirement after an approver is removed or a contract is replaced.
-- Membership and assignment changes invalidate any previously recorded decision.
CREATE FUNCTION invalidate_task_approval() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    tid uuid;
BEGIN
    IF TG_OP = 'DELETE' THEN
        tid := OLD.task_id;
    ELSE
        tid := NEW.task_id;
    END IF;
    IF TG_TABLE_NAME = 'task_members' AND TG_OP <> 'DELETE' THEN
        IF NEW.role = 'approver' AND NEW.status = 'active' THEN
            UPDATE tasks SET approval_required=true WHERE id=tid;
        END IF;
    END IF;
    IF TG_OP = 'UPDATE' THEN
        IF TG_TABLE_NAME = 'task_members' THEN
            IF (OLD.role, OLD.status) IS NOT DISTINCT FROM (NEW.role, NEW.status) THEN
                RETURN NEW;
            END IF;
        ELSE
            IF (OLD.assignee, OLD.status, OLD.version) IS NOT DISTINCT FROM
               (NEW.assignee, NEW.status, NEW.version) THEN
                RETURN NEW;
            END IF;
        END IF;
    END IF;
    UPDATE task_approvals SET decision_version=-1
    WHERE task_id=tid AND EXISTS (
        SELECT 1 FROM tasks WHERE id=tid AND status <> 'confirmed'
    );
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER members_invalidate_approval
AFTER INSERT OR UPDATE OR DELETE ON task_members
FOR EACH ROW EXECUTE FUNCTION invalidate_task_approval();
CREATE TRIGGER assignments_invalidate_approval
AFTER INSERT OR UPDATE OR DELETE ON task_assignments
FOR EACH ROW EXECUTE FUNCTION invalidate_task_approval();

UPDATE task_assignments a SET assignee=t.owner, status='open',
    updated_by=t.owner, updated_at=now()
FROM tasks t WHERE t.id=a.task_id AND t.status <> 'confirmed'
AND NOT EXISTS (
    SELECT 1 FROM task_members m WHERE m.task_id=a.task_id
    AND m.member=a.assignee AND m.status='active'
);

-- Older clients could assign review work to an approver or mark it complete
-- without saving a review decision. Return such work to the owner for review.
UPDATE task_assignments a SET assignee=t.owner, status='open',
    updated_by=t.owner, updated_at=now()
FROM tasks t WHERE t.id=a.task_id AND t.status <> 'confirmed'
AND EXISTS (
    SELECT 1 FROM task_members m WHERE m.task_id=a.task_id
    AND m.member=a.assignee AND m.role='approver' AND m.status='active'
);
UPDATE task_assignments a SET status='open', updated_by=t.owner, updated_at=now()
FROM tasks t WHERE t.id=a.task_id AND t.status <> 'confirmed' AND a.status='approved';
