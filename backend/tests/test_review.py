import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier
from uuid import uuid4

import httpx
from docx import Document

from lexguard import laws, model, workflow


def version(task):
    return {k: task[k] for k in ("version", "decision_version")}


def export_body(task, key="download-1"):
    return version(task) | {
        "task_id": task["task_id"],
        "contract_version": task["contract_version"],
        "idempotency_key": key,
    }


def save_all(api, task, *, edit=None):
    path = "/tasks/" + task["id"]
    for item in task["findings"]:
        fields = {"action": "accept", "applicability_confirmed": True}
        if edit and item["domain"] == "payment":
            fields.update(action="edit", text=edit)
        r = api.put(path + "/decisions/" + item["id"], json=version(task) | fields)
        assert r.status_code == 200, r.text
        task["decision_version"] = r.json()["decision_version"]
    return path


def test_confirm_export_idempotent_and_recovery(api, db, upload):
    task = upload()
    path = "/tasks/" + task["id"]
    assert len(task["findings"]) == 4 and all(i["verified"] for i in task["findings"])
    assert api.post(path + "/export", json=export_body(task)).status_code == 409
    assert api.post(path + "/confirm", json=version(task)).status_code == 409
    edit = "甲方应在验收通过后七个工作日内支付尾款。"
    save_all(api, task, edit=edit)
    data = version(task)
    assert api.post(path + "/confirm", json=data | {"version": str(uuid4())}).status_code == 409
    assert api.post(path + "/confirm", json=data | {"decision_version": 1}).status_code == 409

    def post(route):
        return api.post(path + "/" + route, json=export_body(task) if route == "export" else data)

    for route in ("confirm", "export"):
        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(post, [route, route])
        assert a.status_code == b.status_code == 200, (a.status_code, b.status_code)
        assert a.content == b.content
    doc = Document(BytesIO(a.content))
    assert len(doc.tables) == 4
    assert edit in [t.cell(2, 1).text for t in doc.tables]
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET mapping=NULL WHERE id=%s", (task["id"],))
    assert post("export").status_code == 409
    assert post("restore").status_code == 200
    assert post("export").content == a.content
    assert api.delete(path).status_code == 204
    assert post("restore").status_code == 404


def test_version_comparison_export_returns_docx(api, db, upload):
    task = upload()
    path = "/tasks/" + task["id"]
    old_version = task["version"]
    document = Document()
    for text in [
        "验收标准改为收到交付物后十日内反馈。",
        "付款期限由甲方决定。",
        "乙方承担无限责任。",
        "软件著作权自交付时起归甲方。",
        "联系人：张三，电话13812345678。",
    ]:
        document.add_paragraph(text)
    data = BytesIO()
    document.save(data)
    response = api.post(
        path + "/versions",
        params={"base_version": old_version},
        files={"file": ("new.docx", data.getvalue())},
    )
    assert response.status_code == 202, response.text
    assert workflow.process_one(db)
    current = api.get(path).json()
    response = api.post(
        path + "/versions/compare/export",
        params={"from_version": old_version, "to_version": current["version"]},
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    doc = Document(BytesIO(response.content))
    content = "\n".join(p.text for p in doc.paragraphs)
    content += "\n" + "\n".join(
        cell.text for table in doc.tables for row in table.rows for cell in row.cells
    )
    assert "版本差异修订稿" in content
    assert "验收标准改为收到交付物后十日内反馈。" in content


def test_missing_attachment_cannot_auto_verify(api, upload):
    task = upload(extra="验收细则见附件一。")
    assert task["missing_attachments"]
    assert not any(i["verified"] for i in task["findings"])
    path = save_all(api, task)
    assert api.post(path + "/confirm", json=version(task)).status_code == 200
    doc = Document(BytesIO(api.post(path + "/export", json=export_body(task)).content))
    assert len(doc.tables) == 1 and doc.tables[0].cell(0, 2).text == "未决原因"
    assert all(r.cells[2].text == "缺附件" for r in doc.tables[0].rows[1:])


def test_edit_different_basis_and_expired_source(api, upload, monkeypatch):
    task = upload()
    path = save_all(api, task, edit="改为转让知识产权，付款依据第十条。")
    assert api.post(path + "/confirm", json=version(task)).status_code == 200
    item = next(f for f in task["findings"] if f["domain"] == "payment")
    assert api.get(path).json()["decisions"][item["id"]]["issue"]
    monkeypatch.setattr(laws, "verify", lambda *args: False)
    doc = Document(BytesIO(api.post(path + "/export", json=export_body(task)).content))
    assert len(doc.tables) == 1 and doc.tables[0].cell(0, 2).text == "未决原因"
    assert {r.cells[2].text for r in doc.tables[0].rows[1:]} == {"问题项", "缺法源"}


def test_parallel_partial_failure_retry_and_sse(api, db, upload, monkeypatch):
    calls = []
    barrier = Barrier(2)

    def analyze(clauses, branch, missing, **kwargs):
        assert all("text" not in c and "13812345678" not in c["masked"] for c in kwargs["all_clauses"])
        calls.append(branch)
        result = model._result()
        if kwargs["retry_ids"] is None:
            barrier.wait(timeout=10)
            if branch == "trade":
                result.update(
                    error="model_timeout", failed_ids=["g_x"], failed_clauses=[clauses[0]["id"]]
                )
        else:
            assert kwargs["retry_ids"] == ["g_x"]
        return result

    monkeypatch.setattr(model, "analyze", analyze)
    task = upload("dual")
    assert task["metrics"]["errors"] == ["trade/model_timeout"]
    path = "/tasks/" + task["id"]
    assert api.post(path + "/retry", json=version(task)).status_code == 202
    assert workflow.process_one(db)
    result = api.get(path).json()
    assert result["status"] == "review" and not result["metrics"]["errors"]
    assert sorted(calls) == ["rights", "trade", "trade"]
    assert len(result["findings"]) == 4
    event, data, blank = api.get(path + "/events").text.splitlines()
    assert event == "event: completed" and data.startswith("data: ") and not blank
    assert json.loads(data[6:]) == {"event": "completed"} | {
        key: result[key] for key in (
            "task_id", "status", "step", "product_stage", "resume_target",
            "version", "contract_version", "decision_version",
        )
    }
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT checkpoint FROM checkpoints WHERE thread_id=%s", (task["id"],)
        ).fetchall()
    assert rows and "13812345678" not in json.dumps(rows, ensure_ascii=False)


def test_law_outage_and_model_failure(api, upload, monkeypatch):
    def unavailable(*args):
        raise TimeoutError

    monkeypatch.setattr(laws, "search", unavailable)
    task = upload("single")
    assert "all/model_unconfigured" in task["metrics"]["errors"]
    assert "payment/law_unavailable" in task["metrics"]["errors"]
    assert not any(row["verified"] for row in task["findings"])


def test_invalid_inputs(api, upload):
    assert api.get("/tasks", headers={"Authorization": "none"}).status_code == 401
    assert api.get("http://testserver/tasks").status_code == 400
    for filename in ("empty.docx", "bad.pdf"):
        assert api.post("/tasks", files={"file": (filename, b"junk")}).status_code == 422
    task = upload()
    for text in ("", " ", "a\x00", "x" * 4001, "⟦LG000001⟧"):
        r = api.put(
            "/tasks/" + task["id"] + "/decisions/" + task["findings"][0]["id"],
            json=version(task) | {"action": "edit", "text": text},
        )
        assert r.status_code == 422


def test_one_pass_actual_adapter_with_local_response(upload, monkeypatch):
    monkeypatch.setenv("LEXGUARD_MODEL", "mock")
    monkeypatch.setenv("LEXGUARD_BASE_URL", "https://mock.invalid/v1")
    monkeypatch.setenv("LEXGUARD_API_KEY", "test")
    calls = []

    def respond(url, **kwargs):
        content = kwargs["json"]["messages"][1]["content"]
        assert "13812345678" not in content and "张三" not in content
        clause = json.loads(content)["targets"][0]
        row = {
            "domain": "acceptance",
            "clause_id": clause["id"],
            "severity": "high",
            "title": "验收标准",
            "evidence": "以甲方满意",
            "suggestion": "约定验收期限",
            "reason": "标准不清晰",
            "message": "请补充标准",
        }
        calls.append(content)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps({"findings": [row]})}}]}
        )

    monkeypatch.setattr(model.httpx, "post", respond)
    task = upload("full")
    assert len(calls) == 1
    assert len(task["findings"]) == 1
    assert task["findings"][0]["verified"]
