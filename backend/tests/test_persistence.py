"""Integration tests against the isolated PostgreSQL database supplied by fixtures."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from cryptography.fernet import InvalidToken
from test_review import export_body

from lexguard.db import purge_expired
from lexguard.workflow import process_one


def version_body(task):
    return {"version": task["version"], "decision_version": task["decision_version"]}


def decision_body(task, action="skip"):
    return {**version_body(task), "action": action, "applicability_confirmed": True}


def finding_id(task):
    return task["findings"][0]["id"]


def race(callables):
    barrier = Barrier(len(callables))

    def run(call):
        barrier.wait(timeout=10)
        return call()

    with ThreadPoolExecutor(max_workers=len(callables)) as pool:
        return list(pool.map(run, callables))


def test_two_workers_can_initialize_a_fresh_database(db):
    # The checkpoint saver builds indexes concurrently on its first setup.
    # A second process must not block it with a long-lived active snapshot.
    race([db.migrate, db.migrate])
    with db.connect() as conn:
        assert conn.execute("SELECT 1 FROM migrations WHERE name='006_contract_profiles.sql'").fetchone()
        assert conn.execute("SELECT to_regclass('checkpoints') AS t").fetchone()["t"]


def test_concurrent_decisions_are_serialized(api, upload):
    task = upload()
    path = f"/tasks/{task['id']}/decisions/{finding_id(task)}"
    responses = race(
        [
            lambda: api.put(path, json=decision_body(task, "skip")),
            lambda: api.put(path, json=decision_body(task, "accept")),
        ]
    )
    assert sorted(r.status_code for r in responses) == [200, 409]
    saved = api.get(f"/tasks/{task['id']}").json()
    assert saved["decision_version"] == task["decision_version"] + 1
    assert len(saved["decisions"]) == 1


def test_concurrent_identical_decisions_are_idempotent(api, upload):
    task = upload()
    path = f"/tasks/{task['id']}/decisions/{finding_id(task)}"
    responses = race([lambda: api.put(path, json=decision_body(task)) for _ in range(2)])
    assert [r.status_code for r in responses] == [200, 200]
    saved = api.get(f"/tasks/{task['id']}").json()
    assert saved["decision_version"] == task["decision_version"] + 1
    assert len(saved["decisions"]) == 1


def test_resume_after_worker_restart_keeps_review_and_decisions(api, db, upload):
    task = upload()
    path = f"/tasks/{task['id']}"
    response = api.put(f"{path}/decisions/{finding_id(task)}", json=decision_body(task))
    assert response.status_code == 200
    before = api.get(path).json()
    # Simulate a worker dying after its checkpoint was published but before
    # it marked the task as waiting for human review.
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET status='processing' WHERE id=%s", (task["id"],))
    assert process_one(db)
    after = api.get(path).json()
    assert after["status"] == "review"
    assert after["decision_version"] == before["decision_version"]
    assert after["decisions"] == before["decisions"]
    assert after["findings"] == before["findings"]


def test_parallel_workers_do_not_duplicate_completed_work(api, db, upload):
    task = upload()
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET status='processing' WHERE id=%s", (task["id"],))
    results = race([lambda: process_one(db), lambda: process_one(db)])
    assert sorted(results) == [False, True]
    saved = api.get(f"/tasks/{task['id']}").json()
    assert saved["status"] == "review"
    assert saved["findings"] == task["findings"]


def test_expiry_removes_only_expired_task_and_its_checkpoints(api, db, upload):
    expired, live = upload(), upload()
    with db.connect() as conn:
        conn.execute(
            "UPDATE tasks SET expires_at=now()-interval '1 second' WHERE id=%s", (expired["id"],)
        )
    purge_expired(db)
    with db.connect() as conn:
        for table in ("tasks", "parts", "decisions"):
            column = "id" if table == "tasks" else "task_id"
            assert (
                conn.execute(
                    f"SELECT count(*) AS n FROM {table} WHERE {column}=%s", (expired["id"],)
                ).fetchone()["n"]
                == 0
            )
        for table in ("checkpoints", "checkpoint_writes", "checkpoint_blobs"):
            assert (
                conn.execute(
                    f"SELECT count(*) AS n FROM {table} WHERE thread_id=%s", (expired["id"],)
                ).fetchone()["n"]
                == 0
            )
    assert api.get(f"/tasks/{live['id']}").status_code == 200


def test_other_owner_cannot_read_modify_or_delete(api, upload):
    task = upload()
    path = f"/tasks/{task['id']}"
    headers = {"Authorization": "Bearer " + "b" * 40}
    assert api.get(path, headers=headers).status_code == 404
    assert (
        api.put(
            f"{path}/decisions/{finding_id(task)}", headers=headers, json=decision_body(task)
        ).status_code
        == 404
    )
    assert api.post(f"{path}/confirm", headers=headers, json=version_body(task)).status_code == 404
    assert api.post(f"{path}/export", headers=headers, json=export_body(task)).status_code == 404
    assert api.delete(path, headers=headers).status_code == 404
    assert api.get(path).status_code == 200


def test_delete_removes_all_owned_records(api, db, upload):
    task = upload()
    assert api.delete(f"/tasks/{task['id']}").status_code == 204
    with db.connect() as conn:
        assert (
            conn.execute("SELECT count(*) AS n FROM tasks WHERE id=%s", (task["id"],)).fetchone()["n"]
            == 0
        )
        for table in ("parts", "decisions"):
            assert (
                conn.execute(
                    f"SELECT count(*) AS n FROM {table} WHERE task_id=%s", (task["id"],)
                ).fetchone()["n"]
                == 0
            )
        for table in ("checkpoints", "checkpoint_writes", "checkpoint_blobs"):
            assert (
                conn.execute(
                    f"SELECT count(*) AS n FROM {table} WHERE thread_id=%s", (task["id"],)
                ).fetchone()["n"]
                == 0
            )


def test_encrypted_fields_are_bound_to_task_and_purpose(db):
    sealed = db.seal("task-a", "document", {"value": "private"})
    assert b"private" not in sealed
    assert db.read("task-a", "document", sealed) == {"value": "private"}
    with pytest.raises(InvalidToken):
        db.read("task-b", "document", sealed)
    with pytest.raises(InvalidToken):
        db.read("task-a", "report", sealed)
