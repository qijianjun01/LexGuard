"""The team directory and per-contract authorization have separate lifetimes."""

from conftest import sample

from lexguard.db import lock_task, purge_expired
from lexguard.workflow import process_one


def auth(user):
    return {"Authorization": "Bearer " + user["access_token"]}


def test_grant_requires_active_teammate_and_revocation_is_per_contract(api, account, db):
    a, b = account("owner@x.test"), account("reviewer@x.test")
    owner, member = auth(a), auth(b)
    task = api.post("/tasks?mode=rules", headers=owner, files={"file": ("review.docx", sample())}).json()
    assert process_one(db)
    path = "/tasks/" + task["id"]
    role = {"member": b["user"]["email"], "role": "reviewer"}
    version = {"version": task["version"], "decision_version": task["decision_version"]}
    team = api.post("/teams", headers=owner, json={"name": "甲组"}).json()["team"]
    directory = "/teams/" + team["id"]
    invite = api.post(
        directory + "/members",
        headers=owner,
        json={
            "email": b["user"]["email"],
            "role": "reviewer",
        },
    ).json()["invitation"]
    assert api.post(path + "/members", headers=owner, json=version | role).status_code == 422
    assert api.post("/invitations/" + invite["id"] + "/accept", headers=member).is_success
    assert api.get(path, headers=member).status_code == 404
    assert api.get("/tasks", headers=member).json() == []
    assert api.post(path + "/members", headers=owner, json=version | role).status_code == 201
    assert api.get(path, headers=member).is_success
    assert api.delete(path, headers=member).status_code == 404
    assert api.delete(directory + "/members/" + b["user"]["id"], headers=owner).is_success
    assert api.get(path, headers=member).is_success
    assert api.request(
        "DELETE", path + "/members/" + b["user"]["id"], headers=owner, json=version
    ).is_success
    assert api.get(path, headers=member).status_code == 404
    assert api.get(path, headers=owner).is_success


def test_owner_can_enumerate_pending_invitations_only_until_resolved(api, account):
    a, b = auth(account("one@x.test")), auth(account("two@x.test"))
    path = "/teams/" + api.post("/teams", headers=a, json={"name": "甲组"}).json()["team"]["id"]

    def invite(email):
        return api.post(path + "/members", headers=a, json={"email": email, "role": "reviewer"}).json()[
            "invitation"
        ]["id"]

    first = invite("two@x.test")
    assert api.post("/invitations/" + first + "/accept", headers=b).is_success
    second = invite("three@x.test")
    assert [i["id"] for i in api.get("/teams", headers=a).json()["teams"][0]["pending_invitations"]] == [
        second
    ]
    assert "three@x.test" not in api.get(path, headers=b).text
    assert api.delete(path + "/invitations/" + second, headers=a).status_code == 204
    assert api.get(path, headers=a).json()["team"]["pending_invitations"] == []


def test_delete_is_atomic_and_cleans_owned_contracts_and_invitation_email(api, account, db):
    email = "removeme@example.test"
    a, b = auth(account(email)), auth(account("unrelated@x.test"))
    own = api.post("/teams", headers=a, json={"name": "删除团队"}).json()["team"]["id"]
    other = api.post("/teams", headers=b, json={"name": "保留团队"}).json()["team"]["id"]
    assert api.post(
        "/teams/" + other + "/members", headers=b, json={"email": email, "role": "reviewer"}
    ).is_success
    task = api.post("/tasks?mode=rules", headers=a, files={"file": ("review.docx", sample())}).json()
    assert process_one(db)
    data = {"password": "myTestPass12!", "confirm": "注销账号"}
    with db.connect() as conn, conn.transaction():
        assert lock_task(conn, task["id"])
        assert api.post("/auth/delete", headers=a, json=data).status_code == 409
        assert api.get("/tasks/" + task["id"], headers=a).is_success
    assert api.post("/auth/delete", headers=a, json=data).is_success
    assert api.get("/teams/" + other, headers=b).is_success
    with db.connect() as conn:
        for table, field, value in (
            ("tasks", "id", task["id"]),
            ("task_versions", "task_id", task["id"]),
            ("checkpoints", "thread_id", task["id"]),
            ("teams", "id", own),
            ("team_invitations", "email", email),
        ):
            assert not conn.execute(f"SELECT 1 FROM {table} WHERE {field}=%s", (value,)).fetchone(), (
                table
            )


def test_production_rejects_previous_dev_sessions_and_purge_removes_expired_data(api, account, db):
    user = account("dev@x.test")
    db.production = True
    assert api.get("/tasks").status_code == 401
    assert api.get("/tasks", headers=auth(user)).status_code == 401
    assert api.post("/auth/refresh", json={"refresh_token": user["refresh_token"]}).status_code == 401
    with db.connect() as conn:
        conn.execute("UPDATE account_limits SET until_at=now()")
        conn.execute("UPDATE user_sessions SET expires_at=now()")
        conn.execute("UPDATE login_logs SET created_at=now()-interval '31 days'")
        purge_expired(db)
        for table in ("account_limits", "user_sessions", "login_logs"):
            assert not conn.execute(f"SELECT 1 FROM {table}").fetchone()


def test_delete_reviewer_preserves_finished_work_and_returns_open_assignments(api, account, db):
    owner_user, reviewer_user = account("contract-owner@x.test"), account("reviewer-delete@x.test")
    owner, reviewer = auth(owner_user), auth(reviewer_user)
    team = api.post("/teams", headers=owner, json={"name": "合同组"}).json()["team"]["id"]
    invitation = api.post(
        "/teams/" + team + "/members",
        headers=owner,
        json={"email": reviewer_user["user"]["email"], "role": "reviewer"},
    ).json()["invitation"]["id"]
    assert api.post("/invitations/" + invitation + "/accept", headers=reviewer).is_success
    task = api.post("/tasks?mode=rules", headers=owner, files={"file": ("review.docx", sample())}).json()
    assert process_one(db)
    path = "/tasks/" + task["id"]
    version = {"version": task["version"], "decision_version": task["decision_version"]}
    assert (
        api.post(
            path + "/members",
            headers=owner,
            json=version | {"member": reviewer_user["user"]["email"], "role": "reviewer"},
        ).status_code
        == 201
    )
    findings = api.get(path, headers=owner).json()["findings"]
    finished, open_item = findings[0]["id"], findings[1]["id"]
    for finding in (finished, open_item):
        assert api.put(
            path + "/assignments/" + finding,
            headers=owner,
            json=version | {"assignee": reviewer_user["user"]["id"], "status": "open"},
        ).is_success
    saved = api.put(path + "/decisions/" + finished, headers=reviewer, json=version | {"action": "skip"})
    assert saved.is_success, saved.text
    assert api.post(
        "/auth/delete", headers=reviewer, json={"password": "myTestPass12!", "confirm": "注销账号"}
    ).is_success
    assert api.get(path, headers=reviewer).status_code == 401
    assert api.get("/tasks", headers=reviewer).status_code == 401
    assignments = api.get(path + "/collaboration", headers=owner).json()["assignments"]
    rows = {a["finding_id"]: a for a in assignments}
    assert rows[finished]["status"] == "approved"
    assert rows[finished]["assignee"] == reviewer_user["user"]["id"]
    assert rows[open_item]["status"] == "open"
    assert rows[open_item]["assignee"] == owner_user["user"]["id"]
    assert rows[open_item]["updated_by"] == owner_user["user"]["id"]
