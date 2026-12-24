"""Calendar queries must work beyond the recent-contract screen."""

from uuid import uuid4

from conftest import sample

from lexguard.workflow import process_one

PATH = "/calendar/obligations"


def test_calendar_is_not_limited_by_recent_contract_list(api, db):
    clauses = [{"id": "one", "anchor": "第一条", "text": "甲方于2029年6月15日支付开发费3000元。"}]
    ids = {uuid4() for _ in range(101)}
    with db.connect() as conn, conn.transaction(), conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO tasks(id,owner,version,mode,status,expires_at,source,document)
               VALUES(%s,'one',%s,'rules','review',now()+interval '1 day',%s,%s)""",
            [
                (
                    tid,
                    uuid4(),
                    db.seal(tid, "source", b"test"),
                    db.seal(tid, "document", {"clauses": clauses}),
                )
                for tid in ids
            ],
        )
    assert len(api.get("/tasks").json()) == 100
    query = {"start": "2029-06-15", "end": "2029-06-15", "limit": 60}
    first = api.get(PATH, params=query).json()
    assert first["next_offset"] == 60
    second = api.get(PATH, params=query | {"offset": 60}).json()
    assert second["next_offset"] is None
    assert {i["task_id"] for i in first["items"] + second["items"]} == {str(t) for t in ids}


def linked_items(api, task_id=None):
    parent = api.post(PATH, json={"title": "验收", "domain": "acceptance", "task_id": task_id}).json()[
        "items"
    ][0]
    child = api.post(
        PATH,
        json={
            "title": "尾款",
            "domain": "payment",
            "task_id": task_id,
            "depends_on": parent["id"],
            "offset_unit": "days",
            "offset_count": 10,
        },
    ).json()["items"][0]
    assert api.patch(PATH + "/" + child["id"], json={"revision": 1, "status": "confirmed"}).is_success
    assert api.patch(
        PATH + "/" + parent["id"],
        json={"revision": 1, "status": "completed", "actual_date": "2020-02-20"},
    ).is_success
    return child["id"]


def test_standalone_overdue_status_uses_calculated_date(api):
    identifier = linked_items(api)
    row = next(i for i in api.get(PATH).json()["items"] if i["id"] == identifier)
    assert row["due_date"] == "2020-03-01" and row["status"] == "overdue"


def test_calculated_due_date_survives_contract_archival(api, db, upload):
    task = upload()
    identifier = linked_items(api, task["id"])

    def read():
        rows = api.get(PATH, params={"include_historical": True}).json()["items"]
        return next(i for i in rows if i["id"] == identifier)

    assert read()["due_date"] == "2020-03-01"
    assert api.post(
        "/tasks/" + task["id"] + "/versions", files={"file": ("new.docx", sample())}
    ).is_success
    assert process_one(db)
    archived = read()
    assert archived["version_status"] == "historical" and archived["due_date"] == "2020-03-01"
