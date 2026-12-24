from io import BytesIO
from uuid import UUID

from conftest import sample
from docx import Document

from lexguard.api import _compare_versions
from lexguard.workflow import process_one


def test_comparison_only_fetches_payloads_for_selected_versions(api, db):
    tid, (first, second, _) = upload_three(api, db)
    queries = []

    class RecordingConnection:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, statement, params=None):
            cursor = self.connection.execute(statement, params)
            if cursor.description:
                queries.append(
                    (statement, {column.name for column in cursor.description}, cursor.rowcount)
                )
            return cursor

    with db.connect() as conn, conn.transaction():
        _compare_versions(
            db, RecordingConnection(conn), UUID(tid), "one", UUID(first), UUID(second), access=True
        )

    heavy = {"source", "document", "report", "draft", "mapping", "exported"}
    assert all("source" not in columns and "draft" not in columns for _, columns, _ in queries)
    assert all(count <= 2 for _, columns, count in queries if columns & heavy)


def upload_three(api, db):
    first = api.post("/tasks?mode=rules", files={"file": ("a.docx", sample())})
    assert first.status_code == 202
    task = first.json()
    tid = task["id"]
    versions = [task["version"]]
    assert process_one(db)
    for text in ("验收期限为十日。", "付款期限为十日。"):
        response = api.post(
            f"/tasks/{tid}/versions",
            params={"base_version": versions[-1]},
            files={"file": ("b.docx", sample(text))},
        )
        assert response.status_code == 202
        versions.append(response.json()["version"])
        assert process_one(db)
    return tid, versions


def test_compare_any_versions_and_export(api, db):
    tid, (first, second, third) = upload_three(api, db)
    rows = api.get(f"/tasks/{tid}/versions").json()
    assert [(r["number"], r["version"]) for r in rows] == [(3, third), (2, second), (1, first)]
    assert [r["label"] for r in rows] == ["版本 3", "版本 2", "版本 1"]
    assert rows[0]["status"] == "review"
    assert rows[1]["summary"]["added"] == 1
    assert rows[2]["summary"]["added"] == 0
    for old, new, n, m in ((first, second, 1, 2), (first, third, 1, 3), (third, second, 3, 2)):
        params = {"from_version": old, "to_version": new}
        response = api.get(f"/tasks/{tid}/versions/compare", params=params)
        assert response.status_code == 200, response.text
        result = response.json()
        assert (result["from_number"], result["to_number"]) == (n, m)
        assert result["risk_comparison"]["status"] in ("complete", "partial")
        assert result["risk_comparison"]["before"]["total"] > 0
        assert "changes" in result and "counts" in result
        exported = api.post(f"/tasks/{tid}/versions/compare/export", params=params)
        assert exported.status_code == 200
        doc = Document(BytesIO(exported.content))
        assert any("风险" in p.text for p in doc.paragraphs)
    assert (
        api.get(
            f"/tasks/{tid}/versions/compare", params={"from_version": first, "to_version": first}
        ).status_code
        == 422
    )


def test_comparison_rejects_foreign_versions_and_unauthorized_access(api, db):
    tid, (first, second, _) = upload_three(api, db)
    other = api.post("/tasks?mode=rules", files={"file": ("other.docx", sample())}).json()
    params = {"from_version": first, "to_version": other["version"]}
    assert api.get(f"/tasks/{tid}/versions/compare", params=params).status_code == 404
    params["to_version"] = second
    headers = {"Authorization": "Bearer " + "b" * 40}
    assert api.get(f"/tasks/{tid}/versions/compare", params=params, headers=headers).status_code == 404
    assert (
        api.post(f"/tasks/{tid}/versions/compare/export", params=params, headers=headers).status_code
        == 404
    )


def test_missing_or_pending_report_is_unavailable(api, db):
    tid, (first, second, third) = upload_three(api, db)
    with db.connect() as conn:
        conn.execute(
            "UPDATE task_versions SET report=NULL WHERE task_id=%s AND version=%s", (tid, first)
        )
        conn.execute("UPDATE tasks SET status='processing' WHERE id=%s", (tid,))
    result = api.get(
        f"/tasks/{tid}/versions/compare", params={"from_version": first, "to_version": third}
    ).json()
    assert result["risk_comparison"]["status"] == "unavailable"
    assert result["risk_comparison"]["before"] is None
    assert result["risk_comparison"]["after"] is None
    assert result["risk_comparison"]["counts"]["resolved"] == 0
    result = api.get(
        f"/tasks/{tid}/versions/compare", params={"from_version": second, "to_version": third}
    ).json()
    assert result["risk_comparison"]["before"] is not None
    assert result["risk_comparison"]["after"] is None


def test_rules_compare_nonadjacent_versions_with_same_total_and_different_risks(api, db):
    def contract(lines):
        doc = Document()
        doc.add_paragraph("软件开发外包合同")
        for number, text in zip("一二三四五六", lines):
            doc.add_paragraph(f"第{number}条 {text}")
        data = BytesIO()
        doc.save(data)
        return data.getvalue()

    acceptance = "甲方应在交付后五个工作日内组织验收。"
    payment = "甲方应在验收后十日内支付首期款。"
    liability = "乙方承担无限责任。"
    ip = "甲方付清全部款项后取得软件著作权。"
    limited = "第一条约定的乙方累计赔偿责任不超过合同总价。"
    original = [acceptance, payment, liability, ip]
    docs = [
        contract([*original, "甲方有权随时解除合同。"]),
        contract(original),
        contract([liability, acceptance, payment, limited, ip, "尾款的付款期限由甲方决定。"]),
    ]
    task = api.post("/tasks?mode=rules", files={"file": ("v1.docx", docs[0])}).json()
    assert process_one(db)
    base = task["version"]
    versions = f"/tasks/{task['id']}/versions"
    for new in docs[1:]:
        result = api.post(versions, params={"base_version": base}, files={"file": ("new.docx", new)})
        assert result.status_code == 202
        base = result.json()["version"]
        assert process_one(db)

    params = {"from_version": task["version"], "to_version": base}
    result = api.get(versions + "/compare", params=params).json()
    assert api.get(versions + "/compare", params=params).json() == result
    risk = result["risk_comparison"]
    assert risk["status"] == "complete"
    assert risk["before"] == {"total": 2, "high": 2, "medium": 0, "low": 0}
    assert risk["after"] == {"total": 2, "high": 1, "medium": 1, "low": 0}
    assert risk["counts"] == dict(
        added=1, resolved=1, downgraded=1, upgraded=0, unchanged=0, uncertain=0
    )
    assert result["movement_counts"] == dict(moved=1, renumbered=4)
    assert result["counts"] == dict(added=2, removed=1, changed=0, unchanged=5)
    inverse = api.get(
        versions + "/compare", params={"from_version": base, "to_version": task["version"]}
    ).json()
    assert inverse["risk_comparison"]["counts"]["upgraded"] == 1
    assert inverse["risk_comparison"]["before"] == risk["after"]
    exported = api.post(versions + "/compare/export", params=params)
    doc = Document(BytesIO(exported.content))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert all(
        label in text for label in ("版本 1", "版本 3", "等级降低", "新增风险", "已消除", "重新编号")
    )
