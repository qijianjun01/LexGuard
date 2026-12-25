"""SSE payloads carry progress metadata only; snapshots remain authoritative."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from conftest import sample
from test_review import save_all, version

from lexguard import api as task_api
from lexguard.workflow import process_one


def messages(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    result = []
    for frame in response.text.strip().split("\n\n"):
        label, data = frame.splitlines()
        assert data.startswith("data: ")
        payload = json.loads(data[6:])
        assert label == "event: " + payload["event"]
        assert set(payload) == {
            "event", "task_id", "status", "step", "product_stage", "resume_target",
            "version", "contract_version", "decision_version",
        }
        result.append(payload)
    return result


def test_sse_progress_then_failure_is_metadata_only(api, db, monkeypatch):
    task = api.post("/tasks", files={"file": ("private.docx", sample())}).json()
    path = "/tasks/" + task["id"]
    first = Event()
    read = task_api.page_snapshots

    def signal_first(*args, **kwargs):
        result = read(*args, **kwargs)
        first.set()
        return result

    monkeypatch.setattr(task_api, "page_snapshots", signal_first)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(api.get, path + "/events")
        try:
            assert first.wait(8)
        finally:
            with db.connect() as conn:
                conn.execute("UPDATE tasks SET status='failed',step='failed' WHERE id=%s", (task["id"],))
        response = future.result(timeout=10)
    data = messages(response)
    assert data[0]["event"] == "progress" and data[0]["status"] == "queued"
    assert data[-1]["event"] == "failed" and data[-1]["resume_target"] == "import"
    assert all(x["task_id"] == task["id"] and x["product_stage"] == "audit" for x in data)
    assert "13812345678" not in response.text and "private.docx" not in response.text


def test_sse_terminal_matches_persisted_stage_and_checks_owner(api, db, account):
    owner = account("stream@example.test")
    headers = {"Authorization": "Bearer " + owner["access_token"]}
    created = api.post("/tasks", headers=headers, files={"file": ("sample.docx", sample())}).json()
    url = "/tasks/" + created["id"] + "/events"
    assert api.get(url).status_code == 404
    assert api.get(url, headers={"Authorization": "Bearer invalid"}).status_code == 401
    assert process_one(db)
    (done,) = messages(api.get(url, headers=headers))
    assert done["event"] == "completed" and done["status"] == "review"
    snapshot = api.get(url.removesuffix("/events"), headers=headers).json()
    assert snapshot["clauses"] and snapshot["findings"]
    assert all(snapshot[key] == value for key, value in done.items() if key != "event")
    with db.connect() as conn:
        conn.execute("UPDATE user_sessions SET access_until=now()")
    assert api.get(url, headers=headers).status_code == 401
    assert api.get("/tasks", headers=headers).headers["cache-control"] == "no-store"


def test_sse_uses_current_decisions_on_reconnect(api, upload):
    task = upload(extra="附件一另行提供。")
    path = save_all(api, task)
    for stage in ("unresolved", "export"):
        snapshot = api.get(path).json()
        (event,) = messages(api.get(path + "/events"))
        assert event["event"] == "completed" and event["product_stage"] == stage
        assert all(value == snapshot[key] for key, value in event.items() if key != "event")
        if stage == "unresolved":
            assert api.post(path + "/confirm", json=version(task)).is_success
