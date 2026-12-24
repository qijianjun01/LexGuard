"""Current user's actionable review assignments."""


def list_todos(db, conn, user, offset):
    rows = conn.execute(
        """WITH visible AS (
            SELECT t.id, t.version, t.contract_type, t.created_at, t.owner, m.role
            FROM tasks t JOIN task_members m ON m.task_id=t.id
            WHERE m.member=%(user)s AND m.status='active'
              AND t.status='review' AND t.expires_at>now()
        ), work AS (
            SELECT v.id, v.version, v.contract_type, a.finding_id, a.status,
                'assignment' AS kind, a.updated_at
            FROM visible v JOIN task_assignments a ON a.task_id=v.id AND a.version=v.version
            WHERE a.assignee=%(user)s AND v.role IN ('owner','reviewer') AND a.status<>'approved'
            UNION ALL
            SELECT v.id, v.version, v.contract_type, NULL, NULL, 'review' AS kind, v.created_at
            FROM visible v
            WHERE v.owner=%(user)s
              AND NOT EXISTS (SELECT 1 FROM task_assignments a WHERE a.task_id=v.id
                              AND a.version=v.version AND a.status<>'approved')
        )
        SELECT * FROM work ORDER BY updated_at DESC, id, finding_id
        LIMIT 40 OFFSET %(offset)s""",
        {"user": user, "offset": offset},
    ).fetchall()
    # Only load each relevant report once, after paging. Display its masked title.
    ids = list({r["id"] for r in rows if r["finding_id"]})
    if ids:
        titles = {}
        reports = conn.execute(
            "SELECT id,version,report FROM tasks WHERE id=ANY(%s) AND report IS NOT NULL", (ids,)
        ).fetchall()
        for report in reports:
            for finding in db.unpack(report, "report")["findings"]:
                titles[report["id"], report["version"], finding["id"]] = finding["title"]
        for row in rows:
            if row["finding_id"]:
                row["title"] = titles.get((row["id"], row["version"], row["finding_id"]), "条款复核")
    return rows
