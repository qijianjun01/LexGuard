"""Knowledge references must never extend a contract's sharing permissions."""

from conftest import sample
from test_account_collaboration import auth

from lexguard.workflow import process_one


def test_selected_team_is_scoped_and_frozen_for_each_review(api, account, db):
    owner = auth(account("review-owner@x.test"))
    guest = auth(account("review-guest@x.test"))
    team = api.post("/teams", headers=owner, json={"name": "研发组"}).json()["team"]["id"]
    data = {
        "kind": "standard",
        "team_id": team,
        "contract_type": "software",
        "title": "验收基准",
        "body": "验收不得超过10个工作日。",
        "domain": "acceptance",
    }
    standard = api.post("/knowledge", headers=owner, json=data)
    assert standard.status_code == 201, standard.text
    endpoint = "/knowledge/" + standard.json()["id"]
    opts = {"params": {"team_id": team, "mode": "rules"}, "files": {"file": ("a.docx", sample())}}
    assert api.post("/tasks", headers=guest, **opts).status_code == 404
    created = api.post("/tasks", headers=owner, **opts)
    assert created.status_code == 202, created.text
    path = "/tasks/" + created.json()["id"]
    update = dict(
        title="验收基准", body="验收不得超过7个工作日。", domain="acceptance", enabled=True, version=1
    )
    assert api.put(endpoint, headers=owner, json=update).is_success
    assert process_one(db)
    task = api.get(path, headers=owner).json()
    (reference,) = task["team_standards"]
    assert reference["version"] == 1 and reference["body"] == data["body"]
    assert reference["kind"] == "commercial" and reference["finding_ids"]
    assert all(data["body"] not in str(f["citation"]) for f in task["findings"])
    with db.connect() as conn:
        frozen = conn.execute(
            "SELECT knowledge_snapshot FROM tasks WHERE id=%s", (task["id"],)
        ).fetchone()
        assert data["body"].encode() not in frozen["knowledge_snapshot"]

    invitation = api.post(
        "/teams/" + team + "/members",
        headers=owner,
        json={"email": "review-guest@x.test", "role": "reviewer"},
    ).json()["invitation"]["id"]
    member = api.post("/invitations/" + invitation + "/accept", headers=guest).json()["team"]
    guest_id = next(m["id"] for m in member["members"] if m["role"] == "reviewer")
    assert api.get(path, headers=guest).status_code == 404
    body = {
        "member": "review-guest@x.test",
        "role": "reviewer",
        "version": task["version"],
        "decision_version": 0,
    }
    assert api.post(path + "/members", headers=owner, json=body).is_success
    assert api.get(path, headers=guest).json()["team_standards"] == [reference]
    assert api.delete("/teams/" + team + "/members/" + guest_id, headers=owner).is_success
    response = api.get(path, headers=guest)
    assert response.status_code == 200 and not response.json().get("team_standards")
    assert data["body"] not in response.text

    assert api.post(path + "/versions", headers=owner, files=opts["files"]).is_success
    assert process_one(db)
    assert api.get(path, headers=owner).json()["team_standards"][0]["version"] == 2
    plain = api.post("/tasks?mode=rules", headers=owner, files=opts["files"]).json()
    assert process_one(db)
    assert not api.get("/tasks/" + plain["id"], headers=owner).json().get("team_standards")


def test_deletion_cleans_private_knowledge_and_independent_calendar(api, account, db):
    owner = auth(account("calendar-cleanup@x.test"))
    data = {"kind": "clause", "contract_type": "lease", "title": "租金", "body": "按月支付。"}
    item = api.post("/knowledge", headers=owner, json=data).json()["id"]
    assert api.put("/knowledge/" + item + "/favorite", headers=owner, json={"favorite": True}).is_success
    calendar = api.post(
        "/calendar/obligations",
        headers=owner,
        json={"title": "验收", "domain": "acceptance", "due_date": "2027-02-28"},
    ).json()["items"][0]["id"]
    assert api.post(
        "/auth/delete", headers=owner, json={"password": "myTestPass12!", "confirm": "注销账号"}
    ).is_success
    with db.connect() as conn:
        for table in (
            "knowledge_items",
            "knowledge_favorites",
            "knowledge_versions",
            "calendar_entries",
            "calendar_history",
        ):
            assert not conn.execute(f"SELECT 1 FROM {table}").fetchone(), (table, item, calendar)
