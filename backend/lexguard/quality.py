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
    "rent": ("civil-721", "civil-722", "lease-civil-579"),
    "lease_liability": ("lease-civil-585", "lease-civil-566"),
    "housing": ("civil-708", "civil-712", "civil-713", "civil-731"),
    "privacy": ("civil-1033",),
    "lease_term": ("civil-730", "civil-716", "civil-718", "civil-733", "civil-734", "civil-705"),
    "deposit": ("housing-rental-10",),
}
LEGAL_CLAIM = re.compile(
    r"第[一二三四五六七八九十百千零〇0-9]+条|法律规定必须|法定期限|违法|违反.{0,5}法|《[^》]+》"
)
SCOPE = {
    "acceptance": r"验收|测试|交付",
    "payment": r"付款|支付|结算|尾款",
    "liability": r"责任|赔偿|违约|解除|终止",
    "ip": r"著作权|知识产权|技术|源代码|软件|成果",
    "rent": r"租金|支付|付款|缴纳|租赁",
    "deposit": r"押金|保证金|返还|退还|扣除",
    "lease_liability": r"违约|赔偿|解除|提前退租|违约金",
    "housing": r"房屋|维修|出租|交付|安全|租赁物",
    "privacy": r"入户|进入|住宅|隐私|通知|检查",
    "lease_term": r"租期|续租|转租|退租|解除|返还",
}
LEASE_DOMAINS = {"rent", "deposit", "lease_liability", "housing", "privacy", "lease_term"}
SOFTWARE_DOMAINS = {"acceptance", "payment", "liability", "ip"}
RISK_TYPES = {"legal": "法律风险", "commercial": "商业风险", "optimization": "一般优化建议"}
LEVELS = {"high": "高风险", "medium": "中风险", "low": "低风险"}
UNRESOLVED_LABELS = {
    "missing_law": "缺法源",
    "missing_attachment": "缺附件",
    "user_skipped": "人工跳过",
    "issue": "问题项",
}


def unresolved_fields(reason):
    return {
        "is_unresolved": reason is not None,
        "unresolved_reason": reason,
        "unresolved_label": UNRESOLVED_LABELS.get(reason),
    }


def annotate_unresolved(document, report, draft):
    """Annotate a freshly decoded report only. Keep the saved review and decisions intact."""
    items = []

    def add(reason, message, finding=None, *, title="审查提示", clause=None):
        items.append(
            unresolved_fields(reason)
            | {
                "finding_id": finding["id"] if finding else None,
                "clause_id": finding["clause_id"] if finding else (clause or {}).get("id"),
                "anchor": finding["anchor"] if finding else (clause or {}).get("anchor", "全文检查"),
                "title": finding["title"] if finding else title,
                "message": message,
            }
        )

    missing = document.get("missing_attachments", [])
    for finding in report["findings"]:
        decision = draft.get(finding["id"], {})
        if finding["citation"] and not laws.verify(finding["domain"], finding["citation"]):
            finding.update(verified=False, citation=None)
            finding["issues"].append("法源版本已变化，请重新核对")

        # One primary reason per finding. Preserve all underlying issues and document gaps.
        if decision.get("action") == "skip":
            reason = "user_skipped"
        elif decision.get("action") == "issue":
            reason = "issue"
        elif decision.get("action") == "edit" and (decision.get("issue") or not finding["citation"]):
            reason = "issue"
        elif not finding["citation"]:
            reason = "missing_law"
        elif missing:
            reason = "missing_attachment"
        elif decision.get("issue") or finding["issues"] or not finding["verified"]:
            reason = "issue"
        else:
            reason = None
        finding.update(unresolved_fields(reason))
        if reason:
            details = [decision.get("issue"), *finding["issues"]]
            message = "；".join(dict.fromkeys(filter(None, details))) or UNRESOLVED_LABELS[reason]
            add(reason, message, finding)

    # A document can have gaps even when the audit found no individual risks.
    if missing:
        references = {}
        for clause in document["clauses"]:
            for match in documents.ATTACHMENT_REFERENCE.finditer(clause["text"]):
                references.setdefault("附件" + match[1], clause)
            if documents.UNNUMBERED_ATTACHMENT.search(clause["text"]):
                references.setdefault("未编号附件", clause)
        for name in missing:
            add("missing_attachment", name, title="附件引用", clause=references.get(name))
    for warning in document.get("warnings", []):
        if not missing or warning != documents.ATTACHMENT_WARNING:
            add("issue", warning)
    for error in report["metrics"]["errors"]:
        reason = "missing_law" if error.endswith("/law_unavailable") else "issue"
        add(reason, error, title="法源检索" if reason == "missing_law" else "审查异常")
    return items


def risk_type(item):
    """Flag concrete legal questions, independently of the severity or model's opinion."""
    evidence = item["evidence"]
    text = evidence + item.get("title", "")
    if item["domain"] == "privacy" and (
        item.get("rule") == "unrestricted_landlord_entry"
        or (
            re.search("进入|入户|住宅", text)
            and re.search("未经同意|未征得.*同意|擅自|随时进入|任意进入|不通知|通知程序不明确", text)
        )
    ):
        return "legal"
    if (
        item["domain"] == "housing"
        and re.search("危及|危险|隐患|不安全|燃气泄漏|消防", text)
        and re.search("安全|健康|人身", text)
    ):
        return "legal"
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
    evidence = item.get("evidence", "") + item.get("title", "")
    if domain == "deposit":
        return options.get("housing-rental-10") if "housing-rental-2" in options else None
    if item.get("rule") in {"unbounded_rent_increase", "unilateral_service_charge"} or (
        domain == "rent" and re.search("涨租|提高租金|单方.{0,8}(?:调整|提高|增加).{0,8}租金", evidence)
    ):
        return None
    if domain == "lease_term" and re.search("解除|终止|退租|解约", evidence):
        return None
    if domain == "rent" and re.search("逾期|迟延|催告|解除", evidence):
        return options.get("civil-722") or options.get("civil-721") or options.get("lease-civil-579")
    if domain == "housing" and re.search("维修|修理", evidence):
        return options.get("civil-712") or options.get("civil-713")
    if domain == "housing" and re.search("安全|健康", evidence):
        return options.get("civil-731")
    if domain == "lease_term":
        if re.search("转租", evidence):
            return options.get("civil-716") or options.get("civil-718")
        if re.search("续租|继续使用|优先承租", evidence):
            return options.get("civil-734")
        if re.search("返还|退房", evidence):
            return options.get("civil-733")
        if re.search("期限|租期", evidence):
            return options.get("civil-705") or options.get("civil-730")
    if domain == "lease_liability":
        if re.search("违约金|滞纳金", evidence):
            return options.get("lease-civil-585")
        if re.search("解除|终止|退租|解约", evidence):
            return options.get("lease-civil-566")
    if _topic(item) == "termination":
        return options.get("civil-566")
    if _topic(item) == "penalty":
        return options.get("civil-585")
    if domain == "ip" and "专利" in item["evidence"]:
        return options.get("civil-859")
    return next((options[i] for i in PREFER.get(domain, ()) if i in options), None)


_LEASE_SCOPE_LOCATION = re.compile(
    r"(?:^|[，：、])\s*(?:双方确认|双方一致确认)?(?:本|该|出租的|承租的)?(?:套|租赁)?"
    r"(?:房屋|住房|住宅|房产|租赁物|物业)(?:坐落于?|坐落在|位于|处于|在)城镇国有土地上?(?:$|[，,])"
)
_LEASE_SCOPE_NEGATION = re.compile(
    r"(?:不|并非|非|若|如|是否|假设|可能).{0,14}城镇国有土地|城镇国有土地.{0,12}(?:以外|之外|除外)|"
    r"不予确认|无法确认|待核实|有争议|不确定|需.{0,4}核对|适用范围|条例|[?？]"
)


def _lease_scope_confirmed(document):
    confirmed = False
    for clause in document["clauses"]:
        for statement in re.split(r"[。；\n]", clause["masked"]):
            if "集体土地" in statement or "集体所有土地" in statement:
                return False
            if "城镇国有土地" not in statement:
                continue
            if _LEASE_SCOPE_NEGATION.search(statement):
                return False
            confirmed |= bool(_LEASE_SCOPE_LOCATION.search(statement.strip()))
    return confirmed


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
    for name in ("rules", "trade", "rights", "all", "lease"):
        part = parts.get(name)
        if part is None:
            continue
        for key in ("input_tokens", "output_tokens"):
            metrics[key] += part.get(key, 0)
        if part.get("error"):
            metrics["errors"].append(name + "/" + part["error"])
            failures.update(part.get("failed_clauses") or clauses.keys())
        rows.extend(part["findings"])

    contract_type = document.get("contract_type", "software")
    allowed_domains = LEASE_DOMAINS if contract_type == "lease" else SOFTWARE_DOMAINS
    rows = [row for row in rows if row.get("domain") in allowed_domains]

    sources = {}
    lease_scope_confirmed = contract_type == "lease" and _lease_scope_confirmed(document)
    for domain in sorted({r["domain"] for r in rows if r["clause_id"]}):
        if domain == "deposit" and not lease_scope_confirmed:
            sources[domain] = []
            continue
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
        if clause and row["rule"] == "model" and row["domain"] in SOFTWARE_DOMAINS:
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
        lease_scope_unconfirmed = domain == "deposit" and not lease_scope_confirmed
        if lease_scope_unconfirmed:
            citation = None
        issues = []
        if offset < 0:
            issues.append("缺少可定位的合同原文")
        if document["warnings"]:
            issues.append("需核实附件或解析提示")
        if document.get("missing_attachments") and "需核实附件或解析提示" not in issues:
            issues.append("需核实附件或解析提示")
        if cid in failures or failures.intersection(row.get("related_clause_ids", [])):
            issues.append("模型审查不完整")
        if not citation:
            issues.append("缺少可核验的适用依据")
        if lease_scope_unconfirmed:
            issues.append("《住房租赁条例》适用范围待核实，合同未明确确认住房位于城镇国有土地上")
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
    if decision["action"] == "issue":
        return "人工标记为问题项，需进一步核实"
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
                item["domain"] in {"payment", "rent"}
                and not re.search(
                    r"(?:甲方|乙方|出租人|承租人|房东|租客)(?:应|须|需|承诺|负责|必须)?[^。；]{0,80}(?:支付|付款|结算|缴纳)",
                    text,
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
    pending = annotate_unresolved(document, report, draft)
    # Recheck only eligible revisions. Preserve the exact reasons already shown in the snapshot.
    rechecked = {}
    for item in report["findings"]:
        if item["is_unresolved"]:
            continue
        decision = draft[item["id"]]
        issue = check_decision(item, decision, clauses.get(item["clause_id"]), mapping)
        if issue:
            rechecked[item["id"]] = decision | {"issue": issue}
    if rechecked:
        pending = annotate_unresolved(document, report, draft | rechecked)
    revisions = []
    titles = {}
    for item in report["findings"]:
        decision = draft[item["id"]]
        title = documents.restore(item["title"], mapping)
        label = RISK_TYPES.get(item.get("risk_type"))
        titles[item["id"]] = f"【{LEVELS[item['severity']]} · {label}】{title}" if label else title
        if item["is_unresolved"]:
            continue
        citation = item["citation"]
        anchors = [item["anchor"]] + [
            clauses[cid]["anchor"] for cid in item.get("related_clause_ids", []) if cid in clauses
        ]
        row = dict(
            finding_id=item["id"],
            title=titles[item["id"]],
            anchor="、".join(anchors),
            original=clauses[item["clause_id"]]["text"],
        )
        row["text"] = (
            decision["text"]
            if decision["action"] == "edit"
            else documents.restore(item["suggestion"], mapping)
        )
        row["basis"] = (
            f"商业协商说明：{documents.restore(item['reason'], mapping)}\n"
            f"法律依据（适用性已由复核人确认）：{citation['law']}{citation['article']}（{citation['version']}，"
            f"{citation['effective']} 生效）\n{citation['quote']}\n"
            f"{citation['applicability']}\n{citation['url']}"
        )
        revisions.append(row)
    for row in pending:
        row["title"] = documents.restore(row["title"], mapping)
        row["basis"] = documents.restore(row["message"], mapping)
        row["heading"] = titles.get(row["finding_id"], row["title"])
        row["original"] = clauses.get(row["clause_id"], {}).get("text", "")
    return documents.render_docx(revisions, pending), [r["finding_id"] for r in revisions]
