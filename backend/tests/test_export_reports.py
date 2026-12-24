from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

from docx import Document

from lexguard.export_reports import calendar_export, risk_docx


def word_text(data):
    document = Document(BytesIO(data))
    return "\n".join(
        [paragraph.text for paragraph in document.paragraphs]
        + [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    )


def report_task():
    return {
        "title": "软件开发合同",
        "id": "task-12345678",
        "status": "confirmed",
        "version_number": 3,
        "contract_type": "software",
        "perspective": "developer",
        "created_at": "2026-12-23T10:30:00Z",
        "warnings": ["已发现修订，请核对原稿"],
        "missing_attachments": ["附件一：验收标准"],
        "metrics": {"errors": []},
        "findings": [
            {
                "id": "risk-1",
                "title": "验收期限不明确",
                "severity": "high",
                "risk_type": "commercial",
                "domain": "acceptance",
                "anchor": "正文第 3 段",
                "evidence": "甲方可随时决定验收结果。",
                "message": "期限可能不明确",
                "reason": "影响项目回款安排",
                "suggestion": "双方按清单验收。",
                "citation": {
                    "law": "中华人民共和国民法典",
                    "article": "第七百八十条",
                    "version": "2020 年 5 月 28 日通过",
                    "effective": "2021-01-01",
                    "quote": "承揽人完成工作的，应当向定作人交付工作成果。",
                    "applicability": "合同约定优先核对。",
                    "url": "https://www.court.gov.cn/example",
                },
                "verified": True,
                "issues": [],
            },
            {
                "id": "risk-2",
                "title": "待核对的付款问题",
                "severity": "medium",
                "risk_type": "legal",
                "domain": "payment",
                "anchor": "正文第 5 段",
                "evidence": "付款时间由甲方决定。",
                "message": "期限不确定",
                "suggestion": "建议明确期限。",
                "citation": None,
                "verified": False,
                "issues": ["法源暂不可用"],
            },
        ],
        "decisions": {
            "risk-1": {"action": "accept", "issue": None},
            "risk-2": {"action": "skip", "issue": "法源暂不可用"},
        },
        "team_standards": [{"title": "验收期限", "version": 2, "notice": "超过团队期限"}],
    }


def test_risk_docx_contains_review_status_and_evidence():
    content = word_text(risk_docx(report_task()))
    for value in (
        "合同风险审查报告",
        "软件开发合同",
        "高风险",
        "中风险",
        "风险统计",
        "法律风险",
        "商业风险",
        "待核实",
        "正文第 3 段",
        "甲方可随时决定验收结果。",
        "中华人民共和国民法典",
        "第七百八十条",
        "验收期限",
        "超过团队期限",
        "附件一：验收标准",
        "决定记录",
        "仅供合同风险提示",
    ):
        assert value in content


def test_risk_docx_treats_missing_and_partial_metrics_as_unknown():
    task = report_task()
    task.pop("metrics")
    task["findings"] = []
    content = word_text(risk_docx(task))
    assert "审查结果不完整" in content
    assert "高风险" in content


def test_incomplete_report_cites_original_without_approval_section():
    task = report_task()
    task["metrics"]["errors"] = ["审查服务暂不可用"]
    task["clauses"] = [{"id": "c1", "text": "完整条款原文，含上下文。"}]
    task["findings"][0]["clause_id"] = "c1"
    task["team_standards"][0]["body"] = "验收期最多十个工作日。"
    content = word_text(risk_docx(task))
    assert "审查结果不完整" in content
    assert "submitter-only" not in content and "待审批" not in content
    assert "完整条款原文，含上下文。" in content
    assert "验收期最多十个工作日。" in content


def test_calendar_identifies_obligations_from_older_versions():
    rows = [
        {
            "title": "付款",
            "task_title": "采购",
            "version_status": "historical",
            "version": "23908f32-e943-41f2-b477-788f042ae009",
        }
    ]
    assert "历史版本" in word_text(calendar_export(rows, "docx", title="计划"))
    with ZipFile(BytesIO(calendar_export(rows, "xlsx", title="计划"))) as archive:
        assert "历史版本" in archive.read("xl/worksheets/sheet1.xml").decode()


def test_calendar_docx_has_all_dates_and_completion_amounts():
    rows = [
        {
            "title": "第一期租金",
            "task_title": "租赁合同",
            "domain": "rent",
            "due_date": "2027-01-31",
            "actual_date": "2027-01-31",
            "amount": "3,200 元",
            "actual_amount": "3,200 元",
            "status": "completed",
            "revision": 1,
        },
        {"title": "验收后付款", "task_title": "软件合同", "status": "unconfirmed"},
    ]
    content = word_text(calendar_export(rows, "docx", title="2027 年履约计划"))
    for expected in (
        "2027 年履约计划",
        "第一期租金",
        "2027-01-31",
        "3,200 元",
        "已完成",
        "验收后付款",
        "待确认",
    ):
        assert expected in content


def test_xlsx_is_valid_ooxml_and_never_evaluates_external_formulas():
    rows = [
        {
            "title": '=HYPERLINK("https://example.test","点击")\x00',
            "task_title": "合同 & 采购",
            "domain": "payment",
            "due_date": "2027-01-10",
            "actual_date": None,
            "amount": "¥2,500",
            "actual_amount": None,
            "status": "unconfirmed",
        }
    ]
    data = calendar_export(rows, "xlsx", title="待办")
    with ZipFile(BytesIO(data)) as archive:
        assert archive.testzip() is None
        for name in archive.namelist():
            if name.endswith(".xml") or name.endswith(".rels"):
                ElementTree.fromstring(archive.read(name))
        workbook = archive.read("xl/workbook.xml").decode()
        sheet = archive.read("xl/worksheets/sheet1.xml").decode()
        assert "<workbook" in workbook and "<worksheet" in sheet
        assert 't="inlineStr"' in sheet and "HYPERLINK" in sheet
        assert "&amp;" in sheet and "\x00" not in sheet
        assert "<f>" not in sheet and "<f " not in sheet


def test_unsupported_calendar_export_format_is_rejected():
    import pytest

    with pytest.raises(ValueError):
        calendar_export([], "csv", title="待办")


def test_reports_are_byte_stable_for_the_same_saved_inputs():
    task = report_task()
    assert risk_docx(task) == risk_docx(task)
    rows = [{"title": "付款", "status": "unconfirmed"}]
    assert calendar_export(rows, "docx", title="待办") == calendar_export(rows, "docx", title="待办")
    assert calendar_export(rows, "xlsx", title="待办") == calendar_export(rows, "xlsx", title="待办")
