from eval.cases import cases
from eval.run import api_run, api_tls_context, docx_bytes, local_run, score_case, summarize


def test_fixed_contract_splits_and_labels():
    dev, holdout = cases("dev"), cases("holdout")
    assert len(dev) == 20 and len(holdout) == 10
    assert len({c["fingerprint"] for c in dev + holdout}) == 30
    for case in dev + holdout:
        assert case["annotation_status"] == "pending_human_review"
        for label in case["labels"]:
            assert label["domain"] in {"acceptance", "payment", "liability", "ip"}
            assert 0 <= label["position"] <= len(case["paragraphs"])
            assert label["basis"]


def test_score_matches_once_and_counts_unmapped_findings():
    case = {
        "labels": [
            {"domain": "payment", "position": 2, "severity": "high"},
            {"domain": "ip", "position": 4, "severity": "high"},
        ]
    }
    result = {
        "positions": {"x": 2},
        "findings": [
            {"domain": "payment", "clause_id": "x", "severity": "high"},
            {"domain": "payment", "clause_id": "x", "severity": "high"},
            {"domain": "liability", "clause_id": "unknown", "severity": "high"},
            {"domain": "ip", "clause_id": "x", "severity": "medium"},
        ],
    }
    score = score_case(case, result)
    assert (score["tp"], score["fp"], score["fn"]) == (1, 1, 1)


def test_offline_run_and_unmeasured_metrics():
    case = cases("dev")[0]
    result = local_run(case)
    score = score_case(case, result)
    report = summarize(
        [{"id": case["id"], **result, "score": score}, {"id": "failure", "error": "review_timeout"}]
    )
    assert report["completed"] == 1 and report["timeouts"] == 1
    assert report["high_risk"]["tp"] == 1
    assert report["citation_verified"] is None
    assert report["estimated_cost"] is None
    assert docx_bytes(case).startswith(b"PK")


def test_tls_uses_explicit_ca_and_keeps_default_verification(monkeypatch, tmp_path):
    import ssl

    cert = tmp_path / "ca.pem"
    calls = []
    monkeypatch.setattr(
        ssl, "create_default_context", lambda **kwargs: calls.append(kwargs) or "context"
    )
    assert api_tls_context(cert) == "context"
    assert calls == [{"cafile": str(cert)}]


def test_api_mapping_and_cleanup_without_network():
    import httpx

    calls = []

    def handle(request):
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            assert request.url.params["mode"] == "rules"
            return httpx.Response(202, json={"id": "task-id"})
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "status": "review",
                    "clauses": [{"id": "clause-id", "anchor": "正文第1段"}],
                    "findings": [],
                    "metrics": {"errors": []},
                },
            )
        return httpx.Response(204)

    with httpx.Client(
        base_url="https://127.0.0.1:8444", transport=httpx.MockTransport(handle)
    ) as client:
        client.cleanup_failures = []
        result = api_run(cases("dev")[0], "rules", client, 5)
        assert result["positions"] == {"clause-id": 1}
        assert client.cleanup_failures == []
    assert calls == [("POST", "/tasks"), ("GET", "/tasks/task-id"), ("DELETE", "/tasks/task-id")]
