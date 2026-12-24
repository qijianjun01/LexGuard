from fastapi.testclient import TestClient

from lexguard.api import create_app


def version(task):
    return {key: task[key] for key in ("version", "decision_version")}


def client_for(db):
    return TestClient(
        create_app(db, worker=False),
        base_url="https://testserver",
        headers={"Authorization": "Bearer " + "b" * 40},
    )


def add_member(api, task, role="reviewer"):
    response = api.post(
        "/tasks/" + task["id"] + "/members",
        json=version(task) | {"member": "two", "role": role},
    )
    assert response.status_code == 201, response.text


def assign(api, task, finding, assignee="two", status="open"):
    return api.put(
        "/tasks/" + task["id"] + "/assignments/" + finding,
        json=version(task) | {"assignee": assignee, "status": status},
    )


def decide(api, task, finding, action="skip"):
    return api.put(
        "/tasks/" + task["id"] + "/decisions/" + finding,
        json=version(task) | {"action": action},
    )


def test_only_assigned_reviewer_can_save_and_decision_completes_assignment(api, db, upload):
    task = upload()
    add_member(api, task)
    finding, other = [f["id"] for f in task["findings"][:2]]
    assert assign(api, task, finding).status_code == 200
    with client_for(db) as reviewer:
        assert decide(reviewer, task, other).status_code == 403
        response = decide(reviewer, task, finding)
        assert response.status_code == 200, response.text
        task["decision_version"] = response.json()["decision_version"]
        assignments = api.get("/tasks/" + task["id"] + "/collaboration").json()["assignments"]
        assert next(a for a in assignments if a["finding_id"] == finding)["status"] == "approved"
        assert decide(reviewer, task, finding).status_code == 200
        assert assign(reviewer, task, other, "one", "open").status_code == 403
        assert assign(reviewer, task, finding, "two", "approved").status_code == 403


def test_reopen_allows_same_decision_and_invalidates_previous_revision(api, db, upload):
    task = upload()
    add_member(api, task)
    finding = task["findings"][0]["id"]
    assert assign(api, task, finding).status_code == 200
    with client_for(db) as reviewer:
        response = decide(reviewer, task, finding)
        assert response.status_code == 200
        task["decision_version"] = response.json()["decision_version"]
        reopened = assign(api, task, finding, status="changes_requested")
        assert reopened.status_code == 200
        assert decide(reviewer, task, finding).status_code == 409
        task["decision_version"] = reopened.json()["decision_version"]
        response = decide(reviewer, task, finding)
        assert response.status_code == 200
        assert response.json()["decision_version"] == task["decision_version"] + 1
        assignments = api.get("/tasks/" + task["id"] + "/collaboration").json()["assignments"]
        assert next(a for a in assignments if a["finding_id"] == finding)["status"] == "approved"


def test_reviewer_can_claim_open_item_but_cannot_take_owner_assignment(api, db, upload):
    task = upload()
    add_member(api, task)
    first, second = [f["id"] for f in task["findings"][:2]]
    assert assign(api, task, first, "one").status_code == 200
    with client_for(db) as reviewer:
        assert assign(reviewer, task, first, "two", "in_review").status_code == 403
        assert assign(reviewer, task, second, "two", "in_review").status_code == 200


def test_returned_assignment_rejects_stale_decision(api, db, upload):
    task = upload()
    add_member(api, task)
    finding = task["findings"][0]["id"]
    assert assign(api, task, finding).is_success
    old = version(task) | {"id": task["id"]}
    for target in ("one", "two"):
        changed = assign(api, task, finding, target)
        assert changed.is_success
        task["decision_version"] = changed.json()["decision_version"]
    with client_for(db) as reviewer:
        assert decide(reviewer, old, finding).status_code == 409
        assert decide(reviewer, task, finding).is_success


def test_reviewer_cannot_claim_an_owner_decision(api, db, upload):
    task = upload()
    add_member(api, task)
    finding = task["findings"][0]["id"]
    task["decision_version"] = decide(api, task, finding).json()["decision_version"]
    with client_for(db) as reviewer:
        assert assign(reviewer, task, finding, "two", "in_review").status_code == 409
        assert decide(reviewer, task, finding).status_code == 403
