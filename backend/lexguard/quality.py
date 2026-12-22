"""Validate the evidence independently of model output and reviewer decisions."""

import hashlib
import re

from . import documents, laws, rules

# Rankings select a reference for review, never a conclusion about applicability.
PREFER = {
    "acceptance": ("civil-845", "civil-780"),
    "payment": ("civil-579", "civil-846"),
    "liability": ("civil-584", "civil-577"),
    "ip": ("software-11", "civil-876"),
}
LEGAL_CLAIM = re.compile(
    r"第[一二三四五六七八九十百千零〇0-9]+条|法律规定必须|法定期限|违法|违反.{0,5}法|《[^》]+》"
)
SCOPE = {
    "acceptance": r"验收|测试|交付",
    "payment": r"付款|支付|结算|尾款",
    "liability": r"责任|赔偿|违约|解除|终止",
    "ip": r"著作权|知识产权|技术|源代码|软件|成果",
}
RISK_TYPES = {"legal": "法律风险", "commercial": "商业风险", "optimization": "一般优化建议"}
LEVELS = {"high": "高风险", "medium": "中风险", "low": "低风险"}


def risk_type(item):
    """Flag concrete legal questions, independently of the severity or model's opinion."""
    evidence = item["evidence"]
    if item["domain"] == "liability" and (
        (
            "违约金" in evidence
            and re.search("调减|调整|减少|降低", evidence)
            and re.search("无权|不得|放弃", evidence)
        )
        or re.search("不论是否可预见|包括不可预见的损失|不受可预见性限制", evidence)
    ):
        return "legal"
    if item["domain"] == "ip" and re.search(
        r"(?:无书面合同|未约定|约定不明).{0,18}(?:软件)?著作权.{0,12}(?:归甲方|归委托人)", evidence
    ):
        return "legal"
    return "optimization" if item.get("severity") == "low" else "commercial"


def _topic(row):
    if row["domain"] == "liability":
        evidence = row["evidence"]
        if "违约金" in evidence:
            return "penalty"
        if re.search("解除|终止|解约", evidence):
            if re.search("赔偿|赔付", evidence) and re.search("赔偿|赔付", row["title"]):
                return "damages"
            return "termination"
        return "damages"
    return row["domain"]


def citation_for(item, candidates):
    domain = item["domain"]
    options = {c["id"]: c for c in candidates if laws.verify(domain, c)}
    if _topic(item) == "termination":
        return options.get("civil-566")
    if _topic(item) == "penalty":
        return options.get("civil-585")
    if domain == "ip" and "专利" in item["evidence"]:
        return options.get("civil-859")
    return next((options[i] for i in PREFER[domain] if i in options), None)


_DEADLINE_GAP = re.compile(
    r"(?:未|缺|无|没有).{0,8}验收.{0,5}(?:期限|时限|周期)|验收.{0,8}(?:未|缺|无).{0,6}(?:期限|时限|周期)"
)


def _merge_deadline_gap(findings):
    # A payment milestone can repeat an acceptance gap. Keep the primary
    # clause and link the dependent one only for a single, unambiguous stage.
    gaps = [f for f in findings if f["rule"] == "model" and _DEADLINE_GAP.search(f["title"])]
    primary = [f for f in gaps if f["domain"] == "acceptance"]
    if len(primary) != 1:
        return
    original = primary[0]
    for f in gaps:
        if (
            f["domain"] == "payment"
            and f["severity"] != "high"
            and f["verified"]
            and original["verified"]
            and "验收" in f["evidence"]
            and not re.search(
                "初验|终验|阶段|分期|第三方|回款|拒付", f["evidence"] + original["evidence"]
            )
        ):
            if (
                f["clause_id"] != original["clause_id"]
                and f["clause_id"] not in original["related_clause_ids"]
            ):
                original["related_clause_ids"].append(f["clause_id"])
            findings.remove(f)


def build_report(document, parts):
    clauses = {c["id"]: c for c in document["clauses"]}
    metrics = {"input_tokens": 0, "output_tokens": 0, "errors": []}
    failures, rows = set(), []
    for name in ("rules", "trade", "rights", "all"):
        part = parts.get(name)
        if part is None:
            continue
        for key in ("input_tokens", "output_tokens"):
            metrics[key] += part.get(key, 0)
        if part.get("error"):
            metrics["errors"].append(name + "/" + part["error"])
            failures.update(part.get("failed_clauses") or clauses.keys())
        rows.extend(part["findings"])

    sources = {}
    for domain in sorted({r["domain"] for r in rows if r["clause_id"]}):
        try:
            sources[domain] = [c for c in laws.search(domain) if laws.verify(domain, c)]
        except Exception:
            sources[domain] = []
        if not sources[domain]:
            metrics["errors"].append(domain + "/law_unavailable")

    findings = []
    by_location = {}
    repeats = {}
    for row in rows:
        cid, domain, quote = row["clause_id"], row["domain"], row["evidence"]
        clause = clauses.get(cid)
        offset = clause["masked"].find(quote) if clause and quote.strip() else -1
        if clause and row["rule"] == "model":
            if (
                re.search(
                    r"(?:未|没有|缺少|缺失).{0,6}(?:约定|明确|规定|设置|付款|期限|节点)", row["title"]
                )
                and not re.search(SCOPE[domain], clause["masked"])
                and any(re.search(SCOPE[domain], c["masked"]) for c in clauses.values())
            ):
                continue
            row = dict(row)
            rules.apply_limits(row, clause["masked"], document["clauses"])
        key = (domain, cid, _topic(row))
        existing = by_location.setdefault(key, [])
        if offset >= 0:
            end = offset + len(quote)
            if row["rule"] == "model" and any(
                min(end, b) - max(offset, a) >= min(3, b - a, len(quote)) for a, b in existing
            ):
                continue
            existing.append((offset, end))
            repeated = (domain, clause["masked"], row["rule"], quote)
            previous = repeats.get(repeated)
            if previous is not None and previous["severity"] == row.get("severity"):
                if cid != previous["clause_id"] and cid not in previous["related_clause_ids"]:
                    previous["related_clause_ids"].append(cid)
                if cid in failures and "模型审查不完整" not in previous["issues"]:
                    previous["issues"].append("模型审查不完整")
                    previous["verified"] = False
                continue
        citation = citation_for(row, sources.get(domain, [])) if clause else None
        issues = []
        if offset < 0:
            issues.append("缺少可定位的合同原文")
        if document["warnings"]:
            issues.append("需核实附件或解析提示")
        if cid in failures or failures.intersection(row.get("related_clause_ids", [])):
            issues.append("模型审查不完整")
        if not citation:
            issues.append("缺少可核验的适用依据")
        for field in ("suggestion", "reason", "message", "title"):
            if LEGAL_CLAIM.search(row[field]):
                row = row | {field: "含未经核验的法律主张，已隐藏"}
                if "法律主张需另行核对" not in issues:
                    issues.append("法律主张需另行核对")
        identity = "\0".join((cid, domain, row["rule"], quote))
        findings.append(
            row
            | {
                "id": hashlib.sha256(identity.encode()).hexdigest()[:32],
                "anchor": clause["anchor"] if clause else "全文检查",
                "citation": citation,
                "kind": "negotiation",
                "risk_type": risk_type(row),
                "verified": not issues,
                "issues": issues,
                "masked_offset": offset,
                "related_clause_ids": list(row.get("related_clause_ids", [])),
            }
        )
        if offset >= 0:
            repeats[repeated] = findings[-1]
    _merge_deadline_gap(findings)
    return {"findings": findings, "metrics": metrics}


def grounded(item, clause, mapping):
    if not item["verified"] or not clause or not laws.verify(item["domain"], item["citation"]):
        return False
    evidence = documents.restore(item["evidence"], mapping)
    return (
        bool(evidence.strip())
        and evidence in clause["text"]
        and documents.restore(clause["masked"], mapping) == clause["text"]
    )


def check_decision(item, decision, clause, mapping):
    if decision["action"] == "skip":
        return "已跳过"
    if not grounded(item, clause, mapping):
        return "原文或依据待核实"
    if not decision["applicability_confirmed"]:
        return "请人工复核法律适用性"
    if decision["action"] == "edit":
        text = decision["text"]
        if (
            not re.search(SCOPE[item["domain"]], text)
            or LEGAL_CLAIM.search(text)
            or re.search(
                r"无需|无须|免于|免除|放弃|不予|不再|无偿|不限|不承担|无限责任|无上限|不必|不得|拒绝",
                text,
            )
            or (
                item["domain"] == "payment"
                and not re.search(
                    r"甲方(?:应|须|需|承诺|负责|必须)[^。；]{0,80}(?:支付|付款|结算)", text
                )
            )
        ):
            return "修改涉及其他领域或法律主张，需另行核实"
        # A substantive rewrite requires a new lookup independent of the saved snapshot.
        try:
            if item["citation"] not in laws.search(item["domain"]):
                return "编辑后的依据需重新核验"
        except Exception:
            return "编辑后的法源不可用"
    return None


def export_report(document, report, draft, mapping):
    clauses = {c["id"]: c for c in document["clauses"]}
    revisions, pending = [], []
    for item in report["findings"]:
        decision = draft[item["id"]]
        clause = clauses.get(item["clause_id"])
        issue = decision["issue"] or check_decision(item, decision, clause, mapping)
        citation = item["citation"]
        label = RISK_TYPES.get(item.get("risk_type"))
        anchors = [item["anchor"]] + [
            clauses[cid]["anchor"] for cid in item.get("related_clause_ids", []) if cid in clauses
        ]
        row = dict(
            title=f"【{LEVELS[item['severity']]} · {label}】{item['title']}" if label else item["title"],
            anchor="、".join(anchors),
            original=clause["text"] if clause else "未定位",
            text="",
            basis=issue or "",
        )
        if issue:
            row["basis"] = "，".join([issue] + item["issues"])
            pending.append(row)
            continue
        row["text"] = (
            decision["text"]
            if decision["action"] == "edit"
            else documents.restore(item["suggestion"], mapping)
        )
        row["basis"] = (
            f"建议文本供协商，适用性已由复核人确认。{item['reason']}\n"
            f"{citation['law']}{citation['article']}（{citation['version']}，"
            f"{citation['effective']} 生效）\n{citation['quote']}\n"
            f"{citation['applicability']}\n{citation['url']}"
        )
        revisions.append(row)
    for warning in document["warnings"] + document["missing_attachments"] + report["metrics"]["errors"]:
        pending.append(dict(title="审查提示", anchor="全文", original="", text="", basis=warning))
    return documents.render_docx(revisions, pending)
