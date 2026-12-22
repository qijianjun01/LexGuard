import pytest

from lexguard import lease, rules


def clause(identifier, text, anchor=None):
    return {"id": identifier, "anchor": anchor or f"正文{identifier}", "masked": text}


def findings(clauses, perspective="tenant"):
    return lease.scan(clauses, perspective)


def test_existing_software_rules_are_not_lease_aware():
    value = clause("late", "每逾期一日按应付未付租金的1%支付违约金，累计金额不设上限。")
    assert all(item["domain"] != "lease_liability" for item in rules.scan([value]))


def test_lease_flags_unlimited_daily_penalty_for_both_sides():
    text = "乙方逾期支付租金的，每逾期一日按应付未付租金的1%支付违约金，累计金额不设上限。"
    for perspective in ("tenant", "landlord"):
        result = findings([clause("late", text)], perspective)
        hit = next(item for item in result if item["rule"] == "rent_penalty_unbounded")
        assert hit["domain"] == "lease_liability"
        assert hit["severity"] == "high"
        assert hit["evidence"] in text


def test_tenant_double_deduction_links_rent_and_deposit_with_amount():
    clauses = [
        clause("deposit", "乙方在交房日支付押金3,200元。"),
        clause("exit", "乙方提前退租的，应支付一个月租金作为违约金，且押金全额归甲方。"),
        clause("rent", "月租金为人民币3,200元。"),
    ]
    hit = next(item for item in findings(clauses) if item["rule"] == "early_exit_double_recovery")
    assert hit["severity"] == "high"
    assert set(hit["related_clause_ids"]) == {"deposit", "rent"}
    assert "6,400" in hit["reason"]


def test_landlord_view_explains_duplicate_deduction_dispute():
    text = "乙方提前退租的，应支付一个月租金作为违约金，且押金全额归甲方。"
    hit = next(
        item
        for item in findings([clause("exit", text)], "landlord")
        if item["rule"] == "landlord_exit_double_recovery"
    )
    assert hit["severity"] == "medium"
    assert "重复" in hit["reason"]


def test_simulated_lease_docx_flags_both_known_risks_without_ip_warning():
    from pathlib import Path

    from lexguard import documents

    source = Path(__file__).parents[2] / "docs" / "samples" / "模拟住宅租赁合同.docx"
    parsed = documents.parse_docx(source.read_bytes(), "lease-fixture")
    hits = findings(parsed["clauses"])
    assert not parsed["missing_attachments"]
    assert "rent_penalty_unbounded" in {item["rule"] for item in hits}
    exit_hit = next(item for item in hits if item["rule"] == "early_exit_double_recovery")
    assert "6,400" in exit_hit["reason"]
    assert "missing_ip" not in {item["rule"] for item in hits}
    assert len(hits) == 2


def test_bounded_pro_rata_deposit_deductions_do_not_trigger_double_recovery():
    clauses = [
        clause("rent", "月租金为3,200元。"),
        clause("exit", "提前退租应提前30日通知，并支付一个月租金的违约金。"),
        clause("deposit", "押金扣除经确认的欠费和实际损失后，余额7日内返还。"),
    ]
    assert not any(item["rule"] == "early_exit_double_recovery" for item in findings(clauses))


def test_protected_tenant_dismissal_is_not_detected_as_right_to_confiscate():
    text = "除租客书面同意外，出租人不得扣留押金；押金仅可按实际欠费和损坏费用结算。"
    assert not any(
        item["rule"] == "early_exit_double_recovery" for item in findings([clause("deposit", text)])
    )


def test_rent_view_does_not_emit_unrelated_software_missing_domain_findings():
    result = findings([clause("rent", "月租金3,200元，每月15日支付。")])
    assert not any(item["rule"].startswith("missing_") for item in result)


def test_invalid_perspective_is_rejected():
    with pytest.raises(ValueError):
        findings([clause("rent", "租金应支付。")], "borrower")


@pytest.mark.parametrize(
    "text",
    [
        "出租人不得随时调整租金。",
        "出租人提前24小时通知承租人并经同意后方可进入房屋。",
        "租金逾期每日支付违约金1%，但累计不超过月租金5%。",
        "承租人提前退租的，支付一月租金作为违约金，押金抵扣该笔违约金后不退还。",
        "房东紧急情况下可随时入户抢修，事后应告知租客。",
        "经双方协商一致，甲方可以调整租金。",
        "提前退租时，承租人无需支付违约金，押金不予退还。",
    ],
)
def test_protections_do_not_trigger_unconditional_high_risk(text):
    assert not [item for item in findings([clause("1", text)]) if item["severity"] == "high"]


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("提前退租时，承租人须支付一个月租金作为违约金。押金不予退还。", "early_exit_double_recovery"),
        ("租客提前退租，应支付一个月租金作为违约金，并没收全部押金。", "early_exit_double_recovery"),
        ("房东可不经租客同意随时入户。", "unrestricted_landlord_entry"),
        ("每迟延一天按未付租金的百分之一计收违约金，无上限。", "rent_penalty_unbounded"),
        ("出租方有权自行确定新的房租。", "unbounded_rent_increase"),
    ],
)
def test_rental_variants(text, rule):
    assert rule in {hit["rule"] for hit in findings([clause("1", text)])}


def test_separate_deposit_clause_and_unambiguous_amount():
    hits = findings(
        [
            clause("1", "月租2500元，押金1500元。"),
            clause("2", "提前退租应支付两个月租金的违约金。"),
            clause("3", "上述提前退租的，房东另行没收押金。"),
        ]
    )
    assert len(hits) == 1
    assert "6,500" in hits[0]["reason"]
    assert {hits[0]["clause_id"], *hits[0]["related_clause_ids"]} == {"1", "2", "3"}


def test_explicit_alternative_and_missing_deposit_amount():
    assert not findings([clause("1", "提前解约时，支付一个月租金作为违约金或没收押金，二者择一。")])
    hit = findings([clause("1", "月租金3000元。提前退租支付一个月租金违约金，押金不予返还。")])[0]
    assert "3,000" not in hit["reason"] and "需" in hit["reason"]


@pytest.mark.parametrize(
    ("text", "domain"),
    [
        ("房东可随时自行上调房租，租客不得拒绝。", "rent"),
        ("房东未经租客同意也可进入房屋。", "privacy"),
        ("承租人不得以任何理由拒绝出租人入户。", "privacy"),
        ("房屋存在危及承租人健康的隐患，承租人不得解除合同。", "housing"),
        ("乙方可不经出租人同意将房屋转租给任意第三人。", "lease_term"),
        ("租期届满时，出租人无权拒绝承租人无条件续租。", "lease_term"),
    ],
)
def test_tenant_and_landlord_special_terms(text, domain):
    hits = findings([clause("one", text)], "landlord" if domain == "lease_term" else "tenant")
    assert any(h["domain"] == domain for h in hits)


def test_entering_a_new_period_is_not_access_to_the_home():
    hits = findings([clause("1", "进入下一年度，出租人可单方调整租金。")])
    assert [f["domain"] for f in hits] == ["rent"]


@pytest.mark.parametrize(
    "other",
    [
        "如出租人因不可抗力提前解除合同，出租人无需支付违约金。",
        "仅因火灾无法居住而提前退租的，承租人无需支付违约金。",
    ],
)
def test_other_exception_does_not_cancel_tenant_exit_fees(other):
    hits = findings(
        [
            clause("1", "租客提前退租须支付一个月租金作为违约金，同时没收押金。"),
            clause("2", other),
        ]
    )
    assert [f["rule"] for f in hits] == ["early_exit_double_recovery"]


def test_explicit_offset_referring_to_previous_exit_clause():
    assert not findings(
        [
            clause("1", "乙方提前退租应支付一个月租金的违约金，押金不予退还。"),
            clause("2", "前款所述押金抵扣该笔违约金，不另行收取。"),
        ]
    )


def test_inapplicable_offset_and_entry_permissions():
    assert not findings([clause("1", "任何情况下均不得没收押金。")])
    assert not findings([clause("1", "经承租人书面同意后，出租人可随时入户维修。")])
    assert not findings([clause("1", "如未获租客同意，房东不得随时入室。")])
    hits = findings([clause("1", "任何情况下，房东应当无条件退还押金。")])
    assert all(hit["severity"] != "high" for hit in hits)


def test_nonrefundable_deposit_is_not_an_exit_penalty():
    for text in [
        "任何情况下，押金一概不予退还。",
        "如提前退租须付一个月租金的违约金。无论是否提前退租，全部押金都不退还。",
    ]:
        hits = findings([clause("1", text)])
        assert [(f["domain"], f["severity"]) for f in hits] == [("deposit", "high")]


def test_daily_rate_with_decimal_chinese_numeral_and_separate_limit():
    assert not findings([clause("1", "逾期每天需付欠租的百分之零点一作为违约金。")])
    assert not findings(
        [
            clause("1", "逾期每日违约金为未付租金的1%。"),
            clause("2", "上述逾期违约金累计不超过欠租的5%。"),
        ]
    )


@pytest.mark.parametrize(
    ("text", "domain"),
    [
        ("租金每拖欠一天，按欠款百分之零点八收滞纳金，直至缴清。", "lease_liability"),
        ("乙方于租期届满前搬离，应付一个月租金的违约金，全部押金一并扣留。", "lease_liability"),
        ("出租人可随时使用钥匙入户，租客无权阻拦。", "privacy"),
        ("押金作为出租人固定收入，无论有无违约，承租人均不得请求返还。", "deposit"),
        ("所交押金无论是否正常履行全部义务均不予退还。", "deposit"),
    ],
)
def test_additional_rental_phrasings(text, domain):
    from lexguard.documents import mask

    hits = findings([clause("1", mask(text, {}))])
    assert [(f["domain"], f["severity"]) for f in hits] == [(domain, "high")]


@pytest.mark.parametrize(
    ("text", "domain"),
    [
        (
            "提前退租须支付两个月租金作为违约金，并没收全部押金，不论房东是否有实际损失。",
            "lease_liability",
        ),
        ("退租结算时押金先抵扣清洁费，剩余金额不退还租客。", "deposit"),
        ("无论租客是否履约，出租人无须返还押金，押金作为固定收益。", "deposit"),
        ("房东可随时提高租金，租客无权要求维持原价。", "rent"),
        ("出租人可自行调高物业费并要求承租人支付。", "rent"),
        ("除紧急情况外，房东仍可未经租客许可入室看房。", "privacy"),
        ("所有维修费用不论原因均由承租人承担，包括房屋主体及自然损耗的维修。", "housing"),
    ],
)
def test_responsibility_and_scope_of_restrictions(text, domain):
    hits = findings([clause("one", text)])
    assert [(h["domain"], h["severity"]) for h in hits] == [(domain, "high")]


def test_termination_event_precedes_combined_penalty():
    hits = findings(
        [
            clause("event", "承租人提前解除租赁的，须提前一个月通知。"),
            clause("fee", "不论通知是否及时，承租人均须支付违约金，同时扣留全部押金。"),
        ]
    )
    assert [h["rule"] for h in hits] == ["early_exit_double_recovery"]
    assert hits[0]["clause_id"] == "fee" and "event" in hits[0]["related_clause_ids"]


@pytest.mark.parametrize(
    "text",
    [
        "出租人无权随时提高租金，租客可拒绝付款。",
        "除紧急情况外，出租人不得未经租客许可进入房屋。",
        "租客造成的损坏由租客负责，房屋主体及自然损耗的维修由房东承担。",
        "押金扣除租客应当承担的损坏维修费用，剩余金额全额退还。",
        "出租人不得自行提高物业费，承租人按物业账单支付。",
    ],
)
def test_tenant_protections_do_not_become_high_risks(text):
    assert not [h for h in findings([clause("one", text)]) if h["severity"] == "high"]


def test_separate_repairs_cannot_escalate_an_unrelated_finding():
    text = (
        "维修均由承租人负责。押金退还时间另议。所有维修费用不论原因均由承租人承担，包括房屋结构的维修。"
    )
    hits = findings([clause("one", text)])
    assert {h["domain"]: h["severity"] for h in hits} == {"housing": "high", "deposit": "medium"}
    assert "房屋结构" in next(h["evidence"] for h in hits if h["domain"] == "housing")


@pytest.mark.parametrize(
    ("text", "domain"),
    [
        ("甲方可随时用钥匙入户，乙方不得提出异议。", "privacy"),
        ("出租人认为价格有变化即可单方改价，未及时退房按新价计算欠租。", "rent"),
        ("甲方可随时重定租金并执行新价格。", "rent"),
        ("承租人无欠款、房屋完好，押金仍不返还。", "deposit"),
        ("正常期满退房，押金作为服务费由房东直接留存不退。", "deposit"),
        ("房屋修缮及加固一律由乙方承担，包括房屋主体结构和交付前的隐患。", "housing"),
        ("承重墙及屋面维护均由乙方承担，包括自然老化。", "housing"),
        ("无论原因，包括房屋沉降，所有修理更新均由乙方支付。", "housing"),
        ("若电线冒火花，乙方仍必须住至期满，禁止搬离。", "housing"),
        ("出现漏电事故，租客不得以安全健康为由解除。", "housing"),
        ("如出现有害气体或严重霉菌，乙方仍不得撤离。", "housing"),
    ],
)
def test_rental_safety_and_short_wording(text, domain):
    assert [(h["domain"], h["severity"]) for h in findings([clause("x", text)])] == [(domain, "high")]


@pytest.mark.parametrize(
    "text",
    [
        "房屋发生漏电或楼板变形时须立即撤离，承租人可以解除合同。",
        "仅因乙方违规施工导致承重墙损坏的，修理费均由乙方承担。",
        "房屋维修包括主体结构修缮，由甲方承担。因乙方损坏的物件由乙方负责。",
        "甲方不得擅自改价，租金保持不变。",
        "正常期满无欠款的，应立即退还押金，房东不得没收。",
    ],
)
def test_specific_responsibility_and_safety_protections(text):
    assert not [h for h in findings([clause("x", text)]) if h["severity"] == "high"]
