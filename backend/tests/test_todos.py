"""Collaboration actions must follow current membership and contract revisions."""

from test_review import version

SECOND = {"Authorization": "Bearer " + "b" * 40}


def test_revoking_reviewer_returns_their_work_to_the_owner(api, upload):
    task = upload()
    path = "/tasks/" + task["id"]
    item = task["findings"][0]["id"]
    data = version(task)
    assert api.post(path + "/members", json=data | {"member": "two", "role": "reviewer"}).is_success
    assert api.put(
        path + "/assignments/" + item, json=data | {"assignee": "two", "status": "open"}
    ).is_success
    assert api.request("DELETE", path + "/members/two", json=data).is_success
    rows = api.get(path + "/collaboration").json()["assignments"]
    assert [(r["assignee"], r["status"]) for r in rows] == [("one", "open")]
    assert api.get("/tasks/todos", headers=SECOND).json() == []
    assert api.get("/tasks/todos").json()[0]["finding_id"] == item
    assert api.post(path + "/members", json=data | {"member": "two", "role": "reviewer"}).is_success
    assert api.get("/tasks/todos", headers=SECOND).json() == []


def test_todos_filter_by_current_role_and_do_not_return_contract_data(api, db, upload):
    task = upload()
    path = "/tasks/" + task["id"]
    item = task["findings"][0]
    v = version(task)
    owner = api.get(path + "/collaboration").json()
    assert (owner["my_role"], owner["my_id"]) == ("owner", "one")
    assert api.get("/tasks/todos").json()[0]["kind"] == "review"
    assert api.get("/tasks/todos", headers=SECOND).json() == []
    assert api.post(path + "/members", json=v | {"member": "two", "role": "reviewer"}).is_success
    peer = api.get(path + "/collaboration", headers=SECOND).json()
    assert (peer["my_role"], peer["my_id"]) == ("reviewer", "two")
    assert api.put(
        path + "/assignments/" + item["id"], json=v | {"assignee": "two", "status": "open"}
    ).is_success
    result = api.get("/tasks/todos", headers=SECOND).json()
    assert len(result) == 1
    assert result[0]["kind"] == "assignment" and result[0]["finding_id"] == item["id"]
    assert result[0]["title"] == item["title"]
    assert (
        not {"source", "note", "document", "report", "draft", "evidence", "mapping"} & result[0].keys()
    )
    assert api.get("/tasks/todos?offset=1", headers=SECOND).json() == []
    assert api.get("/tasks/todos?offset=-1").status_code == 422
    assert api.put(
        path + "/decisions/" + item["id"], headers=SECOND, json=v | {"action": "skip"}
    ).is_success
    assert api.get("/tasks/todos", headers=SECOND).json() == []
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET expires_at=now() WHERE id=%s", (task["id"],))
    assert api.get("/tasks/todos").json() == []
