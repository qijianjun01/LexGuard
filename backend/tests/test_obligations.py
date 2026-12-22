from lexguard.obligations import extract


def clauses(*values):
    return [
        {"id": f"c{index}", "anchor": f"正文第{index}段", "text": text}
        for index, text in enumerate(values, 1)
    ]


def finding(domain, clause_id, title="事项"):
    return {"domain": domain, "clause_id": clause_id, "title": title}


def test_extracts_explicit_date_and_keeps_source():
    result = extract(
        clauses("甲方应于2026年3月8日完成验收。"),
        [finding("acceptance", "c1", "验收日期")],
        "v1",
    )

    assert result[0]["date_rule"] == {
        "kind": "explicit",
        "text": "2026年3月8日",
        "due_date": "2026-03-08",
    }
    assert result[0]["due_date"] == "2026-03-08"
    assert result[0]["source"] == "甲方应于2026年3月8日完成验收。"


def test_extracts_relative_chinese_working_day_rule_without_guessing_due_date():
    result = extract(
        clauses("甲方收到交付物后十个工作日内完成验收。"),
        [finding("acceptance", "c1")],
        "v1",
    )

    assert result[0]["date_rule"] == {
        "kind": "relative",
        "text": "收到交付物后十个工作日",
        "base": "收到交付物",
        "count": 10,
        "unit": "个工作日",
        "offset_days": 10,
    }
    assert result[0]["due_date"] is None


def test_uses_domain_matched_context_clause_for_missing_date():
    result = extract(
        clauses("付款期限由甲方决定。", "付款应于2026年3月8日前完成。"),
        [finding("payment", "c1")],
        "v1",
    )

    assert result[0]["date_rule"]["kind"] == "explicit"
    assert result[0]["due_date"] == "2026-03-08"
    assert "2026年3月8日" in result[0]["source"]


def test_invalid_or_missing_dates_are_unconfirmed_and_ids_are_stable():
    first = extract(
        clauses("付款期限另行协商。"),
        [finding("payment", "c1")],
        "v1",
    )
    second = extract(
        clauses("付款期限另行协商。"),
        [finding("payment", "c1")],
        "v1",
    )

    assert first[0]["date_rule"]["kind"] == "unspecified"
    assert first[0]["status"] == "unconfirmed"
    assert first[0]["id"] == second[0]["id"]


def test_ignores_findings_without_supported_clause_or_domain():
    result = extract(
        clauses("验收后十日内付款。"),
        [finding("other", "c1"), finding("payment", "missing")],
        "v1",
    )

    assert result == []
