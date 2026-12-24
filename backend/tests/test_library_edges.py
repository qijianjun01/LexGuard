"""Document-backed clauses, template download and boundary checks."""

from io import BytesIO
from uuid import uuid4

from docx import Document
from test_review import save_all, version

from lexguard import knowledge


def test_template_search_download_and_validation(api):
    data = dict(
        kind="template", contract_type="lease", title="租赁协议", body="承租人【待填写】\n押金按期返还。"
    )
    created = api.post("/knowledge", json=data)
    assert created.status_code == 201
    path = "/knowledge/" + created.json()["id"]
    assert api.get("/knowledge?contract_type=software").json()["items"] == []
    matches = api.get(
        "/knowledge", params={"q": "押金", "contract_type": "lease", "kind": "template"}
    ).json()
    assert len(matches["items"]) == 1 and not matches["next_offset"]
    download = api.get(path + "/docx")
    assert download.status_code == 200
    assert [p.text for p in Document(BytesIO(download.content)).paragraphs] == [
        data["title"],
        *data["body"].splitlines(),
    ]
    for suffix in ("/docx", "/versions"):
        assert api.get(path + suffix, headers={"Authorization": "Bearer " + "b" * 40}).status_code == 404
    for field in ("title", "body"):
        assert api.post("/knowledge", json=data | {field: " \t\n "}).status_code == 422
    assert api.get("/knowledge?offset=-1").status_code == 422


def confirmed_source(api, upload):
    task = upload()
    path = save_all(api, task)
    source = dict(task_id=task["id"], finding_id=task["findings"][0]["id"])
    endpoint = "/knowledge/from-decision"
    assert api.post(endpoint + "/preview", json=source).status_code == 409
    assert api.post(path + "/confirm", json=version(task)).is_success
    assert (
        api.post(
            endpoint + "/preview", json=source, headers={"Authorization": "Bearer " + "b" * 40}
        ).status_code
        == 404
    )
    preview = api.post(endpoint + "/preview", json=source)
    assert preview.is_success and preview.json()["body"] == task["findings"][0]["suggestion"]
    return source | dict(
        source_version=preview.json()["source_version"], confirmed=True, title="验收条款", body="验收。"
    )


def test_save_decision_second_pass_masks_amounts(api, upload, db):
    data = confirmed_source(api, upload)
    endpoint = "/knowledge/from-decision"
    assert api.post(endpoint, json=data | {"confirmed": False}).status_code == 422
    assert api.post(endpoint, json=data | {"source_version": str(uuid4())}).status_code == 409
    data["body"] = (
        "张三应在验收后10日支付人民币25,600.50元，首期3万元，另付￥1200，比例25%。电话13812345678。"
    )
    item = api.post(endpoint, json=data)
    assert item.status_code == 201, item.text
    saved = item.json()
    assert (
        saved["source_task_id"] == data["task_id"] and "10日" in saved["body"] and "25%" in saved["body"]
    )
    assert all(word not in saved["body"] for word in ("张三", "13812345678", "25,600", "3万", "1200"))
    assert api.get("/knowledge", params={"contract_type": "software", "q": "比例"}).json()["items"] == [
        saved
    ]
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET mapping=NULL WHERE id=%s", (data["task_id"],))
    assert api.post(endpoint, json=data).status_code == 409
    assert api.delete("/tasks/" + data["task_id"]).status_code == 204
    assert not api.get("/knowledge").json()["items"]


def test_redaction_cannot_overflow_title(api, upload):
    data = confirmed_source(api, upload)
    assert api.post("/knowledge/from-decision", json=data | {"title": "张三" * 70}).status_code == 422


def test_recheck_citation_when_saving_an_older_decision(api, upload, monkeypatch):
    from lexguard import laws

    data = confirmed_source(api, upload)
    monkeypatch.setattr(laws, "verify", lambda *args: False)
    assert api.post("/knowledge/from-decision", json=data).status_code == 409


def test_damaged_mapping_stops_knowledge_save(api, upload, db):
    data = confirmed_source(api, upload)
    with db.connect() as conn:
        conn.execute(
            "UPDATE tasks SET mapping=%s WHERE id=%s",
            (db.seal(data["task_id"], "mapping", {}), data["task_id"]),
        )
    assert api.post("/knowledge/from-decision", json=data).status_code == 409


def test_team_standard_matches_only_comparable_explicit_deadlines():
    snap = {"standards": [{"domain": "acceptance", "body": "验收不得超过10个工作日。"}]}
    for clause, expected in (
        ("验收期为15个工作日。", True),
        ("验收期为10个工作日。", False),
        ("验收期为15个自然日。", False),
        ("验收通过后15个工作日付款。", False),
    ):
        result = knowledge.apply_standards(
            {}, snap, [{"id": "c1", "anchor": "第一条", "masked": clause}]
        )
        assert bool(result["team_standards"][0]["notice"]) is expected
