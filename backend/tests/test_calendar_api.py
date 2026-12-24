from lexguard.obligations import extract_calendar


def test_calendar_manual_dependency_history_and_conflicts(api, upload):
    task = upload()
    body = {"task_id": task["id"], "title": "验收完成", "domain": "acceptance", "due_date": "2030-01-31"}
    created = api.post("/calendar/obligations", json=body)
    assert created.status_code == 201, created.text
    first = created.json()["items"][0]
    second = api.post(
        "/calendar/obligations",
        json={
            "task_id": task["id"],
            "title": "验收后付款",
            "domain": "payment",
            "depends_on": first["id"],
            "offset_count": 1,
            "offset_unit": "months",
        },
    ).json()["items"][0]
    assert second["due_date"] is None
    path = "/calendar/obligations/" + first["id"]
    done = api.patch(
        path,
        json={
            "revision": first["revision"],
            "status": "completed",
            "actual_date": "2030-01-31",
            "actual_amount": "100",
        },
    )
    assert done.is_success, done.text
    assert api.patch(path, json={"revision": first["revision"], "title": "旧页面"}).status_code == 409
    items = api.get("/calendar/obligations", params={"start": "2030-02-01", "end": "2030-02-28"}).json()[
        "items"
    ]
    assert next(i for i in items if i["id"] == second["id"])["due_date"] == "2030-02-28"
    history = api.get(path + "/history").json()["items"]
    assert len(history) >= 2
    undo = api.patch(path, json={"revision": done.json()["revision"], "status": "confirmed"})
    assert undo.is_success
    items = api.get("/calendar/obligations", params={"include_undated": True}).json()["items"]
    assert next(i for i in items if i["id"] == second["id"])["due_date"] is None


def test_calendar_recurring_paging_permissions_and_delete(api, upload):
    task = upload()
    created = api.post(
        "/calendar/obligations",
        json={
            "task_id": task["id"],
            "title": "分期付款",
            "domain": "payment",
            "due_date": "2030-01-31",
            "recurrence": {"unit": "months", "interval": 1, "count": 3},
        },
    )
    assert created.status_code == 201, created.text
    rows = created.json()["items"]
    assert [r["due_date"] for r in rows] == ["2030-01-31", "2030-02-28", "2030-03-31"]
    page = api.get(
        "/calendar/obligations", params={"start": "2030-01-01", "end": "2030-03-31", "limit": 1}
    ).json()
    assert len(page["items"]) == 1 and page["next_offset"] == 1
    other = {"Authorization": "Bearer " + "b" * 40}
    assert api.get("/calendar/obligations", headers=other).json()["items"] == []
    path = "/calendar/obligations/" + rows[0]["id"]
    assert (
        api.patch(
            path, headers=other, json={"revision": rows[0]["revision"], "title": "越权"}
        ).status_code
        == 404
    )
    assert api.delete(path, params={"revision": rows[0]["revision"]}).status_code == 204
    assert api.delete(path, params={"revision": rows[0]["revision"]}).status_code == 404


def test_calendar_standalone_and_new_version_preserve_history(api, upload):
    task = upload()
    standalone = api.post(
        "/calendar/obligations",
        json={
            "title": "独立事项",
            "domain": "other",
            "due_date": "2030-01-01",
        },
    )
    assert standalone.is_success, standalone.text
    item = standalone.json()["items"][0]
    assert item["task_id"] is None
    assert api.get("/calendar/obligations/" + item["id"] + "/history").is_success
    assert api.get("/tasks/" + task["id"] + "/obligations").is_success


def test_calendar_request_replay_and_changed_payload(api):
    body = {"title": "付款", "domain": "payment", "due_date": "2030-01-31"}
    headers = {"Idempotency-Key": "calendar-test-request-1"}
    first = api.post("/calendar/obligations", json=body, headers=headers)
    replay = api.post("/calendar/obligations", json=body, headers=headers)
    assert first.is_success and replay.json() == first.json()
    assert (
        api.post("/calendar/obligations", json=body | {"title": "其他"}, headers=headers).status_code
        == 409
    )
    assert len(api.get("/calendar/obligations").json()["items"]) == 1
    item = first.json()["items"][0]
    path = "/calendar/obligations/" + item["id"]
    change = {"revision": item["revision"], "status": "completed", "actual_date": "2030-01-30"}
    done = api.patch(path, json=change)
    assert done.is_success
    assert api.patch(path, json=change).json()["revision"] == done.json()["revision"]


def test_normal_clauses_and_installment_dates_are_extracted_without_findings():
    clauses = [
        {"id": "term", "text": "2028年1月1日起至2028年12月31日止。"},
        {"id": "accept", "text": "甲方于2028年1月31日完成验收。"},
        {"id": "pay", "text": "验收后十日内支付尾款。"},
        {"id": "schedule", "text": "每季度15日支付服务费3000元。"},
    ]
    result = extract_calendar(clauses, [], "v1")
    assert any(x["domain"] == "acceptance" for x in result)
    assert any(x["clause_id"] == "pay" and x["date_rule"]["kind"] == "relative" for x in result)
    assert len([x for x in result if x["clause_id"] == "schedule"]) == 4


def test_natural_day_payment_rule_is_relative():
    rows = extract_calendar([{"id": "pay", "text": "验收通过后10个自然日内支付尾款。"}], [], "v1")
    payment = next(r for r in rows if r["domain"] == "payment")
    assert payment["date_rule"]["kind"] == "relative"
    assert payment["date_rule"]["count"] == 10
    assert payment["date_rule"]["unit"] == "个自然日"
    assert payment["date_rule"]["base"] == "验收通过"


def test_legacy_manual_date_is_preserved(api, upload):
    task = upload(extra="验收通过后10日内支付尾款。")
    path = f"/tasks/{task['id']}/obligations"
    payment = next(r for r in api.get(path).json() if r["domain"] == "payment")
    response = api.put(
        path + "/" + payment["id"],
        json={
            "version": task["version"],
            "decision_version": task["decision_version"],
            "status": "confirmed",
            "due_date": "2030-05-20",
            "reminder_days": 2,
        },
    )
    assert response.is_success, response.text
    updated = next(r for r in api.get(path).json() if r["id"] == payment["id"])
    assert updated["due_date"] == "2030-05-20"


def test_linked_date_can_be_replaced_with_fixed_date(api):
    parent = api.post(
        "/calendar/obligations", json={"title": "验收", "domain": "acceptance", "due_date": "2030-01-01"}
    ).json()["items"][0]
    child = api.post(
        "/calendar/obligations",
        json={
            "title": "付款",
            "domain": "payment",
            "depends_on": parent["id"],
            "offset_count": 10,
            "offset_unit": "days",
        },
    ).json()["items"][0]
    path = "/calendar/obligations/" + child["id"]
    changed = api.patch(path, json={"revision": child["revision"], "due_date": "2030-02-01"})
    assert changed.is_success, changed.text
    assert changed.json()["due_date"] == "2030-02-01"
    assert changed.json()["depends_on"] is None


def test_calendar_version_archive_and_repeat_migration(api, db, upload):
    from conftest import sample

    from lexguard.workflow import process_one

    task = upload()
    path = "/calendar/obligations"
    created = api.post(
        path,
        json={
            "task_id": task["id"],
            "title": "人工验收",
            "domain": "acceptance",
            "due_date": "2030-01-01",
        },
    ).json()["items"][0]
    completed = api.patch(
        path + "/" + created["id"],
        json={"revision": created["revision"], "status": "completed", "actual_date": "2030-01-02"},
    )
    assert completed.is_success
    response = api.post(
        f"/tasks/{task['id']}/versions",
        params={"base_version": task["version"]},
        files={"file": ("v2.docx", sample("增加一项约定。"))},
    )
    assert response.status_code == 202, response.text
    assert process_one(db)
    history = api.get(path, params={"task_id": task["id"], "include_historical": True}).json()["items"]
    old = next(r for r in history if r["id"] == created["id"])
    assert old["version_status"] == "historical" and old["status"] == "completed"
    migrate = path + "/" + old["id"] + "/migrate"
    first = api.post(migrate, json={"revision": old["revision"]})
    assert first.is_success, first.text
    replay = api.post(migrate, json={"revision": old["revision"]})
    assert replay.is_success and replay.json()["id"] == first.json()["id"]
    assert first.json()["status"] == "unconfirmed"
    assert first.json()["actual_date"] is None
