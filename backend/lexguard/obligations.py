"""Deterministic extraction of contract obligations and date rules."""

import re
from datetime import date
from hashlib import sha256

_EXPLICIT_DATE = re.compile(r"(?P<year>20\d{2})\s*年\s*(?P<month>\d{1,2})\s*月\s*(?P<day>\d{1,2})\s*日")
_RELATIVE_DATE = re.compile(
    r"(?P<base>收到(?:交付物|成果|通知)|交付(?:完成)?|验收(?:通过)?|签收|合同生效|付款)"
    r"(?:后|之日起|起)?\s*(?P<count>[一二三四五六七八九十百千万零〇两\d]{1,4})\s*"
    r"(?P<unit>个?工作日|个?日|天|个月|月)"
)
_CHINESE_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_DOMAIN_TERMS = {
    "acceptance": ("验收", "交付", "反馈", "测试"),
    "payment": ("付款", "支付", "回款", "尾款", "费用", "发票"),
    "liability": ("违约", "赔偿", "责任"),
    "ip": ("知识产权", "著作权", "源代码", "许可"),
}


def _number(value: str) -> int | None:
    if value.isdigit():
        return int(value)
    total = 0
    section = 0
    number = 0
    for char in value:
        if char in _CHINESE_DIGITS:
            number = _CHINESE_DIGITS[char]
        elif char in {"十", "百", "千", "万"}:
            unit = {"十": 10, "百": 100, "千": 1000, "万": 10000}[char]
            if number == 0:
                number = 1
            section += number * unit
            number = 0
        else:
            return None
        if char == "万":
            total += section
            section = 0
    result = total + section + number
    return result if result > 0 else None


def _date_rule(text: str) -> dict:
    explicit = _EXPLICIT_DATE.search(text)
    if explicit:
        try:
            due = date(
                int(explicit["year"]), int(explicit["month"]), int(explicit["day"])
            )
        except ValueError:
            due = None
        if due:
            return {
                "kind": "explicit",
                "text": explicit.group(),
                "due_date": due.isoformat(),
            }

    relative = _RELATIVE_DATE.search(text)
    if relative:
        count = _number(relative["count"])
        if count is not None:
            unit = relative["unit"]
            multiplier = 30 if "月" in unit else 1
            return {
                "kind": "relative",
                "text": relative.group(),
                "base": relative["base"],
                "count": count,
                "unit": unit,
                "offset_days": count * multiplier,
            }
    return {"kind": "unspecified", "text": ""}


def obligation_id(version: str, clause_id: str, domain: str) -> str:
    value = f"{version}\0{clause_id}\0{domain}".encode()
    return "ob_" + sha256(value).hexdigest()[:24]


def extract(clauses: list[dict], findings: list[dict], version: str) -> list[dict]:
    by_id = {clause.get("id"): clause for clause in clauses}
    result = []
    for finding in findings:
        domain = finding.get("domain", "")
        clause_id = finding.get("clause_id", "")
        clause = by_id.get(clause_id)
        if domain not in {"acceptance", "payment", "liability", "ip"} or not clause:
            continue
        text = str(clause.get("text", ""))
        rule = _date_rule(text)
        source = text
        if rule["kind"] == "unspecified":
            for context in clauses:
                context_text = str(context.get("text", ""))
                if context is clause or not any(
                    term in context_text for term in _DOMAIN_TERMS.get(domain, ())
                ):
                    continue
                context_rule = _date_rule(context_text)
                if context_rule["kind"] != "unspecified":
                    rule = context_rule
                    source = f"{text}\n{context_text}"
                    break
        result.append(
            {
                "id": obligation_id(version, clause_id, domain),
                "domain": domain,
                "clause_id": clause_id,
                "anchor": clause.get("anchor", ""),
                "title": finding.get("title", "待确认合同事项"),
                "source": source,
                "date_rule": rule,
                "due_date": rule.get("due_date"),
                "status": "unconfirmed",
                "reminder_days": 3,
            }
        )
    unique = {item["id"]: item for item in result}
    return list(unique.values())
