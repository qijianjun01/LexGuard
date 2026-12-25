from io import BytesIO

from docx import Document
from test_review import export_body, save_all, version

from lexguard import laws


def test_untrusted_model_cannot_supply_statutory_basis():
    from lexguard.quality import build_report

    doc = {
        "clauses": [{"id": "a", "anchor": "正文第1段", "masked": "付款期限由甲方决定。"}],
        "warnings": [],
    }
    finding = dict(
        rule="model",
        title="回款延误",
        message="请明确期限",
        clause_id="a",
        domain="payment",
        evidence="付款期限由甲方决定",
        reason="依据《民法典》第999条甲方必须付款",
        suggestion="甲方应在验收后付款。",
    )
    row = build_report(doc, {"all": {"findings": [finding]}})["findings"][0]
    assert not row["verified"]
    assert "999" not in row["reason"]


def test_change_of_payment_obligation_needs_new_review(api, upload):
    task = upload()
    path = save_all(api, task, edit="甲方无需支付尾款，乙方承担全部费用。")
    payment = next(i for i in task["findings"] if i["domain"] == "payment")
    assert api.get(path).json()["decisions"][payment["id"]]["issue"]


def test_cached_copy_cannot_survive_withdrawal(api, upload, monkeypatch):
    task = upload()
    path = save_all(api, task)
    assert api.post(path + "/confirm", json=version(task)).status_code == 200
    first = api.post(path + "/export", json=export_body(task))
    assert first.status_code == 200
    assert Document(BytesIO(first.content)).tables[0].cell(2, 1).text
    monkeypatch.setattr(laws, "verify", lambda *args: False)
    assert api.post(path + "/export", json=export_body(task)).status_code == 409


def test_pending_at_confirmation_cannot_silently_upgrade(api, upload, monkeypatch):
    task = upload()
    path = save_all(api, task, edit="甲方应在验收通过后七个工作日内支付尾款。")
    with monkeypatch.context() as m:
        m.setattr(laws, "search", lambda domain: [])
        assert api.post(path + "/confirm", json=version(task)).status_code == 200
    result = api.post(path + "/export", json=export_body(task))
    doc = Document(BytesIO(result.content))
    assert all("七个工作日内支付尾款" not in cell.text for t in doc.tables for row in t.rows for cell in row.cells)
    assert doc.tables[-1].cell(1, 2).text == "问题项"
