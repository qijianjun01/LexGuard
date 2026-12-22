from lexguard import laws
from lexguard.quality import build_report, citation_for


def test_lease_law_domains_search_and_verify():
    expected = {
        "rent": {"lease-civil-579", "civil-721", "civil-722"},
        "lease_liability": {"lease-civil-585"},
        "housing": {"civil-708", "civil-712", "civil-713", "civil-731"},
        "lease_term": {"civil-705", "civil-716", "civil-718", "civil-730", "civil-733", "civil-734"},
        "privacy": {"civil-1033"},
        "deposit": {"housing-rental-2", "housing-rental-10"},
    }
    for domain, ids in expected.items():
        citations = laws.search(domain)
        assert ids <= {item["id"] for item in citations}
        assert all(laws.verify(domain, item) for item in citations)


def test_lease_source_scope_rejects_cross_domain_and_stale(monkeypatch):
    citation = next(item for item in laws.search("rent") if item["id"] == "civil-721")
    assert not laws.verify("payment", citation)
    assert not laws.verify("rent", {**citation, "quote": "changed"})
    monkeypatch.setattr(laws, "_today", lambda: __import__("datetime").date(2020, 1, 1))
    assert not laws.verify("rent", citation)


def test_lease_citation_mapping_is_bounded_to_relevant_articles():
    candidates = [
        item
        for domain in ("rent", "lease_liability", "housing", "lease_term")
        for item in laws.search(domain)
    ]
    issue = {
        "domain": "lease_liability",
        "title": "逾期租金违约金过高",
        "evidence": "逾期租金按每日1%收违约金且不设上限",
    }
    assert citation_for(issue, candidates)["id"] == "lease-civil-585"
    repair = {
        "domain": "housing",
        "title": "房东不承担维修",
        "evidence": "房屋出现损坏由承租人自行承担全部维修费用",
    }
    assert citation_for(repair, candidates)["id"] == "civil-712"
    rent = {"domain": "rent", "title": "租金支付期限不明", "evidence": "租金支付日期由出租人随时确定"}
    assert citation_for(rent, candidates)["id"] == "civil-721"


def test_unilateral_rent_rise_and_open_ended_termination_get_no_payment_timing_source():
    candidates = [
        item for domain in ("rent", "lease_liability", "lease_term") for item in laws.search(domain)
    ]
    raise_rent = {"domain": "rent", "title": "出租人单方涨租", "evidence": "出租人可以随时提高租金"}
    assert citation_for(raise_rent, candidates) is None
    rule_rise = {
        "domain": "rent",
        "rule": "unbounded_rent_increase",
        "title": "租金调整缺少条件",
        "evidence": "出租人可以随时提高租金",
    }
    assert citation_for(rule_rise, candidates) is None
    termination = {
        "domain": "lease_term",
        "title": "出租人单方解除",
        "evidence": "出租人可以提前解除固定期限租赁合同",
    }
    assert citation_for(termination, candidates) is None
    penalty = {
        "domain": "lease_liability",
        "title": "出租人提前解除合同",
        "evidence": "出租人提前解除合同",
    }
    assert citation_for(penalty, candidates)["id"] == "lease-civil-566"
    double_charge = {
        "domain": "lease_liability",
        "rule": "early_exit_double_recovery",
        "title": "提前退租重复费用",
        "evidence": "乙方提前退租应支付一个月租金的违约金，押金全额归甲方",
    }
    assert citation_for(double_charge, candidates)["id"] == "lease-civil-585"


def test_lease_privacy_and_hazard_findings_are_legal_risks():
    from lexguard.quality import risk_type

    privacy = {
        "domain": "privacy",
        "severity": "high",
        "evidence": "出租人未经同意可随时进入承租人住宅",
        "title": "出租人擅自入户",
    }
    hazard = {
        "domain": "housing",
        "severity": "high",
        "evidence": "房屋存在危及承租人安全的燃气隐患",
        "title": "危及人身安全",
    }
    assert risk_type(privacy) == "legal"
    assert risk_type(hazard) == "legal"


def test_lease_report_keeps_unverified_law_and_attachment_findings_pending(monkeypatch):
    original_search = laws.search
    monkeypatch.setattr(
        laws, "search", lambda domain: [] if domain == "deposit" else original_search(domain)
    )
    doc = {
        "contract_type": "lease",
        "perspective": "tenant",
        "clauses": [
            {
                "id": "c1",
                "anchor": "正文第1段",
                "masked": "押金全额归出租人。",
                "text": "押金全额归出租人。",
            },
            {
                "id": "scope",
                "anchor": "正文第2段",
                "masked": "本住宅坐落于城镇国有土地上。",
                "text": "本住宅坐落于城镇国有土地上。",
            },
        ],
        "warnings": [],
        "missing_attachments": ["附件一"],
    }
    row = {
        "rule": "lease_rule",
        "domain": "deposit",
        "clause_id": "c1",
        "severity": "high",
        "title": "押金全额没收",
        "message": "请协商",
        "evidence": "押金全额归出租人",
        "suggestion": "押金应在结算后退还。",
        "reason": "可能造成重复扣费。",
    }
    result = build_report(doc, {"lease": {"findings": [row]}})
    finding = result["findings"][0]
    assert finding["risk_type"] == "commercial"
    assert finding["verified"] is False
    assert "缺少可核验的适用依据" in finding["issues"]
    assert "deposit/law_unavailable" in result["metrics"]["errors"]
    assert "需核实附件或解析提示" in finding["issues"]


def test_software_report_rejects_lease_only_domain():
    doc = {
        "clauses": [{"id": "c1", "anchor": "正文第1段", "masked": "租金按月支付。"}],
        "warnings": [],
        "missing_attachments": [],
    }
    row = {
        "rule": "lease_rule",
        "domain": "rent",
        "clause_id": "c1",
        "severity": "high",
        "title": "租金问题",
        "message": "x",
        "evidence": "租金",
        "suggestion": "租金按月支付。",
        "reason": "x",
    }
    result = build_report(doc, {"rules": {"findings": [row]}})
    assert not result["findings"]


def test_housing_rental_deposit_law_requires_unambiguous_scope_in_contract():
    clause = {
        "id": "c1",
        "anchor": "正文第1段",
        "masked": "押金全额归出租人。",
        "text": "押金全额归出租人。",
    }
    row = {
        "rule": "lease_rule",
        "domain": "deposit",
        "clause_id": "c1",
        "severity": "high",
        "title": "押金全额没收",
        "message": "请协商",
        "evidence": "押金全额归出租人",
        "suggestion": "押金应在结算后退还。",
        "reason": "可能造成重复扣费。",
    }

    def report(scope_text):
        clauses = [clause] + (
            [{"id": "scope", "anchor": "正文第2段", "masked": scope_text, "text": scope_text}]
            if scope_text
            else []
        )
        return build_report(
            {
                "contract_type": "lease",
                "perspective": "tenant",
                "clauses": clauses,
                "warnings": [],
                "missing_attachments": [],
            },
            {"lease": {"findings": [row]}},
        )["findings"][0]

    for entry in laws.search("deposit"):
        assert citation_for(row, [entry]) is None
    assert report("本住宅坐落于城镇国有土地上。")["citation"]["id"] == "housing-rental-10"
    assert report("本住宅位于北京市朝阳区。")["verified"] is False
    assert report("本住宅坐落于城镇国有土地上，但出租方对此范围不予确认。")["verified"] is False
    assert report("本住宅并非坐落于城镇国有土地上。")["verified"] is False
    assert report("《住房租赁条例》适用于城镇国有土地上的住房租赁活动。")["verified"] is False
    assert report("")["verified"] is False
    for unclear in [
        "本住宅不位于城镇国有土地上。",
        "本住宅是否坐落在城镇国有土地上需进一步核对。",
        "房屋位于城镇国有土地上。但本房屋另有证明为集体土地。",
        "若本房屋坐落于城镇国有土地上，双方按条例执行。",
        "本住房坐落于城镇国有土地上。补充条款：本住房位于农村集体土地上。",
    ]:
        finding = report(unclear)
        assert not finding["verified"] and finding["citation"] is None, unclear
