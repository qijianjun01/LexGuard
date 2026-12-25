"""Versioned browser writes must remain compatible with the existing JSON API."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from conftest import sample
from test_review import export_body, save_all, version


def test_legacy_decision_and_confirmation_stay_compatible(api, upload):
    task = upload()
    path = save_all(api, task)
    response = api.post(path + "/confirm", json=version(task))
    assert response.is_success and response.json()["resume_target"] == "export"
    assert api.post(path + "/confirm", json=version(task)).json() == response.json()
    assert sum(e["action"] == "review_confirmed" for e in api.get(path + "/audit").json()) == 1


def test_workspace_write_replay_conflict_and_scoping(api, upload):
    task = upload()
    path = "/tasks/" + task["id"]
    url = path + "/decisions/" + task["findings"][0]["id"]
    body = export_body(task, "decision-1") | {"action": "skip"}
    for change in ({"contract_version": 2}, {"task_id": str(uuid4())}, {"decision_version": 3}):
        assert api.put(url, json=body | change).status_code == 409
    for field in ("task_id", "contract_version", "idempotency_key"):
        assert api.put(url, json={k: v for k, v in body.items() if k != field}).status_code == 422
        assert api.put(url, json=body | {field: None}).status_code == 422
    assert api.put(url, json=body | {"idempotency_key": ""}).status_code == 422
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(lambda _: api.put(url, json=body), range(2))
    assert first.is_success and first.json() == second.json()
    assert first.json()["decision_version"] == 1
    assert "idempotency_key" not in first.json()["decision"]
    assert api.put(url, json=body | {"idempotency_key": "late"}).status_code == 409
    assert api.put(url, json=body | {"action": "accept"}).status_code == 409
    assert api.put(url, json=body | {"decision_version": 1}).status_code == 409
    assert sum(e["action"] == "decision_saved" for e in api.get(path + "/audit").json()) == 1
    task["decision_version"] = 1
    save_all(api, task)
    assert api.post(path + "/confirm", json=export_body(task, "decision-1")).status_code == 409
    confirmation = export_body(task, "confirm-1")
    assert api.post(path + "/confirm", json=confirmation).is_success
    assert api.post(path + "/confirm", json=confirmation).is_success
    assert api.post(path + "/export", json=confirmation).status_code == 409
    assert api.post(path + "/export", json=export_body(task, "export-1")).is_success
    assert sum(e["action"] == "review_confirmed" for e in api.get(path + "/audit").json()) == 1


def test_workspace_retry_and_restore_replays(api, db):
    task = api.post("/tasks", files={"file": ("retry.docx", sample())}).json()
    path = "/tasks/" + task["task_id"]
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET status='failed',step='failed',mapping=NULL")
    restore = export_body(task, "restore")
    assert api.post(path + "/restore", json=restore).is_success
    assert api.post(path + "/restore", json=restore).is_success
    assert api.post(path + "/retry", json=restore).status_code == 409
    body = export_body(task, "retry")
    first = api.post(path + "/retry", json=body)
    assert first.status_code == 202
    assert api.post(path + "/retry", json=body).json() == first.json()
    assert api.post(path + "/retry", json=export_body(task, "stale")).status_code == 409
    assert api.get(path).json()["decision_version"] == 1


def test_workspace_keys_transaction_and_cleanup(api, db, upload):
    task = upload()
    tid = task["task_id"]
    path = "/tasks/" + tid
    assert not api.get(path).json()["can_confirm"]
    body = export_body(task, "client-key")
    # A rejected action must never reserve the key.
    assert api.post(path + "/confirm", json=body).status_code == 409
    url = path + "/decisions/" + task["findings"][0]["id"]
    assert api.put(url, json=body | {"action": "skip"}).is_success
    task["decision_version"] = 1
    save_all(api, task)
    assert api.get(path).json()["can_confirm"]
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM workspace_writes WHERE task_id=%s", (tid,)).fetchone()
        assert set(row) == {"task_id", "key_hash", "request_hash"}
        assert len(row["key_hash"]) == len(row["request_hash"]) == 32
        assert api.delete(path).status_code == 204
        assert not conn.execute("SELECT 1 FROM workspace_writes WHERE task_id=%s", (tid,)).fetchone()
