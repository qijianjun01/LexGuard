def test_team_approval_schema_is_removed_and_migration_is_idempotent(db):
    db.migrate()
    db.migrate()
    with db.connect() as conn:
        assert not conn.execute(
            """SELECT 1 FROM information_schema.columns
               WHERE table_schema=current_schema() AND table_name='tasks'
                 AND column_name='approval_required'"""
        ).fetchone()
        assert not conn.execute(
            """SELECT 1 FROM information_schema.tables
               WHERE table_schema=current_schema() AND table_name='task_approvals'"""
        ).fetchone()
        assert not conn.execute(
            """SELECT 1 FROM pg_proc WHERE proname='invalidate_task_approval'
               AND pg_function_is_visible(oid)"""
        ).fetchone()

        for table in ("task_members", "team_members", "team_invitations"):
            checks = conn.execute(
                """SELECT pg_get_constraintdef(oid) AS definition
                   FROM pg_constraint WHERE conrelid=%s::regclass AND contype='c'""",
                (table,),
            ).fetchall()
            assert any("reviewer" in row["definition"] for row in checks)
            assert all("approver" not in row["definition"] for row in checks)
