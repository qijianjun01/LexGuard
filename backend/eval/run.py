"""Run fixed synthetic cases locally or against an explicitly selected local API."""

import argparse
import json
import math
import os
import ssl
import time
from io import BytesIO
from pathlib import Path
from statistics import median
from urllib.parse import quote, urlparse

from .cases import cases

MODES = ("rules", "full", "single", "dual")
DEFAULT_API_URL = "https://127.0.0.1:8443"
DEFAULT_CA = Path(__file__).resolve().parents[2] / ".local" / "cert.pem"
SEALED = (
    "independent",
    "validation",
    "lease_holdout",
    "lease_validation",
    "lease_acceptance",
    "lease_unseen",
)


def load_split(split):
    """Load the sealed independent set separately from the original splits."""
    if split in SEALED:
        return json.loads(Path(__file__).with_name(split + ".json").read_text(encoding="utf-8-sig"))
    return cases(split)


def api_tls_context(ca_file=None):
    """Trust the project's local certificate when present, retaining TLS checks."""
    if ca_file is not None:
        return ssl.create_default_context(cafile=str(ca_file))
    if DEFAULT_CA.is_file():
        return ssl.create_default_context(cafile=str(DEFAULT_CA))
    return ssl.create_default_context()


def docx_bytes(case):
    from docx import Document

    doc = Document()
    for paragraph in case["paragraphs"]:
        doc.add_paragraph(paragraph)
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


def local_run(case):
    from lexguard import documents, lease, rules

    clauses = [
        dict(id=str(i), anchor=f"正文第{i}段", masked=t) for i, t in enumerate(case["paragraphs"], 1)
    ]
    start = time.perf_counter()
    if case.get("contract_type") == "lease":
        clauses = documents.parse_docx(docx_bytes(case), case["id"])["clauses"]
        findings = lease.scan(clauses, case["perspective"])
    else:
        findings = rules.scan(clauses)
    return dict(
        findings=findings,
        positions={c["id"]: i for i, c in enumerate(clauses, 1)},
        seconds=time.perf_counter() - start,
        metrics={},
        api=False,
    )


def api_run(case, mode, client, timeout):
    """Upload only this synthetic case and delete the task created by this run."""
    start = time.perf_counter()
    task_id = None
    try:
        response = client.post(
            "/tasks",
            params={
                "mode": mode,
                "contract_type": case.get("contract_type", "software"),
                "perspective": case.get("perspective", "developer"),
            },
            files={
                "file": (
                    "synthetic.docx",
                    docx_bytes(case),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        response.raise_for_status()
        task_id = str(response.json()["id"])
        path = "/tasks/" + quote(task_id, safe="")
        while time.perf_counter() - start < timeout:
            response = client.get(path)
            response.raise_for_status()
            data = response.json()
            if data["status"] == "failed":
                raise RuntimeError("task_failed")
            if data["status"] == "review":
                positions = {}
                for c in data["clauses"]:
                    anchor = c["anchor"]
                    for i in range(1, len(case["paragraphs"]) + 1):
                        if anchor == f"正文第{i}段":
                            positions[c["id"]] = i
                            break
                return dict(
                    findings=data["findings"],
                    positions=positions,
                    seconds=time.perf_counter() - start,
                    metrics=data.get("metrics", {}),
                    api=True,
                )
            time.sleep(min(0.5, max(0, timeout - (time.perf_counter() - start))))
        raise TimeoutError("review_timeout")
    finally:
        if task_id is not None:
            try:
                deleted = client.delete("/tasks/" + quote(task_id, safe=""))
                deleted.raise_for_status()
            except Exception:
                # Surface cleanup failures in the report without hiding the result.
                client.cleanup_failures.append(task_id)


def score_case(case, result):
    """Match high risks once by domain and clause position; position 0 is missing."""
    gold = {(x["domain"], x["position"]) for x in case["labels"] if x["severity"] == "high"}
    predicted = set()
    unmapped = []
    for finding in result["findings"]:
        if finding.get("severity") != "high":
            continue
        cid = finding.get("clause_id", "")
        pos = result["positions"].get(cid) if cid else 0
        if pos is None:
            unmapped.append((finding.get("domain"), cid))
        else:
            predicted.add((finding.get("domain"), pos))
    tp = gold & predicted
    fp = predicted - gold
    fn = gold - predicted
    return dict(
        tp=len(tp),
        fp=len(fp) + len(unmapped),
        fn=len(fn),
        false_positives=sorted(fp),
        false_negatives=sorted(fn),
        unmapped=unmapped,
    )


def _ratio(n, d):
    return {"numerator": n, "denominator": d, "rate": n / d if d else None}


def _citation_ok(finding):
    from lexguard.laws import verify

    return finding.get("verified") is True and verify(finding.get("domain"), finding.get("citation"))


def summarize(rows):
    completed = [r for r in rows if "score" in r]
    tp = sum(r["score"]["tp"] for r in completed)
    fp = sum(r["score"]["fp"] for r in completed)
    fn = sum(r["score"]["fn"] for r in completed)
    times = sorted(r["seconds"] for r in completed)
    [f for r in completed for f in r["findings"]]
    api_findings = [f for r in completed if r["api"] for f in r["findings"]]
    cited = [f for f in api_findings if f.get("citation")]
    verified_citations = sum(_citation_ok(f) for f in cited)
    insufficient = sum(not _citation_ok(f) for f in api_findings)
    usages = [r["metrics"] for r in completed if r["api"]]
    service_errors = [str(error) for usage in usages for error in usage.get("errors", [])]
    tokens_known = bool(usages) and all(
        isinstance(u.get("input_tokens"), int) and isinstance(u.get("output_tokens"), int)
        for u in usages
    )
    input_tokens = sum(u["input_tokens"] for u in usages) if tokens_known else None
    output_tokens = sum(u["output_tokens"] for u in usages) if tokens_known else None
    cost = None
    try:
        rates = [float(os.environ[k]) for k in ("LEXGUARD_INPUT_PRICE", "LEXGUARD_OUTPUT_PRICE")]
        if tokens_known and all(math.isfinite(x) and x >= 0 for x in rates):
            cost = (input_tokens * rates[0] + output_tokens * rates[1]) / 1_000_000
    except (KeyError, ValueError):
        pass
    return {
        "completed": len(completed),
        "failed": len(rows) - len(completed),
        "timeouts": sum(r.get("error") == "review_timeout" for r in rows),
        "service_errors": service_errors,
        "service_timeout_count": sum("timeout" in error.lower() for error in service_errors),
        "high_risk": {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": _ratio(tp, tp + fp),
            "recall": _ratio(tp, tp + fn),
        },
        "latency_seconds": {
            "p50": median(times) if times else None,
            "p95": times[math.ceil(len(times) * 0.95) - 1] if times else None,
        },
        "citation_verified": _ratio(verified_citations, len(cited)) if usages else None,
        "insufficient_evidence": _ratio(insufficient, len(api_findings)) if usages else None,
        "tokens": {"input": input_tokens, "output": output_tokens},
        "estimated_cost": cost,
        "bad_cases": [
            {"id": r["id"], **r["score"]} for r in completed if r["score"]["fp"] or r["score"]["fn"]
        ],
        "failures": [{"id": r["id"], "error": r["error"]} for r in rows if "error" in r],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "holdout", "all", *SEALED), default="dev")
    parser.add_argument("--mode", choices=MODES, default="rules")
    parser.add_argument(
        "--api-url",
        nargs="?",
        const=DEFAULT_API_URL,
        help=f"Use local HTTPS API (default when flag supplied: {DEFAULT_API_URL})",
    )
    parser.add_argument(
        "--ca-cert", type=Path, help="CA certificate PEM (default: project .local/cert.pem if present)"
    )
    parser.add_argument(
        "--allow-model", action="store_true", help="Permit API modes that may call a configured model"
    )
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--export-docx", type=Path, help="Write synthetic DOCX files to this directory")
    args = parser.parse_args()
    if args.timeout <= 0 or not math.isfinite(args.timeout):
        parser.error("timeout must be positive and finite")
    if args.mode != "rules" and (not args.api_url or not args.allow_model):
        parser.error("model modes require --api-url and --allow-model")
    if args.api_url:
        parsed = urlparse(args.api_url)
        if (
            parsed.scheme != "https"
            or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            parser.error("API must be a local HTTPS address without credentials, query or fragment")
        if not os.environ.get("LEXGUARD_EVAL_TOKEN"):
            parser.error("LEXGUARD_EVAL_TOKEN is required")
    dataset = load_split(args.split)
    if args.export_docx:
        args.export_docx.mkdir(parents=True, exist_ok=True)
        for case in dataset:
            (args.export_docx / (case["id"] + ".docx")).write_bytes(docx_bytes(case))
    client = None
    cleanup_failures = []
    if args.api_url:
        import httpx

        try:
            tls = api_tls_context(args.ca_cert)
        except (OSError, ssl.SSLError) as exc:
            parser.error(f"Cannot load CA certificate: {type(exc).__name__}")
        client = httpx.Client(
            base_url=args.api_url.rstrip("/"),
            timeout=min(args.timeout, 30),
            headers={"Authorization": "Bearer " + os.environ["LEXGUARD_EVAL_TOKEN"]},
            follow_redirects=False,
            verify=tls,
            trust_env=False,
        )
        # Keep cleanup state outside the HTTP client's API.
        client.cleanup_failures = cleanup_failures
    rows = []
    try:
        for case in dataset:
            try:
                result = api_run(case, args.mode, client, args.timeout) if client else local_run(case)
                rows.append({"id": case["id"], **result, "score": score_case(case, result)})
            except TimeoutError:
                rows.append({"id": case["id"], "error": "review_timeout"})
            except Exception as exc:
                rows.append({"id": case["id"], "error": type(exc).__name__})
    finally:
        if client:
            client.close()
    print(
        json.dumps(
            {
                "split": args.split,
                "mode": args.mode,
                "annotation_status": "pending_human_review",
                "summary": summarize(rows),
                "cleanup_failures": cleanup_failures,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
