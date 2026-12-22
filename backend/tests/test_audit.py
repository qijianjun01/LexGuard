from uuid import UUID, uuid4

from lexguard.api import record_event


class FakeDatabase:
    def __init__(self):
        self.sealed = []

    def seal(self, task_id, field, value):
        self.sealed.append((task_id, field, value))
        return b"sealed-event"


class FakeConnection:
    def __init__(self):
        self.calls = []

    def execute(self, query, params):
        self.calls.append((query, params))


def test_record_event_binds_task_versions_and_seals_payload():
    task_id = uuid4()
    version = uuid4()
    row = {"id": task_id, "version": version, "decision_version": 4}
    db = FakeDatabase()
    conn = FakeConnection()

    record_event(db, conn, row, "alice", "assignment_updated", {"finding_id": "f-1"})

    assert len(conn.calls) == 1
    query, params = conn.calls[0]
    assert "INSERT INTO workspace_events" in query
    event_id, bound_task, actor, action, bound_version, decision_version, payload = params
    assert isinstance(event_id, UUID)
    assert bound_task == task_id
    assert actor == "alice"
    assert action == "assignment_updated"
    assert bound_version == version
    assert decision_version == 4
    assert payload == b"sealed-event"
    assert db.sealed == [(task_id, f"event:{event_id}", {"finding_id": "f-1"})]
