"""The ordinary comparison DOCX and its confirmation must describe the same review."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

from conftest import sample
from defusedxml.ElementTree import fromstring
from docx import Document
from test_review import export_body, save_all, version

from lexguard import documents, laws, workflow


def open_report(response):
    assert response.status_code == 200, response.content[:150]
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument")
    with ZipFile(BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        for name in archive.namelist():
            if name.endswith(".xml"):
                assert "⟦LG" not in "".join(fromstring(archive.read(name)).itertext())
    return Document(BytesIO(response.content))


def summary(doc):
    rows = [[cell.text for cell in row.cells] for row in doc.tables[-1].rows]
    assert rows[0] == ["原文位置", "审查项", "未决原因", "说明"]
    return rows[1:]


def test_confirmation_and_docx_distinguish_edited_skipped_and_revisions(api, upload):
    task = upload()
    edit = "甲方无需支付尾款。"
    path = save_all(api, task, edit=edit)
    by_domain = {item["domain"]: item for item in task["findings"]}
    skipped = by_domain["ip"]
    updated = api.put(path + "/decisions/" + skipped["id"], json=version(task) | {"action": "skip"})
    task["decision_version"] = updated.json()["decision_version"]
    confirmed = api.post(path + "/confirm", json=version(task)).json()
    assert confirmed == api.post(path + "/confirm", json=version(task)).json()
    items = confirmed["unresolved_items"]
    assert confirmed["unresolved_count"] == len(items) == confirmed["revision_count"] == 2
    assert "2" in confirmed["export_notice"] and "未决" in confirmed["export_notice"]
    assert items == api.get(path).json()["unresolved_items"]
    assert {i["finding_id"]: i["unresolved_reason"] for i in items} == {
        skipped["id"]: "user_skipped", by_domain["payment"]["id"]: "issue",
    }
    doc = open_report(api.post(path + "/export", json=export_body(confirmed)))
    assert len(doc.tables) == 3
    rows = summary(doc)
    assert {r[2] for r in rows} == {"问题项", "人工跳过"}
    for item in items:
        assert [item["anchor"], item["title"], item["unresolved_label"], item["message"]] in rows
    originals = {c["id"]: c["text"] for c in task["clauses"]}
    for table, finding in zip(
        doc.tables[:-1], [f for f in task["findings"] if f["domain"] in ("acceptance", "liability")],
        strict=True,
    ):
        fields = {row.cells[0].text: row.cells[1].text for row in table.rows}
        assert fields["合同原文"] == originals[finding["clause_id"]]
        assert fields["原文位置"] == finding["anchor"]
        assert fields["确认文本"] == finding["suggestion"]
        basis = fields["依据与说明"]
        assert "法律依据" in basis and "商业" in basis and finding["reason"] in basis
        for field in ("law", "article", "quote", "version", "url"):
            assert finding["citation"][field] in basis
    assert edit not in str(rows)
    assert skipped["suggestion"] not in str(rows)


def test_missing_attachments_and_law_allow_export_with_precise_summary(api, upload, monkeypatch):
    task = upload(extra="交付范围见附件一。")
    path = save_all(api, task)
    monkeypatch.setattr(laws, "verify", lambda *args: False)
    confirmation = api.post(path + "/confirm", json=version(task)).json()
    assert confirmation["revision_count"] == 0
    doc = open_report(api.post(path + "/export", json=export_body(task)))
    assert len(doc.tables) == 1
    rows = summary(doc)
    assert len(rows) == confirmation["unresolved_count"] == len(task["findings"]) + 1
    assert {r[2] for r in rows} == {"缺附件", "缺法源"}
    assert any("正文第6段" in r[0] and "附件一" in r[3] for r in rows)
    assert all(item["suggestion"] not in str(rows) for item in task["findings"])


def test_strict_export_request_and_concurrent_replay(api, db, upload):
    task = upload()
    path = save_all(api, task)
    body = export_body(task)
    url = path + "/export"
    assert api.post(url, json=body).status_code == 409
    assert api.post(path + "/confirm", json=version(task)).is_success
    for field in body:
        assert api.post(url, json={k: v for k, v in body.items() if k != field}).status_code == 422
    for change in ({"idempotency_key": ""}, {"idempotency_key": " "}, {"idempotency_key": "x" * 129},
                   {"contract_version": True}, {"contract_version": 0}):
        assert api.post(url, json=body | change).status_code == 422
    for change in ({"task_id": str(uuid4())}, {"contract_version": 2},
                   {"version": str(uuid4())}, {"decision_version": 0}):
        assert api.post(url, json=body | change).status_code == 409
    assert not api.get(path).json()["exported"]
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: api.post(url, json=body), range(2))
    open_report(a)
    assert a.content == b.content == api.post(url, json=body).content
    assert api.post(url, json=export_body(task, "retry-in-new-tab")).content == a.content
    assert sum(e["action"] == "docx_exported" for e in api.get(path + "/audit").json()) == 1
    assert api.get(path).json()["exported"]
    assert api.post(url, json=body | {"contract_version": 2}).status_code == 409
    uploaded = api.post(path + "/versions", files={"file": ("new.docx", sample("补充协议。"))}).json()
    assert not uploaded["exported"] and uploaded["contract_version"] == 2
    assert api.post(url, json=body).status_code == 409
    assert workflow.process_one(db)
    newer = api.get(path).json()
    save_all(api, newer)
    assert api.post(path + "/confirm", json=version(newer)).is_success
    assert api.post(url, json=export_body(newer)).status_code == 409
    assert not api.get(path).json()["exported"]
    open_report(api.post(url, json=export_body(newer, "download-2")))
    assert api.delete(path).is_success
    with db.connect() as conn:
        assert not conn.execute("SELECT 1 FROM comparison_exports").fetchone()


def test_cache_cleared_when_decision_version_changes(api, db, upload):
    task = upload()
    path = save_all(api, task)
    # Simulate a stale imported cache during review, without unlocking a confirmed task.
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET exported=%s", (db.seal(task["id"], "exported", b"old"),))
    saved = api.put(path + "/decisions/" + task["findings"][0]["id"], json=version(task) | {"action": "skip"})
    assert saved.json()["decision_version"] == task["decision_version"] + 1
    assert not saved.json()["exported"]
    with db.connect() as conn:
        assert conn.execute("SELECT exported FROM tasks").fetchone()["exported"] is None
    assert api.post(path + "/confirm", json=version(saved.json())).is_success
    assert not api.get(path).json()["exported"]


def test_mapping_and_report_fields_checked_before_first_export_and_replay(api, db, upload):
    task = upload()
    path = save_all(api, task)
    tid = task["id"]
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id=%s", (tid,)).fetchone()
        mapping = db.unpack(row, "mapping")
        token = next(t for t, value in mapping.items() if "13812345678" in value)
        report = db.unpack(row, "report")
        finding = report["findings"][0]
        finding.update(title="联系" + token, reason="核对" + token, suggestion="请致电" + token)
        conn.execute("UPDATE tasks SET report=%s", (db.seal(tid, "report", report),))
    assert api.post(path + "/confirm", json=version(task)).is_success
    url, body = path + "/export", export_body(task)
    with db.connect() as conn:
        for bad in (None, b"corrupt", db.seal(tid, "mapping", {}), db.seal(tid, "mapping", []),
                    db.seal(tid, "mapping", {token: 42}), db.seal(tid, "mapping", mapping | {"bad": "x"})):
            conn.execute("UPDATE tasks SET mapping=%s", (bad,))
            assert api.post(url, json=body).status_code == 409
        conn.execute("UPDATE tasks SET mapping=%s", (row["mapping"],))
        finding["reason"] = "未知占位符⟦LG999999⟧"
        conn.execute("UPDATE tasks SET report=%s", (db.seal(tid, "report", report),))
        assert api.post(url, json=body).status_code == 409
        assert not api.get(path).json()["exported"]
        finding["reason"] = "核对" + token
        conn.execute("UPDATE tasks SET report=%s", (db.seal(tid, "report", report),))
        first = api.post(url, json=body)
        doc = open_report(first)
        assert any("联系" + mapping[token] in p.text for p in doc.paragraphs)
        assert doc.tables[0].cell(2, 1).text == "请致电" + mapping[token]
        assert "核对" + mapping[token] in doc.tables[0].cell(3, 1).text
        conn.execute("UPDATE tasks SET mapping=NULL")
        assert api.post(url, json=body).status_code == 409
        assert api.post(path + "/restore", json=version(task)).is_success
        assert api.post(url, json=body).content == first.content
        invalid = documents.render_docx(
            [dict(title="旧稿", anchor="正文", original="原文", text="⟦LG999999⟧", basis="说明")], []
        )
        conn.execute("UPDATE tasks SET exported=%s", (db.seal(tid, "exported", invalid),))
        assert api.post(url, json=body).status_code == 409


def test_confirmation_lock_and_owner_scope_remain_in_force(api, upload):
    task = upload()
    path = save_all(api, task)
    assert api.post(path + "/confirm", json=version(task)).is_success
    assert api.put(
        path + "/decisions/" + task["findings"][0]["id"], json=version(task) | {"action": "skip"}
    ).status_code == 409
    assert api.get(path, headers={"Authorization": "Bearer " + "b" * 40}).status_code == 404
    assert not api.get(path).json()["exported"]


def test_law_withdrawal_before_download_keeps_edit_as_issue_on_replay(api, upload, monkeypatch):
    task = upload()
    edit = "甲方应在验收完成后五日内支付尾款。"
    path = save_all(api, task, edit=edit)
    assert api.post(path + "/confirm", json=version(task)).json()["unresolved_count"] == 0
    monkeypatch.setattr(laws, "verify", lambda *args: False)
    snapshot = api.get(path).json()
    payment = next(f for f in snapshot["findings"] if f["domain"] == "payment")
    assert payment["unresolved_reason"] == "issue"
    first = api.post(path + "/export", json=export_body(task))
    doc = open_report(first)
    assert len(doc.tables) == 1
    rows = summary(doc)
    assert [r[2:] for r in rows] == [
        [i["unresolved_label"], i["message"]] for i in snapshot["unresolved_items"]
    ]
    assert edit not in str(rows)
    assert api.post(path + "/export", json=export_body(task)).content == first.content


def test_real_table_anchor_and_numbered_attachment_locations(api, db):
    from tools.demo import make_contract

    file = Document(BytesIO(make_contract(False)))
    file.add_paragraph("范围见附件十一。")
    file.add_paragraph("细节见附件一。")
    buf = BytesIO()
    file.save(buf)
    task = api.post("/tasks", files={"file": ("table.docx", buf.getvalue())}).json()
    assert workflow.process_one(db)
    task = api.get("/tasks/" + task["id"]).json()
    path = save_all(api, task)
    confirmation = api.post(path + "/confirm", json=version(task)).json()
    result = open_report(api.post(path + "/export", json=export_body(task)))
    rows = summary(result)
    assert any(r[0] == "表1第1行" and r[2] == "缺附件" for r in rows)
    assert any(r[0] == "正文第6段" and r[3] == "附件十一" for r in rows)
    assert any(r[0] == "正文第7段" and r[3] == "附件一" for r in rows)
    assert len(rows) == confirmation["unresolved_count"]
    assert any("表1第1行" in p.text and "付款期限由甲方决定" in p.text for p in result.paragraphs)
