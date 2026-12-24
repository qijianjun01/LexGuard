from lexguard.versions import compare_documents


def document(*clauses):
    return {
        "clauses": [
            {"id": f"c{index}", "anchor": anchor, "text": text}
            for index, (anchor, text) in enumerate(clauses, 1)
        ]
    }


def test_compare_documents_reports_added_removed_changed_and_unchanged():
    result = compare_documents(
        document(("正文第1段", "验收标准"), ("正文第2段", "付款期限"), ("正文第3段", "旧权属")),
        document(
            ("正文第1段", "验收标准"), ("正文第2段", "付款期限改为十日"), ("正文第4段", "新增保密")
        ),
    )

    assert result["counts"] == {"added": 1, "removed": 1, "changed": 1, "unchanged": 1}
    assert {change["kind"] for change in result["changes"]} == {
        "added",
        "removed",
        "changed",
        "unchanged",
    }


def test_compare_documents_keeps_duplicate_anchors_deterministic():
    result = compare_documents(
        document(("表1第1行", "旧一"), ("表1第1行", "旧二")),
        document(("表1第1行", "新一"), ("表1第1行", "旧二")),
    )

    assert result["counts"] == {"added": 0, "removed": 0, "changed": 1, "unchanged": 1}


def paragraphs(*texts):
    return document(*((f"正文第{i}段", text) for i, text in enumerate(texts, 1)))


def test_inserting_at_start_preserves_shifted_clauses():
    old = paragraphs(
        "第一条 付款期限十日。", "第二条 验收期限五日。", "第三条 违约金上限为合同金额10%。"
    )
    new = paragraphs("合同说明", *(c["text"] for c in old["clauses"]))
    result = compare_documents(old, new)
    assert result["counts"] == dict(added=1, removed=0, changed=0, unchanged=3)
    assert result["movement_counts"] == dict(moved=0, renumbered=0)


def test_moving_clause_and_renumbering_without_text_change():
    old = paragraphs("第一条 付款期限十日。", "第二条 验收期限五日。", "第三条 违约金上限10%。")
    new = paragraphs("第一条 违约金上限10%。", "第二条 付款期限十日。", "第三条 验收期限五日。")
    result = compare_documents(old, new)
    assert result["counts"] == dict(added=0, removed=0, changed=0, unchanged=3)
    assert result["movement_counts"] == dict(moved=1, renumbered=3)
    assert result["changes"][0]["moved"] and result["changes"][0]["renumbered"]
    assert result["changes"][0]["old"]["anchor"] == "正文第3段"


def test_renumbering_preserves_substantive_amount_changes():
    result = compare_documents(
        paragraphs("第一条 违约金为合同金额的10%，付款期限为2026年5月1日。"),
        paragraphs("第九条 违约金为合同金额的20%，付款期限为2026年5月2日。"),
    )
    assert result["counts"]["changed"] == 1
    assert result["changes"][0]["renumbered"]
    assert result["movement_counts"]["renumbered"] == 1


def test_duplicate_content_is_marked_ambiguous():
    result = compare_documents(paragraphs("付款期限十日", "付款期限十日"), paragraphs("付款期限十日"))
    assert all(c["ambiguous"] for c in result["changes"])
    assert result["counts"] == dict(added=0, removed=1, changed=0, unchanged=1)


def test_table_row_movement_and_exact_content_preference():
    result = compare_documents(
        document(("表1第1行", "项目；金额"), ("表1第2行", "首期；100元"), ("表1第3行", "尾款；200元")),
        document(("表1第1行", "项目；金额"), ("表1第2行", "尾款；200元"), ("表1第3行", "首期；100元")),
    )
    assert result["counts"] == dict(added=0, removed=0, changed=0, unchanged=3)
    assert result["movement_counts"]["moved"] == 1


def test_inserted_unrelated_clause_does_not_take_edited_clause_anchor():
    result = compare_documents(
        paragraphs("付款期限为验收合格后十日内支付全部合同价款。", "验收由双方书面确认。"),
        paragraphs(
            "合同签署地点为北京市。",
            "付款期限为验收合格后十五日内支付全部合同价款。",
            "验收由双方书面确认。",
        ),
    )
    assert result["counts"] == dict(added=1, removed=0, changed=1, unchanged=1)
    assert result["changes"][0]["kind"] == "added"
    assert result["changes"][1]["old"]["id"] == "c1"


def test_added_duplicate_is_ambiguous():
    result = compare_documents(paragraphs("付款期限十日"), paragraphs("付款期限十日", "付款期限十日"))
    assert all(change["ambiguous"] for change in result["changes"])


def test_number_added_removed_and_decimal_amounts_preserved():
    for old, new in (
        ("付款期限十日", "第一条 付款期限十日"),
        ("第一条 付款期限十日", "付款期限十日"),
        ("1.1 付款期限十日", "1.2 付款期限十日"),
    ):
        result = compare_documents(paragraphs(old), paragraphs(new))
        assert result["movement_counts"]["renumbered"] == 1
    for old, new in (
        ("1.1万元作为押金", "1.2万元作为押金"),
        ("1.5%为违约金", "1.6%为违约金"),
        ("金额为1.1万元", "金额为1.2万元"),
    ):
        result = compare_documents(paragraphs(old), paragraphs(new))
        assert result["counts"]["changed"] == 1
        assert result["movement_counts"]["renumbered"] == 0


def test_leading_values_and_clause_references_are_substantive_changes():
    for old, new in (
        ("1.1 万元", "1.2 万元"),
        ("1.5 %", "1.6 %"),
        ("1.1.2026", "1.2.2026"),
        ("1.1 万元；首期款", "1.2 万元；首期款"),
        ("第一条约定的乙方累计赔偿责任不超过合同总价。", "第二条约定的乙方累计赔偿责任不超过合同总价。"),
    ):
        result = compare_documents(document(("表1第2行", old)), document(("表1第2行", new)))
        assert result["counts"]["changed"] == 1, (old, new)
        assert result["movement_counts"]["renumbered"] == 0


def test_parenthesized_item_numbers_are_renumbering():
    for old, new in (("（一）付款十日", "（二）付款十日"), ("(1) 付款十日", "(2) 付款十日")):
        result = compare_documents(paragraphs(old), paragraphs(new))
        assert result["counts"]["unchanged"] == 1
        assert result["movement_counts"]["renumbered"] == 1
