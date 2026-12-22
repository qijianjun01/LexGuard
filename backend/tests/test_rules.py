from lexguard.rules import context, routes, scan


def clause(identifier, text):
    return {"id": identifier, "anchor": "正文" + identifier, "masked": text}


def test_funds_condition_detects_payment_without_contradictory_absence():
    for word in ("款项", "尾款", "进度款"):
        hits = scan([clause("a", word + "须以客户回款为前提。")])
        assert [f["rule"] for f in hits if f["domain"] == "payment"] == ["third_party_payment"]
        assert not any(
            f["rule"] == "third_party_payment"
            for f in scan([clause("a", word + "不以客户回款为前提。")])
        )


def test_hits_are_verbatim_and_have_complete_review_fields():
    clauses = [
        clause("a", "验收以甲方满意为准。"),
        clause("b", "付款以第三方回款为前提。"),
        clause("c", "甲方有权随时解除合同。"),
        clause("d", "软件交付后即归甲方所有。"),
    ]
    hits = scan(clauses)
    assert {r["rule"] for r in hits} == {
        "subjective_acceptance",
        "third_party_payment",
        "unilateral_termination",
        "unconditional_ip_transfer",
    }
    texts = {c["id"]: c["masked"] for c in clauses}
    for hit in hits:
        assert hit["evidence"] in texts[hit["clause_id"]]
        assert all(hit[key] for key in ("title", "suggestion", "message", "reason"))
        assert hit["severity"] in {"high", "medium", "low"}


def test_negation_and_exception_do_not_trigger_positive_rules():
    clauses = [
        clause("a", "甲方不得无条件解除合同。"),
        clause("b", "付款不以第三方回款为前提。"),
        clause("c", "乙方不承担全部损失。"),
        clause("d", "除法律另有规定外，甲方无权随时解除合同。"),
    ]
    assert all(not r["clause_id"] for r in scan(clauses))


def test_missing_domains_are_unanchored_and_checked_across_clauses():
    hits = scan([clause("a", "验收标准见附件。"), clause("b", "付款期限见第三条。")])
    assert {r["rule"] for r in hits} == {"missing_liability", "missing_ip"}
    assert all(r["clause_id"] == r["evidence"] == "" for r in hits)
    assert scan([]) == []


def test_routes_include_unknown_and_multi_domain_clauses():
    clauses = [
        clause("a", "双方签署后生效。"),
        clause("b", "验收通过后支付款项。"),
        clause("c", "知识产权及违约责任另行约定。"),
        clause("d", "付款后转移知识产权。"),
    ]
    assert routes(clauses) == {"trade": ["a", "b", "d"], "rights": ["c", "d"]}
    assert routes([]) == {}


def test_context_is_bounded_and_prioritizes_references_and_definitions():
    clauses = [
        clause("a", "验收按第三条执行。"),
        clause("b", "本合同所称交付是指提交源码。"),
        clause("c", "第三条 验收标准为附件清单。"),
    ] + [clause(str(i), "验收事项" + "甲" * 2000) for i in range(20)]
    selected = context(clauses, "a")
    assert [c["id"] for c in selected[:3]] == ["a", "c", "b"]
    assert len(selected) == 8
    assert all(set(c) == {"id", "masked"} and len(c["masked"]) <= 1200 for c in selected)
    assert context(clauses, "missing") == []


def test_repeated_hits_are_deduplicated_per_clause_and_rule():
    hits = scan([clause("a", "验收以甲方满意为准。验收以甲方满意为准。")])
    assert sum(r["rule"] == "subjective_acceptance" for r in hits) == 1


def test_tail_of_long_clause_is_scanned():
    hits = scan([clause("a", "普通内容。" * 2000 + "甲方有权随时解除合同。")])
    assert any(r["rule"] == "unilateral_termination" for r in hits)


def test_settlement_exception_does_not_hide_unilateral_right():
    hits = scan([clause("a", "甲方有权随时解除合同，但应结算已完成的工作。")])
    assert any(r["rule"] == "unilateral_termination" for r in hits)


def test_reverse_reference_is_included_without_shared_domain():
    clauses = [
        clause("a", "第三条 交付范围见清单。"),
        clause("b", "依第三条确定验收范围。"),
        clause("c", "第四条 其他约定。"),
    ]
    assert [c["id"] for c in context(clauses, "a")] == ["a", "b"]
