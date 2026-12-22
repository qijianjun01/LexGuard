from pathlib import Path

from lexguard.documents import parse_docx
from lexguard.obligations import extract


def test_rental_sample_produces_every_monthly_rent_obligation():
    sample = Path(__file__).resolve().parents[2] / "docs" / "samples" / "模拟住宅租赁合同.docx"
    doc = parse_docx(sample.read_bytes(), "rental-regression")
    result = extract(
        doc["clauses"], [], "rental-regression", contract_type="lease", perspective="tenant"
    )
    rent = [item for item in result if item["domain"] == "rent"]
    assert len(rent) == 12
    assert [item["due_date"] for item in rent] == [
        "2027-01-15",
        "2027-02-15",
        "2027-03-15",
        "2027-04-15",
        "2027-05-15",
        "2027-06-15",
        "2027-07-15",
        "2027-08-15",
        "2027-09-15",
        "2027-10-15",
        "2027-11-15",
        "2027-12-15",
    ]
    assert all("3,200" in item["title"] for item in rent)
    assert [item["title"].split("期", 1)[0] for item in rent] == [
        f"第{period}" for period in range(1, 13)
    ]
    assert len({item["id"] for item in rent}) == 12


def test_rental_sample_extracts_delivery_deposit_renewal_expiry_and_refund():
    sample = Path(__file__).resolve().parents[2] / "docs" / "samples" / "模拟住宅租赁合同.docx"
    doc = parse_docx(sample.read_bytes(), "rental-regression")
    result = extract(
        doc["clauses"], [], "rental-regression", contract_type="lease", perspective="tenant"
    )
    domains = {item["domain"] for item in result}
    assert {"rent", "deposit", "housing", "lease_term"} <= domains
    assert any(item["domain"] == "housing" and item["due_date"] == "2027-01-15" for item in result)
    assert any(
        item["domain"] == "deposit" and "支付" in item["title"] and item["due_date"] == "2027-01-15"
        for item in result
    )
    assert any(item["domain"] == "deposit" and item["title"] == "支付押金 3,200元" for item in result)
    refund = next(item for item in result if item["domain"] == "deposit" and "退还" in item["title"])
    assert refund["date_rule"]["kind"] == "relative"
    assert refund["due_date"] is None
    assert "交接完成后7个自然日内" in refund["source"]
    assert any(
        item["domain"] == "lease_term" and "续租" in item["title"] and item["due_date"] == "2027-12-15"
        for item in result
    )
    assert any(
        item["domain"] == "lease_term" and "到期" in item["title"] and item["due_date"] == "2028-01-14"
        for item in result
    )
    assert any(item["domain"] == "deposit" and "退还" in item["title"] for item in result)
    assert all(item["anchor"] for item in result)
    assert all(item["status"] == "unconfirmed" for item in result)
    assert all(item["reminder_days"] == 3 for item in result)


def test_existing_software_extraction_unchanged():
    clauses = [{"id": "c1", "anchor": "p1", "text": "甲方应于2026年3月8日完成验收。"}]
    old = extract(clauses, [{"domain": "acceptance", "clause_id": "c1", "title": "验收"}], "v1")
    new = extract(
        clauses,
        [{"domain": "acceptance", "clause_id": "c1", "title": "验收"}],
        "v1",
        contract_type="software",
        perspective="developer",
    )
    assert old == new


def test_explicit_schedule_keeps_period_number_when_rows_are_combined():
    clauses = [
        {
            "id": "t",
            "anchor": "表1第3行",
            "text": "第1列：第2至3期；第2列：期间；第3列：2028年2至3月各月15日；第4列：每期3,200",
        }
    ]
    result = extract(clauses, [], "v1", contract_type="lease", perspective="tenant")
    assert [item["title"] for item in result] == ["第2期租金 3,200元，支付", "第3期租金 3,200元，支付"]
    assert [item["due_date"] for item in result] == ["2028-02-15", "2028-03-15"]


def test_schedule_is_stable_and_uses_perspective_language():
    clauses = [
        {
            "id": "t",
            "anchor": "表1第2行",
            "text": "第1列：第1期；第2列：期间；第3列：2028年2月29日；第4列：3,200",
        }
    ]
    tenant = extract(clauses, [], "v1", contract_type="lease", perspective="tenant")
    landlord = extract(clauses, [], "v1", contract_type="lease", perspective="landlord")
    repeat = extract(clauses, [], "v1", contract_type="lease", perspective="tenant")
    assert tenant[0]["due_date"] == "2028-02-29"
    assert tenant[0]["id"] == repeat[0]["id"]
    assert "支付" in tenant[0]["title"] and "收取" in landlord[0]["title"]


def test_invalid_schedule_dates_are_not_invented():
    clauses = [
        {
            "id": "t",
            "anchor": "表1第2行",
            "text": "第1列：第1期；第2列：期间；第3列：2027年2月29日；第4列：3,200",
        }
    ]
    assert extract(clauses, [], "v1", contract_type="lease", perspective="tenant") == []


def test_unsupported_perspective_is_rejected():
    try:
        extract([], [], "v1", contract_type="lease", perspective="developer")
    except ValueError:
        pass
    else:
        raise AssertionError("lease extraction must require a landlord or tenant perspective")


def test_plain_text_monthly_rent_uses_term_and_does_not_read_deposit_as_rent():
    clauses = [
        {
            "id": "term",
            "anchor": "正文第1段",
            "text": "租期共12个月，自2027年1月15日起至2028年1月14日止。",
        },
        {
            "id": "rent",
            "anchor": "正文第2段",
            "text": "月租金人民币3,200元，每月15日支付。押金为3,200元。",
        },
    ]
    result = extract(clauses, [], "plain", contract_type="lease", perspective="tenant")
    rent = [item for item in result if item["domain"] == "rent"]
    assert len(rent) == 12
    assert [item["due_date"] for item in rent] == [f"2027-{month:02d}-15" for month in range(1, 13)]
    assert all("3,200元" in item["title"] for item in rent)
    assert all(item["clause_id"] == "rent" for item in rent)


def test_plain_text_monthly_rent_handles_month_end_and_year_boundary():
    clauses = [
        {"id": "term", "anchor": "正文第1段", "text": "租期自2027年12月31日起至2028年3月31日止。"},
        {"id": "rent", "anchor": "正文第2段", "text": "月租金3200元，每月31日支付。"},
    ]
    result = extract(clauses, [], "month-end", contract_type="lease", perspective="tenant")
    rent = [item for item in result if item["domain"] == "rent"]
    assert [item["due_date"] for item in rent] == [
        "2027-12-31",
        "2028-01-31",
        "2028-02-29",
        "2028-03-31",
    ]


def test_plain_text_without_term_or_payment_day_keeps_date_unknown():
    clauses = [
        {"id": "rent", "anchor": "正文第1段", "text": "月租金3200元，按月支付。"},
    ]
    result = extract(clauses, [], "unknown-date", contract_type="lease", perspective="tenant")
    rent = [item for item in result if item["domain"] == "rent"]
    assert len(rent) == 1
    assert rent[0]["due_date"] is None
    assert rent[0]["date_rule"]["kind"] == "unspecified"


def test_long_term_does_not_expand_without_bound():
    clauses = [
        {"id": "term", "anchor": "正文第1段", "text": "租期自2020年1月1日起至2040年1月1日止。"},
        {"id": "rent", "anchor": "正文第2段", "text": "月租金3,200元，每月1日支付。"},
    ]
    result = extract(clauses, [], "long-term", contract_type="lease", perspective="tenant")
    assert len([item for item in result if item["domain"] == "rent"]) == 1
    assert len(result) < 10


def test_rent_period_dates_and_deposit_due_are_independent():
    rows = [
        {"id": "1", "text": "租期为2027年2月1日至2027年4月30日。"},
        {"id": "2", "text": "月租金3200元，每月5日支付。"},
        {"id": "3", "text": "2027年2月1日交付房屋。"},
        {"id": "4", "text": "2027年1月29日缴纳押金3200元。"},
    ]
    result = extract(rows, [], "term", contract_type="lease", perspective="landlord")
    deposit = next(o for o in result if o["domain"] == "deposit")
    assert deposit["due_date"] == "2027-01-29" and "收取" in deposit["title"]
    assert [o["due_date"] for o in result if o["domain"] == "rent"] == [
        "2027-02-05",
        "2027-03-05",
        "2027-04-05",
    ]


def test_exit_fees_and_nonrefund_terms_are_not_deposit_events():
    rows = [
        {"id": "1", "text": "提前退租应支付一个月租金作为违约金，押金不予退还。"},
        {"id": "2", "text": "甲方无需返还押金。"},
    ]
    assert extract(rows, [], "v1", contract_type="lease", perspective="tenant") == []


def test_deposit_events_use_their_own_dates():
    rows = [
        {"id": "1", "text": "2027年1月3日支付首期租金。2027年1月6日缴纳押金2000元。"},
        {"id": "2", "text": "甲方应在交接完成后7个自然日内返还押金余额。"},
    ]
    items = extract(rows, [], "v1", contract_type="lease", perspective="tenant")
    pay, refund = [o for o in items if o["domain"] == "deposit"]
    assert pay["due_date"] == "2027-01-06" and "2000元" in pay["title"]
    assert refund["date_rule"]["offset_days"] == 7


def test_zero_or_excessive_day_numbers_do_not_crash():
    rows = [
        {"id": "1", "text": "租期自2027年2月1日起至2027年4月30日。"},
        {"id": "2", "text": "月租金3200元，每月0日支付。"},
        {"id": "3", "text": "如需续租于届满前99999999999日告知。"},
    ]
    result = extract(rows, [], "v1", contract_type="lease", perspective="tenant")
    assert all(not o["due_date"] for o in result if o["domain"] == "rent")
