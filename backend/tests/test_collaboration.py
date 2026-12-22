from fastapi.testclient import TestClient

from lexguard.api import create_app


def version(task):
    return {"version": task["version"], "decision_version": task["decision_version"]}


def test_member_can_read_and_assign_but_cannot_approve(api, db, upload):
    task = upload()
    path = "/tasks/" + task["id"]
    member = api.post(
        path + "/members",
        json=version(task) | {"member": "two", "role": "reviewer"},
    )
    assert member.status_code == 201, member.text
    assert member.json()["member"]["role"] == "reviewer"

    with TestClient(
        create_app(db, worker=False),
        base_url="https://testserver",
        headers={"Authorization": "Bearer " + "b" * 40},
    ) as reviewer:
        assert reviewer.get("/tasks").json()[0]["id"] == task["id"]
        assert reviewer.get(path).status_code == 200
        workspace = reviewer.get(path + "/collaboration")
        assert workspace.status_code == 200
        assert {row["member"] for row in workspace.json()["members"]} == {"one", "two"}

        finding = task["findings"][0]["id"]
        assigned = reviewer.put(
            path + "/assignments/" + finding,
            json=version(task) | {"assignee": "two", "status": "in_review"},
        )
        assert assigned.status_code == 200, assigned.text
        assert assigned.json()["assignment"]["assignee"] == "two"

        comment = reviewer.post(
            path + "/comments",
            json=version(task) | {"finding_id": finding, "text": "请补充验收期限"},
        )
        assert comment.status_code == 201, comment.text

        approval = reviewer.put(
            path + "/approval",
            json=version(task) | {"status": "changes_requested", "note": "需要重新复核"},
        )
        assert approval.status_code == 403


def test_owner_can_approve_and_revoked_member_loses_access(api, db, upload):
    task = upload()
    path = "/tasks/" + task["id"]
    assert api.post(
        path + "/members",
        json=version(task) | {"member": "two", "role": "approver"},
    ).status_code == 201

    approval = api.put(
        path + "/approval",
        json=version(task) | {"status": "changes_requested", "note": "先补证据"},
    )
    assert approval.status_code == 200, approval.text
    assert approval.json()["approval"]["status"] == "changes_requested"

    removed = api.request(
        "DELETE",
        path + "/members/two",
        json=version(task),
    )
    assert removed.status_code == 200, removed.text

    with TestClient(
        create_app(db, worker=False),
        base_url="https://testserver",
        headers={"Authorization": "Bearer " + "b" * 40},
    ) as revoked:
        assert revoked.get(path).status_code == 404


def test_collaboration_rejects_stale_version_and_unknown_member(api, upload):
    task = upload()
    path = "/tasks/" + task["id"]
    stale = {"version": task["version"], "decision_version": 99}
    assert api.post(path + "/members", json=stale | {"member": "two", "role": "reviewer"}).status_code == 409
    assert api.post(
        path + "/members",
        json=version(task) | {"member": "unknown", "role": "reviewer"},
    ).status_code == 422
