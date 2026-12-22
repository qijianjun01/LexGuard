from lexguard.versions import compare_documents


def document(*clauses):
    return {"clauses": [{"id": f"c{index}", "anchor": anchor, "text": text} for index, (anchor, text) in enumerate(clauses, 1)]}


def test_compare_documents_reports_added_removed_changed_and_unchanged():
    result = compare_documents(
        document(("正文第1段", "验收标准"), ("正文第2段", "付款期限"), ("正文第3段", "旧权属")),
        document(("正文第1段", "验收标准"), ("正文第2段", "付款期限改为十日"), ("正文第4段", "新增保密")),
    )

    assert result["counts"] == {"added": 1, "removed": 1, "changed": 1, "unchanged": 1}
    assert {change["kind"] for change in result["changes"]} == {"added", "removed", "changed", "unchanged"}


def test_compare_documents_keeps_duplicate_anchors_deterministic():
    result = compare_documents(
        document(("表1第1行", "旧一"), ("表1第1行", "旧二")),
        document(("表1第1行", "新一"), ("表1第1行", "旧二")),
    )

    assert result["counts"] == {"added": 0, "removed": 0, "changed": 1, "unchanged": 1}
