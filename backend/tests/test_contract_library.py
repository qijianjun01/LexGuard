"""Contract library access, metadata, personal organisation, and filtering tests."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from conftest import sample
from psycopg.conninfo import conninfo_to_dict, make_conninfo


def headers(result):
    return {"Authorization": "Bearer " + result["access_token"]}


def test_full_library_metadata_search_paging_type_status_and_risk(api, db):
    ids = []
    for index in range(3):
        response = api.post("/tasks?mode=rules", files={"file": (f"研发-{index}.docx", sample())})
        assert response.status_code == 202
        ids.append(response.json()["id"])
    result = api.get("/contracts", params={"q": "研发-1", "contract_type": "software"})
    assert result.status_code == 200, result.text
    assert [row["id"] for row in result.json()["items"]] == [ids[1]]
    item = result.json()["items"][0]
    assert item["title"] == "研发-1" and item["original_filename"] == "研发-1.docx"
    assert item["risks"] == {"high": 0, "medium": 0, "low": 0, "pending": 0, "total": 0}
    with db.connect() as conn:
        stored = conn.execute("SELECT contract_meta FROM tasks WHERE id=%s", (ids[1],)).fetchone()
    assert "研发-1".encode() not in stored["contract_meta"]
    first = api.get("/contracts", params={"status": "queued", "offset": 0, "limit": 2}).json()
    assert len(first["items"]) == 2 and first["next_offset"] == 2
    second = api.get("/contracts", params={"status": "queued", "offset": 2, "limit": 2}).json()
    assert {row["id"] for row in first["items"] + second["items"]} == set(ids)
    assert api.get("/contracts", params={"status": "impossible"}).status_code == 422
    assert api.get("/contracts", params={"risk": "unknown"}).status_code == 422
    assert api.get("/contracts", params={"status": "queued", "risk": "none"}).json()["items"] == []


def test_folder_favorites_bulk_metadata_and_version_conflict(api, upload):
    tasks = [upload(), upload()]
    folder = api.post("/contract-folders", json={"name": "法务复核"}).json()
    body = {
        "action": "move",
        "folder_id": folder["id"],
        "items": [{"task_id": t["id"], "version": t["version"]} for t in tasks],
    }
    result = api.post("/contracts/batch", json=body)
    assert result.status_code == 200 and all(x["success"] for x in result.json()["results"])
    fav = api.post("/contracts/batch", json=body | {"action": "favorite", "folder_id": None})
    assert all(x["success"] for x in fav.json()["results"])
    rows = api.get("/contracts", params={"folder_id": folder["id"], "favorites": True}).json()["items"]
    assert {x["id"] for x in rows} == {x["id"] for x in tasks}
    changed = api.patch(
        "/contracts/" + tasks[0]["id"], json={"version": tasks[0]["version"], "title": "软件外包合同"}
    )
    assert changed.status_code == 200 and changed.json()["title"] == "软件外包合同"
    stale = api.patch("/contracts/" + tasks[0]["id"], json={"version": str(uuid4()), "title": "过期"})
    assert stale.status_code == 409
    removed = api.post("/contracts/batch", json=body | {"action": "remove", "folder_id": None})
    assert all(x["success"] for x in removed.json()["results"])
    assert api.get("/contracts", params={"folder_id": folder["id"]}).json()["items"] == []
    assert api.get("/contract-folders").json()["items"][0]["count"] == 0
    assert api.patch("/contract-folders/" + folder["id"], json={"name": "项目归档"}).is_success
    assert api.delete("/contract-folders/" + folder["id"]).status_code == 204


def test_per_item_owner_delete_and_member_favorite_permissions(api, upload, account, db):
    task = upload()
    owner = account("contract-owner@x.test")
    member = account("contract-member@x.test")
    owner_headers = headers(owner)
    member_headers = headers(member)
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET owner=%s WHERE id=%s", (owner["user"]["id"], task["id"]))
        conn.execute(
            "UPDATE task_members SET member=%s WHERE task_id=%s AND role='owner'",
            (owner["user"]["id"], task["id"]),
        )
        conn.execute(
            """INSERT INTO task_members(task_id,member,role,created_by)
                     VALUES(%s,%s,'reviewer',%s)""",
            (task["id"], member["user"]["id"], owner["user"]["id"]),
        )
        conn.execute(
            """INSERT INTO task_assignments
                (task_id,finding_id,assignee,status,version,decision_version,updated_by)
               VALUES(%s,%s,%s,'open',%s,0,%s)""",
            (
                task["id"],
                task["findings"][0]["id"],
                member["user"]["id"],
                task["version"],
                owner["user"]["id"],
            ),
        )
    mine = api.get("/contracts", headers=member_headers, params={"assignee": "me"}).json()
    assert [x["id"] for x in mine["items"]] == [task["id"]]
    owned = api.get(
        "/contracts", headers=member_headers, params={"assignee": owner["user"]["id"]}
    ).json()
    assert [x["id"] for x in owned["items"]] == [task["id"]]
    people = api.get("/contract-assignees", headers=owner_headers).json()["items"]
    assert {p["id"] for p in people} == {
        owner["user"]["id"],
        member["user"]["id"],
    }
    assert (
        api.get("/contracts", headers=owner_headers, params={"assignee": member["user"]["id"]}).json()[
            "items"
        ][0]["id"]
        == task["id"]
    )
    folder = api.post("/contract-folders", headers=member_headers, json={"name": "个人归档"})
    assert folder.status_code == 201
    item = {"task_id": task["id"], "version": task["version"]}
    moved = api.post(
        "/contracts/batch",
        headers=member_headers,
        json={"action": "move", "folder_id": folder.json()["id"], "items": [item]},
    )
    assert moved.json()["results"][0]["success"]
    renamed = api.patch(
        "/contracts/" + task["id"],
        headers=member_headers,
        json={"version": task["version"], "title": "越权修改"},
    )
    assert renamed.status_code == 404
    denied = api.post(
        "/contracts/batch", headers=member_headers, json={"action": "delete", "items": [item]}
    )
    assert denied.json()["results"][0]["success"] is False
    mixed = api.post(
        "/contracts/batch",
        headers=owner_headers,
        json={"action": "delete", "items": [item, {"task_id": str(uuid4()), "version": str(uuid4())}]},
    )
    assert mixed.status_code == 200
    assert [x["success"] for x in mixed.json()["results"]] == [True, False]


def test_folder_and_contract_title_names_are_sanitized(api, db):
    response = api.post("/tasks?mode=rules", files={"file": (r"..\客户\隐私泄露版.docx", sample())})
    assert response.status_code == 202
    task_id = response.json()["id"]
    result = api.get("/tasks/" + task_id).json()
    assert result["title"] == "隐私泄露版" and result["original_filename"] == "隐私泄露版.docx"
    folder = api.post("/contract-folders", json={"name": "  我的房屋合同  "})
    assert folder.json()["name"] == "我的房屋合同"
    assert api.post("/contract-folders", json={"name": "我的房屋合同"}).status_code == 409


def test_generic_multipart_filename_remains_searchable_after_rename(api):
    task = api.post("/tasks?mode=rules", files={"file": ("contract.docx", sample())}).json()
    assert api.patch(
        "/contracts/" + task["id"], json={"version": task["version"], "title": "新名称"}
    ).is_success
    results = api.get("/contracts", params={"q": "CONTRACT.docx"}).json()["items"]
    assert len(results) == 1 and results[0]["title"] == "新名称"


def test_contract_search_paginates_past_one_hundred_rows(api, db):
    task_ids = [uuid4() for _ in range(101)]
    with db.connect() as conn, conn.transaction(), conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO tasks(id,owner,version,mode,status,expires_at,source,document)
               VALUES(%s,'one',%s,'rules','review',now()+interval '1 day',%s,%s)""",
            [
                (
                    tid,
                    uuid4(),
                    db.seal(tid, "source", b"test"),
                    db.seal(tid, "document", {"clauses": []}),
                )
                for tid in task_ids
            ],
        )
    first = api.get("/contracts", params={"limit": 40}).json()
    assert len(first["items"]) == 40 and first["next_offset"] == 40
    page2 = api.get("/contracts", params={"offset": 40, "limit": 40}).json()
    page3 = api.get("/contracts", params={"offset": 80, "limit": 40}).json()
    assert first["total_after_filters"] == 101
    assert len(first["items"] + page2["items"] + page3["items"]) == 101
    assert {item["id"] for item in first["items"] + page2["items"] + page3["items"]} == {
        str(tid) for tid in task_ids
    }


def test_library_never_treats_a_failed_review_as_risk_free(api, db, upload):
    task = upload()
    assert api.get("/contracts?risk=high").json()["items"][0]["id"] == task["id"]
    with db.connect() as conn:
        partial = db.seal(task["id"], "report", {"findings": [], "metrics": {"errors": ["timeout"]}})
        conn.execute("UPDATE tasks SET report=%s WHERE id=%s", (partial, task["id"]))
    assert not api.get("/contracts?risk=none").json()["items"]
    assert api.get("/contracts?risk=pending").json()["items"][0]["id"] == task["id"]


def test_batch_does_not_wait_for_another_users_private_row(api, db):
    response = api.post("/tasks?mode=rules", files={"file": ("locked.docx", sample())})
    task = response.json()
    options = conninfo_to_dict(db.url).get("options", "")
    db.url = make_conninfo(db.url, options=options + " -c lock_timeout=500")
    item = {"task_id": task["id"], "version": task["version"]}
    with db.connect() as conn, conn.transaction():
        conn.execute("SELECT id FROM tasks WHERE id=%s FOR UPDATE", (task["id"],))
        result = api.post(
            "/contracts/batch",
            json={"action": "favorite", "items": [item]},
            headers={"Authorization": "Bearer " + "b" * 40},
        )
        assert result.json()["results"][0]["status"] == 404


def test_parallel_batch_favorites_and_rejected_duplicates(api):
    tasks = [
        api.post("/tasks?mode=rules", files={"file": (name, sample())}).json()
        for name in ("one.docx", "two.docx")
    ]
    items = [{"task_id": task["id"], "version": task["version"]} for task in tasks]

    def favorite(rows):
        return api.post("/contracts/batch", json={"action": "favorite", "items": rows})

    assert favorite(items * 2).status_code == 422
    assert favorite([]).status_code == 422
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(favorite, [items, items[::-1]]))
    for rows, result in zip([items, items[::-1]], results, strict=True):
        assert result.json()["results"] == [{"task_id": i["task_id"], "success": True} for i in rows]
    assert len(api.get("/contracts?favorites=true").json()["items"]) == 2
