"""Historical review results are compared without rerunning a model."""

from copy import deepcopy

import pytest

from lexguard.risk_comparison import compare_risks


def finding(cid, severity="high", rule="late_payment", **extra):
    return {
        "clause_id": cid,
        "severity": severity,
        "rule": rule,
        "domain": "payment",
        "anchor": "正文第1段",
        "title": "付款期限不明确",
        "evidence": "领取回款",
        "risk_type": "commercial",
        "verified": True,
        "issues": [],
    } | extra


def report(*items, errors=()):
    return {"findings": list(items), "metrics": {"errors": list(errors)}}


def clause(before, after, kind="changed", **flags):
    return {
        "kind": kind,
        "old": {"id": before} if before else None,
        "new": {"id": after} if after else None,
        **flags,
    }


def test_risk_changes_and_totals_use_aligned_clauses_not_version_specific_ids():
    pairs = [
        clause("a", "d"),
        clause("b", "e"),
        clause("c", "f", "unchanged", moved=True),
        clause("g", None, "removed"),
        clause(None, "h", "added"),
    ]
    before = report(finding("a", "low"), finding("b"), finding("c"), finding("g", rule="delay"))
    after = report(finding("e", "medium"), finding("d"), finding("f"), finding("h", rule="setoff"))
    stored = deepcopy((pairs, before, after))
    result = compare_risks(pairs, before, after)
    assert stored == (pairs, before, after)
    assert result["status"] == "complete"
    assert result["counts"] == {
        "added": 1,
        "resolved": 1,
        "upgraded": 1,
        "downgraded": 1,
        "unchanged": 1,
        "uncertain": 0,
    }
    assert result["before"] == {"high": 3, "medium": 0, "low": 1, "total": 4}
    assert result["after"] == {"high": 3, "medium": 1, "low": 0, "total": 4}
    rows = {row["kind"]: row for row in result["changes"]}
    assert rows["upgraded"]["old"]["severity"] == "low"
    assert rows["upgraded"]["new"]["severity"] == "high"
    assert rows["added"]["old"] is None and rows["resolved"]["new"] is None
    assert "未检出" in result["notice"]
    assert len(rows) == 4
    assert "evidence" not in rows["added"]["new"]
    reverse = compare_risks([clause("d", "a")], report(finding("d")), report(finding("a", "low")))
    assert reverse["counts"]["downgraded"] == 1


def test_missing_report_is_not_a_zero_or_a_change():
    previous = report(finding("a"))
    for old, new in [(previous, None), (None, previous), (None, None), ({}, previous)]:
        result = compare_risks([], old, new)
        assert result["status"] == "unavailable"
        assert result["changes"] == [] and not any(result["counts"].values())
        assert (result["before"] is None) == (not old)
        assert (result["after"] is None) == (not new)
    clean = compare_risks([clause("a", "b")], previous, report())
    assert clean["after"]["total"] == 0 and clean["counts"]["resolved"] == 1


@pytest.mark.parametrize(
    "cause", ["missing_attachment", "model_failure", "unverified", "ambiguous", "unknown_id"]
)
def test_no_false_resolution_when_comparison_is_inconclusive(cause):
    result = compare_risks(
        [clause("a", "b", ambiguous=cause == "ambiguous")],
        report(finding("absent" if cause == "unknown_id" else "a", verified=cause != "unverified")),
        report(errors=["trade/timeout"] if cause == "model_failure" else []),
        incomplete=cause == "missing_attachment",
    )
    assert result["status"] == "partial" and result["counts"]["resolved"] == 0
    assert result["counts"]["uncertain"] == 1


def test_different_issues_same_domain_and_clause_are_not_a_severity_change():
    result = compare_risks(
        [clause("a", "b")], report(finding("a")), report(finding("b", "medium", "setoff"))
    )
    assert result["counts"]["resolved"] == result["counts"]["added"] == 1
    assert result["counts"]["downgraded"] == 0


def test_model_findings_match_by_evidence_or_title_and_never_across_domains():
    left = report(
        finding("a", rule="model", title="付款时间不明"),
        finding("a", rule="model", title="付款条件", evidence="付款条件不清"),
    )
    right = report(
        finding("b", "low", "model", title="付款条件", evidence="付款条件有待另行商讨"),
        finding("b", "medium", "model", title="支付时间不明"),
    )
    result = compare_risks([clause("a", "b")], left, right)
    assert result["counts"]["downgraded"] == 2
    mismatch = compare_risks(
        [clause("a", "b")],
        report(finding("a", "low", "model")),
        report(finding("b", rule="model", domain="acceptance")),
    )
    assert mismatch["counts"]["upgraded"] == 0


def test_repeated_model_topics_and_unmatched_duplicates_are_not_silently_zipped():
    left = report(
        finding("a", rule="model", evidence="第一笔"), finding("a", rule="model", evidence="第二笔")
    )
    right = report(finding("b", "medium", "model", evidence="另一笔"))
    result = compare_risks([clause("a", "b")], left, right)
    assert result["counts"]["uncertain"] == 3 and result["counts"]["downgraded"] == 0
    moved = compare_risks(
        [clause("a", None, "removed"), clause(None, "b", "added")],
        report(finding("a")),
        report(finding("b")),
    )
    assert moved["counts"]["uncertain"] == 2


def test_global_checks_are_not_cleared_by_a_change_of_clause_ids():
    missing = finding("", "medium", "missing_payment", verified=False, anchor="全文检查", evidence="")
    result = compare_risks([], report(missing), report(missing))
    assert result["counts"]["unchanged"] == 1 and not result["changes"]


def test_model_variation_on_identical_text_is_not_called_resolution():
    previous = report(finding("a", rule="model"))
    result = compare_risks([clause("a", "b", "unchanged", renumbered=True)], previous, report())
    assert result["counts"]["uncertain"] == 1 and result["counts"]["resolved"] == 0


@pytest.mark.parametrize("reverse", [False, True])
def test_unrelated_edit_does_not_explain_fluctuation_on_unchanged_clause(reverse):
    pairs = [clause("a", "b", "unchanged", moved=True), clause("c", "d")]
    previous = report(finding("a", rule="model")) if not reverse else report()
    current = report(finding("b", rule="model")) if reverse else report()
    result = compare_risks(pairs, previous, current)
    assert result["counts"]["resolved"] == result["counts"]["added"] == 0
    assert result["counts"]["uncertain"] == 1


def test_changed_detection_source_does_not_create_two_opposing_events():
    result = compare_risks([clause("a", "b")], report(finding("a")), report(finding("b", rule="model")))
    assert result["counts"]["resolved"] == result["counts"]["added"] == 0
    assert result["counts"]["uncertain"] > 0
