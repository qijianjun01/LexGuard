-- Team approval is retired. Keep the historical migrations for existing installs,
-- then remove their runtime objects and normalize old approver memberships.
DROP TRIGGER IF EXISTS members_invalidate_approval ON task_members;
DROP TRIGGER IF EXISTS assignments_invalidate_approval ON task_assignments;
DROP FUNCTION IF EXISTS invalidate_task_approval();

UPDATE task_members SET role='reviewer' WHERE role='approver';
UPDATE team_members SET role='reviewer' WHERE role='approver';
UPDATE team_invitations SET role='reviewer' WHERE role='approver';

DROP TABLE IF EXISTS task_approvals;
ALTER TABLE tasks DROP COLUMN IF EXISTS approval_required;

ALTER TABLE task_members DROP CONSTRAINT IF EXISTS task_members_role_check;
ALTER TABLE task_members ADD CONSTRAINT task_members_role_check
    CHECK(role IN ('owner','reviewer'));
ALTER TABLE team_members DROP CONSTRAINT IF EXISTS team_members_role_check;
ALTER TABLE team_members ADD CONSTRAINT team_members_role_check
    CHECK(role IN ('owner','reviewer'));
ALTER TABLE team_invitations DROP CONSTRAINT IF EXISTS team_invitations_role_check;
ALTER TABLE team_invitations ADD CONSTRAINT team_invitations_role_check
    CHECK(role IN ('reviewer'));
