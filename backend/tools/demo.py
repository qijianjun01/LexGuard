"""Rehearse the actual HTTPS workflow on disposable synthetic contracts only."""

import argparse
import ssl
import time
from io import BytesIO
from pathlib import Path

import httpx
from docx import Document
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]


def make_contract(missing):
    doc = Document()
    doc.add_heading("软件开发委托合同（合成演示）", 0)
    doc.add_paragraph("甲方委托乙方开发库存管理软件。联系人：张三，电话13812345678。")
    doc.add_paragraph("第一条 验收以甲方满意为准。")
    if missing:
        doc.add_paragraph("验收功能范围详见附件一。")
    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    table.cell(0, 0).text = "第二条 付款"
    table.cell(0, 1).text = "付款期限由甲方决定。"
    doc.add_paragraph("第三条 乙方承担无限责任。")
    doc.add_paragraph("第四条 软件著作权自交付时起归甲方。")
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def run(client, directory, missing):
    name = "missing" if missing else "standard"
    payload = make_contract(missing)
    (directory / (name + ".docx")).write_bytes(payload)
    created = (
        client.post("/tasks?mode=rules", files={"file": (name + ".docx", payload)})
        .raise_for_status()
        .json()
    )
    path = "/tasks/" + created["id"]
    try:
        deadline = time.monotonic() + 90
        while True:
            task = client.get(path).raise_for_status().json()
            if task["status"] == "review":
                break
            if task["status"] == "failed" or time.monotonic() > deadline:
                raise RuntimeError("审查失败或超时")
            time.sleep(0.4)
        assert len(task["findings"]) == 4
        body = {"version": task["version"], "decision_version": task["decision_version"]}
        for f in task["findings"]:
            assert bool(f["verified"]) != missing
            decision = {
                "action": "skip" if missing else "accept",
                "applicability_confirmed": not missing,
            }
            if not missing and f["domain"] == "payment":
                decision.update(action="edit", text="甲方应在验收完成后十个工作日内支付本期款项。")
            res = client.put(path + "/decisions/" + f["id"], json=body | decision).raise_for_status()
            body["decision_version"] = res.json()["decision_version"]
        for _ in range(2):
            confirmation = client.post(path + "/confirm", json=body).raise_for_status().json()
        body.update(
            task_id=confirmation["task_id"],
            contract_version=confirmation["contract_version"],
            idempotency_key=f"demo-{body['version']}-{body['decision_version']}",
        )
        data = client.post(path + "/export", json=body).raise_for_status().content
        assert data == client.post(path + "/export", json=body).raise_for_status().content
        report = Document(BytesIO(data))
        count = sum(t.cell(0, 0).text == "原文位置" and len(t.columns) == 2 for t in report.tables)
        pending = len(report.tables[-1].rows) - 1 if missing else 0
        assert count == confirmation["revision_count"] == (0 if missing else 4)
        assert pending == confirmation["unresolved_count"]
        (directory / (name + "-review.docx")).write_bytes(data)
        print(f"{name} OK, revisions={count}, unresolved={pending}")
    finally:
        client.delete(path).raise_for_status()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "samples")
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    token = (
        dotenv_values(ROOT / ".env", interpolate=False)["LEXGUARD_TOKENS"].split(",")[0].split(":", 1)[1]
    )
    with httpx.Client(
        base_url=f"https://127.0.0.1:{args.port}",
        timeout=45,
        trust_env=False,
        headers={"Authorization": "Bearer " + token},
        verify=ssl.create_default_context(cafile=str(ROOT / ".local/cert.pem")),
    ) as client:
        for missing in (False, True):
            run(client, args.output, missing)
