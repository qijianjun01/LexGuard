"""Regressions from reviewing the development contracts, never the independent set."""

import pytest

from lexguard import quality, rules


def clauses(*texts):
    return [dict(id=str(i), anchor=f"正文第{i}段", masked=t, text=t) for i, t in enumerate(texts, 1)]


def finding(domain, quote, **changes):
    return (
        dict(
            domain=domain,
            evidence=quote,
            title="需要复核",
            severity="high",
            clause_id="1",
            rule="model",
            reason="有履行风险",
            suggestion="另行核对具体范围。",
            message="请核对。",
        )
        | changes
    )


def report(rows, *items, scan=False):
    doc = {"clauses": rows, "warnings": [], "missing_attachments": []}
    parts = {"all": {"findings": items}}
    if scan:
        parts["rules"] = {"findings": rules.scan(rows)}
    return [f for f in quality.build_report(doc, parts)["findings"] if f["clause_id"]]


@pytest.mark.parametrize(
    ("domain", "text"),
    [
        ("payment", "验收通过后十日内支付尾款。"),
        ("payment", "付款不以第三方回款为前提。"),
        ("acceptance", "交付后七日内按测试清单验收。"),
        ("liability", "双方各自承担违约造成的实际损失。"),
        ("ip", "既有技术仍归乙方，定制软件付清价款后归甲方。"),
    ],
)
def test_ordinary_terms_cannot_become_high_by_model_assertion(domain, text):
    items = report(clauses(text), finding(domain, text), scan=True)
    assert not any(i["severity"] == "high" for i in items)


def test_model_can_identify_serious_risks_beyond_rule_phrases():
    text = "甲方可无限期扣留项目尾款。"
    assert report(clauses(text), finding("payment", text))[0]["severity"] == "high"


def test_severity_accounts_for_explicit_limits_and_objective_scope():
    rows = clauses(
        "甲方有权随时解除合同，但应结算已完成工作并补偿乙方的合理费用。",
        "乙方承担全部损失，但累计赔偿以本合同总价为上限。",
        "交付时点以甲方认可的项目日程为准。",
    )
    hits = [r for r in rules.scan(rows) if r["clause_id"]]
    assert [(r["clause_id"], r["severity"]) for r in hits] == [("1", "medium"), ("2", "medium")]


def test_unprotected_allocation_is_high_even_with_alternative_wording():
    rows = clauses(
        "系统能否通过验收完全取决于甲方的主观满意程度。",
        "甲方在收到最终客户支付的全部款项后方才向乙方付款。",
        "乙方的赔偿责任不设上限。",
        "乙方的既有技术及通用组件一并归甲方所有。",
    )
    assert {r["domain"] for r in rules.scan(rows) if r["severity"] == "high"} == {
        "acceptance",
        "payment",
        "liability",
        "ip",
    }


def test_context_links_trade_domains_and_resolves_article_subsections():
    rows = clauses(
        "验收按第3条第2款办理。", "尾款在五日内付清。", "第三条 示范流程", "验收见第3条第2款。"
    )
    selected = rules.context(rows, "1")
    assert selected[1]["id"] == "3"
    assert "2" in {c["id"] for c in selected}
    assert "1" in {c["id"] for c in rules.context(rows, "3")}


def test_cross_reference_limits_only_the_specified_payment():
    rows = clauses(
        "第一条 首款以第三方回款为前提。",
        "第二条 尾款以第三方回款为前提。",
        "第一条所述款项最迟在交付后三十日内支付。",
    )
    payments = [x for x in rules.scan(rows) if x["domain"] == "payment"]
    assert [(x["clause_id"], x["severity"]) for x in payments] == [("1", "medium"), ("2", "high")]
    assert payments[0]["related_clause_ids"] == ["3"]


def test_context_does_not_move_payment_omission_to_acceptance():
    rows = clauses("按功能清单验收。", "验收通过次日支付全款。")
    model = finding("payment", "按功能清单验收", title="未约定付款节点")
    assert report(rows, model) == []


def test_identical_terms_retain_all_locations_but_distinct_terms_survive():
    rows = clauses("付款时间由甲方决定。", "付款时间由甲方决定。", "尾款以客户回款为前提。")
    items = report(rows, finding("payment", "甲方决定", clause_id="2"), scan=True)
    assert len(items) == 2
    assert items[0]["related_clause_ids"] == ["2"]
    assert items[1]["clause_id"] == "3"


def test_repeated_model_phrasing_merges_without_hiding_an_independent_liability():
    rows = clauses("乙方赔偿责任不设上限。甲方可以随时解除合同。")
    hits = report(
        rows,
        finding("liability", "赔偿责任不设"),
        finding("liability", "责任不设上限"),
        finding("liability", "甲方可以随时解除合同"),
    )
    assert len(hits) == 2


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("甲方赔偿责任总额不超过合同金额，乙方承担全部损失。", ["high"]),
        ("甲方有权无限期推迟验收，逾期未验收不视为通过。", ["high"]),
        ("甲方有权随时解除合同的条款不适用于本项目。", []),
    ],
)
def test_wrong_party_and_negated_protections(text, expected):
    assert [i["severity"] for i in rules.scan(clauses(text)) if i["clause_id"]] == expected


def test_risk_type_assessed_separately_from_severity():
    rows = clauses(
        "违约金即使过分高于损失，乙方也不得请求法院调减。",
        "付款时间由甲方决定。",
        "双方以书面方式通知验收。",
    )
    results = report(
        rows, finding("acceptance", "书面方式通知验收", clause_id="3", severity="low"), scan=True
    )
    types = {r["risk_type"]: r for r in results}
    assert types["legal"]["citation"]["id"] == "civil-585"
    assert types["legal"]["severity"] == "medium"
    assert types["commercial"]["severity"] == "high"
    assert types["optimization"]["severity"] == "low"
    assert all(r["kind"] == "negotiation" for r in results)


def test_legal_issue_not_approved_if_source_is_missing(monkeypatch):
    monkeypatch.setattr(quality.laws, "search", lambda d: [])
    items = report(clauses("乙方不得请求调减违约金。"), scan=True)
    assert items[0]["risk_type"] == "legal"
    assert not items[0]["verified"] and items[0]["citation"] is None


def test_export_shows_categories_and_severity_after_confirmation(api, upload):
    from io import BytesIO

    from docx import Document
    from test_review import export_body, save_all, version

    task = upload(extra="乙方不得请求法院调减违约金。")
    path = save_all(api, task)
    assert api.post(path + "/confirm", json=version(task)).status_code == 200
    doc = Document(BytesIO(api.post(path + "/export", json=export_body(task)).content))
    titles = [p.text for p in doc.paragraphs]
    assert any("中风险" in t and "法律风险" in t for t in titles)
    assert any("高风险" in t and "商业风险" in t for t in titles)


def test_incomplete_duplicate_cannot_be_verified():
    rows = clauses("甲方有权随时解除合同。", "甲方有权随时解除合同。")
    parts = {
        "rules": {"findings": rules.scan(rows)},
        "rights": {"findings": [], "error": "model_timeout", "failed_clauses": ["2"]},
    }
    result = quality.build_report({"clauses": rows, "warnings": []}, parts)
    assert not result["findings"][0]["verified"]


def test_related_clause_does_not_silence_distinct_risks():
    rows = clauses("乙方赔偿责任不设上限，甲方可随时解除合同。")
    items = report(
        rows,
        finding("liability", "乙方赔偿责任不设上限，甲方可随时解除合同", title="赔偿失控"),
        finding("liability", "甲方可随时解除合同", title="任意解除"),
    )
    assert len(items) == 2


def test_acceptance_deadline_gap_is_not_reported_twice():
    rows = clauses("交付后按清单验收。", "验收合格后三天内付款。", "验收后尾款以第三方回款为前提。")
    hits = report(
        rows,
        finding("acceptance", "按清单验收", title="验收未约定时限", severity="medium"),
        finding("payment", "验收合格后三天内付款", clause_id="2", title="付款取决于验收，缺少验收时限"),
        finding("payment", "尾款以第三方回款为前提", clause_id="3", title="付款受第三方制约"),
    )
    assert [(h["clause_id"], h["severity"]) for h in hits] == [("1", "medium"), ("3", "high")]
    assert hits[0]["related_clause_ids"] == ["2"]


@pytest.mark.parametrize(
    ("domain", "text"),
    [
        ("acceptance", "是否合格仅凭甲方一人裁定，乙方须持续修改直至其同意。"),
        ("payment", "在总包单位拨付对应工程款之前，甲方不负付款义务。"),
        ("ip", "甲方独占乙方项目启动前开发的全部通用工具的著作权。"),
        ("liability", "如甲方要求，乙方须赔偿全部可预期利润，赔付额没有上限。"),
    ],
)
def test_material_variants_are_not_demoted_by_vocabulary(domain, text):
    assert report(clauses(text), finding(domain, text))[0]["severity"] == "high"


def test_unrelated_model_title_cannot_select_termination_law():
    quote = "乙方赔偿全部损失"
    result = report(clauses(quote), finding("liability", quote, title="可能导致解除合同"))
    assert result[0]["citation"]["id"] == "civil-584"


@pytest.mark.parametrize(
    "text",
    [
        "甲方取得软件技术及其原有版本的一切权利。",
        "交付后，购买人取得技术组件的所有权利，开发人不得再使用。",
        "甲方享有数据处理工具的全部权利。",
    ],
)
def test_rights_routing_does_not_require_explicit_copyright_keyword(text):
    rows = clauses(text)
    assert rules.routes(rows)["rights"] == ["1"]
    assert all(r["rule"] != "missing_ip" for r in rules.scan(rows))


@pytest.mark.parametrize(
    ("domain", "text"),
    [
        ("payment", "甲方可将全部未付价款冲抵经营损失。"),
        ("liability", "乙方如有任何违约应退还全部已付款并另付合同总价两倍作为违约金。"),
        ("acceptance", "验收需经内部审批，甲方无须限定审批期限。"),
        ("ip", "交付时甲方取得乙方既有组件的所有权利。"),
    ],
)
def test_material_harm_remains_high_across_distinct_phrasings(domain, text):
    results = report(clauses(text), finding(domain, text))
    assert results[0]["severity"] == "high"


def test_no_confiscation_when_setoff_requires_consent_and_a_cap():
    rows = clauses("经乙方书面同意后，甲方可用到期款项冲抵费用，金额不超过当期价款的5%。")
    assert not any(r["severity"] == "high" for r in rules.scan(rows))


def test_denial_of_liability_limit_does_not_cap_its_severity():
    rows = clauses("乙方承担全部损失，赔偿总额不以合同金额为限。")
    assert [r["severity"] for r in rules.scan(rows) if r["clause_id"]] == ["high"]


def test_model_low_does_not_hide_unlimited_damages_in_new_words():
    rows = clauses("乙方承担全部直接及间接损失。")
    result = report(rows, finding("liability", "全部直接及间接损失", severity="low"), scan=True)
    assert len(result) == 1
    assert result[0]["severity"] == "high"
