from io import BytesIO

from docx import Document

from lexguard.documents import render_version_diff_docx


def content(data):
    doc = Document(BytesIO(data))
    return "\n".join(
        [p.text for p in doc.paragraphs]
        + [cell.text for table in doc.tables for row in table.rows for cell in row.cells]
    )


def test_comparison_exports_risks_and_moved_clauses():
    changes = [
        {
            "kind": "unchanged",
            "moved": True,
            "renumbered": True,
            "old": {"anchor": "第二条", "text": "付款十日"},
            "new": {"anchor": "第五条", "text": "付款十日"},
        },
        {"kind": "changed", "anchor": "验收", "old": {"text": "五日"}, "new": {"text": "十日"}},
    ]
    risk = {
        "status": "complete",
        "notice": "依据已有审查结果",
        "before": {"high": 1, "medium": 0, "low": 0, "total": 1},
        "after": {"high": 0, "medium": 1, "low": 0, "total": 1},
        "counts": {
            "added": 0,
            "resolved": 0,
            "upgraded": 0,
            "downgraded": 1,
            "unchanged": 0,
            "uncertain": 0,
        },
        "changes": [
            {
                "kind": "downgraded",
                "old": {"title": "付款风险", "anchor": "第二条", "severity": "high"},
                "new": {"title": "付款风险", "anchor": "第五条", "severity": "medium"},
            }
        ],
    }
    rendered = content(
        render_version_diff_docx(changes, "v1", "v2", risk_comparison=risk, from_number=1, to_number=2)
    )
    for expected in (
        "版本 1",
        "版本 2",
        "风险统计",
        "高风险",
        "降低",
        "付款风险",
        "条款移动",
        "重新编号",
        "第二条",
        "第五条",
        "五日",
        "十日",
    ):
        assert expected in rendered


def test_partial_and_unavailable_reports_do_not_invent_zero_statistics():
    for status in ("partial", "unavailable"):
        result = content(
            render_version_diff_docx(
                [],
                "v1",
                "v2",
                risk_comparison={
                    "status": status,
                    "notice": "版本审查尚未完成",
                    "before": {"high": 1, "medium": 0, "low": 0, "total": 1},
                    "after": None,
                    "counts": {},
                    "changes": [],
                },
            )
        )
        assert "版本审查尚未完成" in result
        assert "待核实" in result
        assert "已消除（新版未检出）" not in result


def test_legacy_call_and_invalid_xml_characters_are_safe():
    result = content(
        render_version_diff_docx(
            [{"kind": "added", "anchor": "条款\x00", "new": {"text": "内容\x01"}}],
            "v1",
            "v2",
        )
    )
    assert "新增条款" in result and "内容" in result
    assert "风险统计" not in result


def test_partial_report_distinguishes_known_absence_and_ambiguous_clauses():
    result = content(
        render_version_diff_docx(
            [{"kind": "changed", "ambiguous": True, "old": {"text": "旧"}, "new": {"text": "新"}}],
            "v1",
            "v2",
            risk_comparison={
                "status": "partial",
                "before": None,
                "after": {"high": 1, "total": 1},
                "counts": {"added": 1, "uncertain": 1},
                "changes": [
                    {"kind": "added", "old": None, "new": {"title": "新增项"}},
                    {"kind": "uncertain", "old": {"title": "待查项"}, "new": None},
                ],
            },
        )
    )
    assert "条款匹配待核实" in result
    assert "未检出" in result
    assert "待核实" in result
