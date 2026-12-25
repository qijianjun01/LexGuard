"""Export authorization, review invariants, and real Word / Excel containers."""

from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

from lxml import etree
from test_review import export_body, save_all, version

from lexguard import laws
from lexguard.documents import W
from lexguard.exports_api import replacement_span

OTHER = {"Authorization": "Bearer " + "b" * 40}


def payload(data, name="word/document.xml"):
    with ZipFile(BytesIO(data)) as package:
        assert package.testzip() is None
        return etree.fromstring(package.read(name))


def test_report_requires_current_review_scoped_access_and_mapping(api, upload, db):
    task = upload()
    path = "/tasks/" + task["id"]
    report = path + "/report/export"
    assert api.post(report, headers=OTHER, json=version(task)).status_code == 404
    assert api.post(report, json=version(task) | {"version": str(uuid4())}).status_code == 409
    first = api.post(report, json=version(task))
    assert first.status_code == 200, first.text[:120]
    assert first.content == api.post(report, json=version(task)).content
    text = "".join(payload(first.content).itertext())
    assert "合同风险审查报告" in text and "待复核" in text and "验收" in text
    assert "sample" in text and task["findings"][0]["citation"]["url"] in text
    assert (
        api.post(
            path + "/members", json=version(task) | {"member": "two", "role": "reviewer"}
        ).status_code
        == 201
    )
    assert api.post(report, headers=OTHER, json=version(task)).is_success
    assert api.request("DELETE", path + "/members/two", json=version(task)).is_success
    assert api.post(report, headers=OTHER, json=version(task)).status_code == 404
    with db.connect() as c:
        c.execute("UPDATE tasks SET mapping=NULL WHERE id=%s", (task["id"],))
    assert api.post(report, json=version(task)).status_code == 409


def test_tracked_export_requires_confirmed_owner_and_intact_preview(api, db, upload, monkeypatch):
    task = upload()
    path = save_all(api, task, edit="甲方应在验收通过后七个工作日内支付尾款。")
    data = version(task)
    preview = path + "/tracked/preview"
    export = path + "/tracked/export"
    assert api.post(preview, json=data).status_code == 409
    assert api.post(path + "/confirm", json=data).is_success
    assert api.post(preview, json=data, headers=OTHER).status_code == 404
    result = api.post(preview, json=data)
    assert result.status_code == 200, result.text[:100]
    summary = result.json()
    assert len(summary["applied"]) == 4, summary
    assert not summary["pending"]
    assert {item["original"] for item in summary["applied"]} == {
        "验收以甲方满意为准。",
        "付款期限由甲方决定。",
        "乙方承担无限责任。",
        "软件著作权自交付时起归甲方。",
    }
    assert api.post(export, json=data).status_code == 422
    assert api.post(export, json=data | {"preview_id": "a" * 64}).status_code == 409
    save = data | {"preview_id": summary["preview_id"]}
    assert api.post(export, json=save, headers=OTHER).status_code == 404
    assert api.post(export, json=save | {"decision_version": 0}).status_code == 409
    first = api.post(export, json=save)
    assert first.status_code == 200
    assert api.post(export, json=save).content == first.content
    tree = payload(first.content)
    assert len(tree.findall(".//" + W + "del")) == len(tree.findall(".//" + W + "ins")) == 4
    accepted = [
        "".join(n.text or "" for n in paragraph.iter(W + "t")) for paragraph in tree.iter(W + "p")
    ]
    assert all(change["text"] in accepted for change in summary["applied"])
    assert "七个工作日" in "".join(tree.itertext())
    assert "tracked_docx_exported" in {e["action"] for e in api.get(path + "/audit").json()}
    comparison = api.post(path + "/export", json=export_body(task))
    assert comparison.is_success and comparison.content != first.content
    with db.connect() as c:
        row = c.execute("SELECT id,source FROM tasks WHERE id=%s", (task["id"],)).fetchone()
        assert not payload(db.unpack(row, "source")).findall(".//" + W + "ins")
    monkeypatch.setattr(laws, "verify", lambda *args: False)
    assert api.post(export, json=save).status_code == 409
    assert len(api.post(preview, json=data).json()["pending"]) == 4


def test_precise_scope_preserves_numbering_other_sentences_conditions_and_table_cells():
    def span(text, anchor="正文第1段", replacement="双方按照清单验收。"):
        return replacement_span({"anchor": anchor, "text": text}, "以甲方满意", replacement)

    assert span("第十二条 验收以甲方满意为准。交付内容不变。") == "验收以甲方满意为准。"
    assert span("第1列：验收；第2列：验收以甲方满意为准。", "表1第1行") == "验收以甲方满意为准。"
    assert span("验收以甲方满意为准。", replacement="双方按清单验收") == "验收以甲方满意为准"
    assert span("验收以甲方满意为准，并在七日内付款。") is None
    assert span("除非另有约定验收以甲方满意为准。") is None
    assert span("验收以甲方满意为准。验收以甲方满意为准。") is None


def test_word_does_not_write_skipped_or_unverified_suggestions(api, upload):
    task = upload(extra="验收细则见附件一。")
    path = "/tasks/" + task["id"]
    for i, f in enumerate(task["findings"]):
        result = api.put(
            path + "/decisions/" + f["id"],
            json=version(task)
            | {"action": "skip" if i == 0 else "accept", "applicability_confirmed": True},
        )
        assert result.is_success
        task["decision_version"] = result.json()["decision_version"]
    assert api.post(path + "/confirm", json=version(task)).is_success
    preview = api.post(path + "/tracked/preview", json=version(task)).json()
    assert not preview["applied"] and preview["skipped"] == 1 and preview["pending"]
    assert (
        api.post(
            path + "/tracked/export", json=version(task) | {"preview_id": preview["preview_id"]}
        ).status_code
        == 409
    )


def test_calendar_export_scope_full_results_dates_and_permissions(api, upload):
    task = upload()
    path = "/calendar/export"
    base = {"task_id": task["id"], "version": task["version"], "format": "xlsx"}
    item = {
        "task_id": task["id"],
        "title": "按日回款",
        "domain": "payment",
        "due_date": "2027-01-01",
        "recurrence": {"unit": "days", "count": 61},
    }
    assert api.post("/calendar/obligations", json=item).is_success
    assert api.post(
        "/calendar/obligations", json={"title": "私人事项", "domain": "other", "due_date": "2027-02-02"}
    ).is_success
    assert api.post(path, json=base, headers=OTHER).status_code == 404
    assert api.post(path, json=base | {"version": str(uuid4())}).status_code == 409
    assert api.post(path, json={"format": "pdf"}).status_code == 422
    assert api.post(path, json=base | {"start": "2028-01-01", "end": "2027-01-01"}).status_code == 422
    assert api.post(path, json=base | {"status": "completed"}).status_code == 422
    export = api.post(path, json=base)
    assert export.status_code == 200
    assert "spreadsheetml" in export.headers["content-type"]
    assert api.post(path, json=base).content == export.content
    text = "".join(payload(export.content, "xl/worksheets/sheet1.xml").itertext())
    assert text.count("按日回款") == 61 and "私人事项" not in text and "sample" in text
    response = api.post(
        path,
        json={"format": "docx", "start": "2027-02-01", "end": "2027-02-28", "include_undated": False},
    )
    assert response.is_success
    text = "".join(payload(response.content).itertext())
    assert text.count("按日回款") == 28 and "私人事项" in text


def test_tracked_export_uses_confirmed_review(api, upload):
    task = upload()
    path = "/tasks/" + task["id"]
    save_all(api, task)
    data = version(task)
    assert api.post(path + "/confirm", json=data).is_success
    assert api.post(path + "/tracked/preview", json=data, headers=OTHER).status_code == 404
    preview = api.post(path + "/tracked/preview", json=data).json()
    params = data | {"preview_id": preview["preview_id"]}
    assert api.post(path + "/tracked/export", json=params).is_success
