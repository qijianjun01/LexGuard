"""Deterministic extraction of contract obligations and date rules."""

import re
from calendar import monthrange
from datetime import date, timedelta
from hashlib import sha256

_EXPLICIT_DATE = re.compile(r"(?P<year>20\d{2})\s*年\s*(?P<month>\d{1,2})\s*月\s*(?P<day>\d{1,2})\s*日")
_RELATIVE_DATE = re.compile(
    r"(?P<base>收到(?:交付物|成果|通知)|交付(?:完成)?|验收(?:通过)?|签收|合同生效|付款)"
    r"(?:后|之日起|起)?\s*(?P<count>[一二三四五六七八九十百千万零〇两\d]{1,4})\s*"
    r"(?P<unit>个?工作日|个?自然日|日历日|个?日|天|个月|月)"
)
_CHINESE_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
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
            due = date(int(explicit["year"]), int(explicit["month"]), int(explicit["day"]))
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


def _obligation(version, clause, domain, title, rule, *, source=None, suffix=""):
    identity = f"{clause.get('id', '')}:{suffix}" if suffix else clause.get("id", "")
    return {
        "id": obligation_id(version, identity, domain),
        "domain": domain,
        "clause_id": clause.get("id", ""),
        "anchor": clause.get("anchor", ""),
        "title": title,
        "source": source or str(clause.get("text", "")),
        "date_rule": rule,
        "due_date": rule.get("due_date"),
        "status": "unconfirmed",
        "reminder_days": 3,
    }


_DATE_ANY = re.compile(
    r"(?P<year>20\d{2})\s*[年.]\s*(?P<month>\d{1,2})\s*[月.]\s*(?P<day>\d{1,2})\s*日?"
)
_MONEY_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
_MONTHLY_RENT = re.compile(rf"月租金\s*(?:为\s*)?(?:人民币\s*)?(?P<amount>{_MONEY_NUMBER})\s*元")
_PAYMENT_DAY = re.compile(r"每月\s*(?P<day>\d{1,2})\s*日")
_RENT_RANGE = re.compile(
    r"(?P<year>20\d{2})\s*年\s*(?P<first>\d{1,2})\s*至\s*"
    r"(?P<last>\d{1,2})\s*月\s*各月\s*(?P<day>\d{1,2})\s*日"
)
_TERM_RANGE = re.compile(
    r"(?:租期|租赁期限?|租赁期间)(?:共|为)?(?:\s*\d+\s*个月?，?)?\s*自?\s*"
    r"(?P<start>20\d{2}年\d{1,2}月\d{1,2}日)\s*起?\s*至\s*"
    r"(?P<end>20\d{2}年\d{1,2}月\d{1,2}日)"
)


def _date_from_string(value):
    match = _DATE_ANY.search(value)
    if not match:
        return None
    try:
        return date(int(match["year"]), int(match["month"]), int(match["day"]))
    except ValueError:
        return None


def _table_cells(text):
    cells = {}
    for part in text.split("；"):
        match = re.match(r"第(\d{1,5})列：(.+)", part)
        if match:
            cells[int(match[1])] = match[2].strip()
    return cells


def _row_amount(value):
    cleaned = re.sub(r"^每期\s*", "", value.strip())
    match = re.fullmatch(rf"(?:人民币\s*)?({_MONEY_NUMBER})\s*元?", cleaned)
    return f"{match[1]}元" if match else None


def _month_add(year, month, offset):
    total = year * 12 + month - 1 + offset
    return total // 12, total % 12 + 1


def _plain_rent_schedule(clauses, version, perspective, has_table_schedule):
    if has_table_schedule:
        return []
    term_match = next(
        (
            _TERM_RANGE.search(str(c.get("text", "")))
            for c in clauses
            if _TERM_RANGE.search(str(c.get("text", "")))
        ),
        None,
    )
    start = _date_from_string(term_match["start"]) if term_match else None
    end = _date_from_string(term_match["end"]) if term_match else None
    result = []
    verb = "支付" if perspective == "tenant" else "收取"
    for clause in clauses:
        text = str(clause.get("text", ""))
        match = _MONTHLY_RENT.search(text)
        if not match:
            continue
        amount = f"{match['amount']}元"
        payment_day = _PAYMENT_DAY.search(text)
        if not payment_day or not 1 <= int(payment_day["day"]) <= 31:
            result.append(
                _obligation(
                    version,
                    clause,
                    "rent",
                    f"每月租金 {amount}，日期待确认",
                    {"kind": "unspecified", "text": ""},
                    suffix="monthly-rent-unspecified",
                )
            )
            continue
        if start is None or end is None or end < start:
            result.append(
                _obligation(
                    version,
                    clause,
                    "rent",
                    f"每月租金 {amount}，{verb}，日期待确认",
                    {"kind": "unspecified", "text": ""},
                    suffix="monthly-rent-unspecified",
                )
            )
            continue
        day = int(payment_day["day"])
        # A long contract becomes one unconfirmed recurring item instead of thousands of dates.
        duration = (end.year - start.year) * 12 + end.month - start.month + 1
        if duration > 120:
            result.append(
                _obligation(
                    version,
                    clause,
                    "rent",
                    f"每月租金 {amount}，{verb}，周期超过10年待分期确认",
                    {"kind": "unspecified", "text": payment_day.group()},
                    suffix="monthly-rent-long-term",
                )
            )
            continue
        for offset in range(duration):
            year, month = _month_add(start.year, start.month, offset)
            due = date(year, month, min(day, monthrange(year, month)[1]))
            if due < start or due > end:
                continue
            result.append(
                _obligation(
                    version,
                    clause,
                    "rent",
                    f"租金 {amount}，{verb}",
                    {"kind": "explicit", "text": payment_day.group(), "due_date": due.isoformat()},
                    suffix=f"monthly-rent-{due.isoformat()}",
                )
            )
    return result


def _rent_schedule(clauses, version, perspective):
    result = []
    for clause in clauses:
        cells = _table_cells(str(clause.get("text", "")))
        if 1 not in cells or 3 not in cells or 4 not in cells or "期" not in cells[1]:
            continue
        amount = _row_amount(cells[4])
        if not amount:
            continue
        verb = "支付" if perspective == "tenant" else "收取"
        range_match = _RENT_RANGE.search(cells[3])
        if range_match:
            year, first, last, day = (int(range_match[key]) for key in ("year", "first", "last", "day"))
            if not 1 <= first <= last <= 12 or not 1 <= day <= 31:
                continue
            # Sequence starts after any explicit first period already listed.
            range_prefix = re.search(r"第?\s*(\d{1,4})\s*至\s*(\d{1,4})期", cells[1])
            starting = int(range_prefix[1]) if range_prefix else len(result) + 1
            for index, month in enumerate(range(first, last + 1), starting):
                try:
                    due = date(year, month, day)
                except ValueError:
                    continue
                result.append(
                    _obligation(
                        version,
                        clause,
                        "rent",
                        f"第{index}期租金 {amount}，{verb}",
                        {"kind": "explicit", "text": range_match.group(), "due_date": due.isoformat()},
                        suffix=f"rent-{index}-{due.isoformat()}",
                    )
                )
            continue
        due = _date_from_string(cells[3])
        if due is None:
            continue
        ordinal = re.search(r"第\s*(\d{1,4})期", cells[1])
        if ordinal:
            index = int(ordinal[1])
            title = f"第{index}期租金 {amount}，{verb}"
        else:
            # Unknown schedule row order does not affect its stable date based identity.
            index = None
            title = f"租金 {amount}，{verb}"
        result.append(
            _obligation(
                version,
                clause,
                "rent",
                title,
                {"kind": "explicit", "text": cells[3], "due_date": due.isoformat()},
                suffix=f"rent-{index or 'date'}-{due.isoformat()}",
            )
        )
    return result


def _lease_extract(clauses, version, perspective):
    result = _rent_schedule(clauses, version, perspective)
    result.extend(_plain_rent_schedule(clauses, version, perspective, bool(result)))
    term_clause = next((c for c in clauses if _TERM_RANGE.search(str(c.get("text", "")))), None)
    term_match = _TERM_RANGE.search(str(term_clause.get("text", ""))) if term_clause else None
    term_start = _date_from_string(term_match["start"]) if term_match else None
    term_end = _date_from_string(term_match["end"]) if term_match else None

    handover_clause = next(
        (
            c
            for c in clauses
            if re.search(
                r"(?:交付|交房).{0,5}(?:房屋|钥匙)|(?:房屋|钥匙).{0,5}交付", str(c.get("text", ""))
            )
            and _DATE_ANY.search(str(c.get("text", "")))
        ),
        None,
    )
    handover_date = (
        _date_rule(str(handover_clause.get("text", "")))
        if handover_clause
        else {"kind": "unspecified", "text": ""}
    )
    if handover_clause and handover_date.get("kind") != "unspecified":
        result.append(
            _obligation(
                version, handover_clause, "housing", "房屋交接", handover_date, suffix="handover"
            )
        )

    deposit_sentences = [
        (c, sentence)
        for c in clauses
        for sentence in re.split(r"[。；;\n]", str(c.get("text", "")))
        if "押金" in sentence
    ]
    payment = next(
        (
            (c, sentence)
            for c, sentence in deposit_sentences
            if re.search(
                r"(?:支付|交纳|缴纳|交付|收取)(?:租赁|房屋)?押金|押金.{0,20}(?:交纳|缴纳|支付)",
                sentence,
            )
            and not re.search(
                r"(?:无需|无须|不用|不得|免于|不再).{0,8}(?:支付|缴纳|交纳|交付|收取)", sentence
            )
        ),
        None,
    )
    if payment:
        deposit_clause, text = payment
        amount_match = re.search(rf"押金\s*(?:为\s*)?(?:人民币\s*)?({_MONEY_NUMBER})\s*元", text)
        due_rule = _date_rule(text)
        if re.search("交房日|交房当日|交房时", text) and due_rule["kind"] == "unspecified":
            due_rule = handover_date | {"text": "交房日"}
        action = "收取押金" if perspective == "landlord" else "支付押金"
        result.append(
            _obligation(
                version,
                deposit_clause,
                "deposit",
                f"{action} {amount_match[1]}元" if amount_match else action,
                due_rule,
                suffix="deposit-pay",
            )
        )

    refund = max(
        (
            (c, sentence)
            for c, sentence in deposit_sentences
            if re.search(r"退还|返还|退回", sentence)
            and not re.search(r"(?:不|无须|无需|免于|拒绝).{0,6}(?:退还|返还|退回)", sentence)
        ),
        key=lambda pair: bool(re.search(r"交接完成后\s*\d{1,4}\s*个?自然日内", pair[1])),
        default=None,
    )
    if refund:
        refund_clause, text = refund
        relative = re.search(r"交接完成后\s*(\d{1,4})\s*个?自然日内", text)
        if relative:
            count = int(relative[1])
            rule = {
                "kind": "relative",
                "text": relative.group(),
                "base": "交接完成",
                "count": count,
                "unit": "个自然日",
                "offset_days": count,
            }
        else:
            rule = _date_rule(text)
        result.append(
            _obligation(version, refund_clause, "deposit", "退还押金余额", rule, suffix="deposit-refund")
        )

    if term_clause and term_start:
        result.append(
            _obligation(
                version,
                term_clause,
                "lease_term",
                "租赁开始",
                {"kind": "explicit", "text": term_match["start"], "due_date": term_start.isoformat()},
                suffix="term-start",
            )
        )
    if term_clause and term_end:
        result.append(
            _obligation(
                version,
                term_clause,
                "lease_term",
                "租赁到期",
                {"kind": "explicit", "text": term_match["end"], "due_date": term_end.isoformat()},
                suffix="term-end",
            )
        )
    renew_clause = next(
        (
            c
            for c in clauses
            if "续租" in str(c.get("text", ""))
            and re.search(r"届满前\s*\d+\s*日", str(c.get("text", "")))
        ),
        None,
    )
    renew_match = (
        re.search(r"届满前\s*(\d{1,4})\s*日", str(renew_clause.get("text", "")))
        if renew_clause
        else None
    )
    if renew_clause and term_end and renew_match:
        days = int(renew_match[1])
        due = term_end - timedelta(days=days)
        result.append(
            _obligation(
                version,
                renew_clause,
                "lease_term",
                "续租通知期限",
                {
                    "kind": "relative",
                    "text": f"租期届满前{days}日",
                    "base": "租期届满",
                    "count": days,
                    "unit": "日",
                    "offset_days": days,
                    "due_date": due.isoformat(),
                },
                suffix="renewal-notice",
            )
        )

    return list({item["id"]: item for item in result}.values())


def extract(
    clauses: list[dict],
    findings: list[dict],
    version: str,
    *,
    contract_type="software",
    perspective="developer",
) -> list[dict]:
    if contract_type == "lease":
        if perspective not in {"tenant", "landlord"}:
            raise ValueError("租赁合同审查身份无效")
        return _lease_extract(clauses, version, perspective)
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


_PAYMENT_TERMS = re.compile(r"付款|支付|结算|回款|尾款|首付款|进度款|服务费|开发费")
_ACCEPTANCE_TERMS = re.compile(r"验收|交付|签收")
_NEGATED = re.compile(r"(?:无需|无须|不承担|不再|不予|不得).{0,8}(?:支付|付款|验收|交付)")
_PERIOD = re.compile(r"每(?P<period>月|季度|年)\s*(?P<day>\d{1,2})\s*日")
_RANGE = re.compile(
    r"(?P<start>20\d{2}年\d{1,2}月\d{1,2}日)\s*起?\s*至\s*"
    r"(?P<end>20\d{2}年\d{1,2}月\d{1,2}日)"
)
_AMOUNT = re.compile(rf"(?:人民币\s*)?({_MONEY_NUMBER})\s*元|(?<!\d)(\d{{1,3}}(?:\.\d{{1,2}})?)%")


def extract_calendar(clauses, findings, version, *, contract_type="software", perspective="developer"):
    """Include ordinary obligations alongside review findings, with explicit dates where supported."""
    result = extract(clauses, findings, version, contract_type=contract_type, perspective=perspective)
    if contract_type == "lease":
        return result
    covered = {(item["clause_id"], item["domain"]): item for item in result}
    consumed = set()
    term = next(
        (
            _RANGE.search(str(c.get("text", "")))
            for c in clauses
            if _RANGE.search(str(c.get("text", "")))
        ),
        None,
    )
    start = _date_from_string(term["start"]) if term else None
    end = _date_from_string(term["end"]) if term else None
    for clause in clauses:
        sentences = [
            s.strip()
            for s in re.split(
                r"[。；;\n]|[，,](?=第[一二三四五六七八九十\d]+期)|(?<=%)[，,]",
                str(clause.get("text", "")),
            )
            if s.strip()
        ]
        for index, sentence in enumerate(sentences):
            if _NEGATED.search(sentence):
                continue
            # A payment triggered by acceptance belongs to payment; the event is linked separately.
            domain = (
                "payment"
                if _PAYMENT_TERMS.search(sentence)
                else ("acceptance" if _ACCEPTANCE_TERMS.search(sentence) else None)
            )
            if not domain:
                continue
            key = (clause.get("id"), domain)
            existing = covered.get(key) if key not in consumed else None
            if existing:
                consumed.add(key)
            amount = _AMOUNT.search(sentence)
            amount_text = (
                amount[1] + "元"
                if amount and amount[1]
                else amount[2] + "%"
                if amount and amount[2]
                else None
            )
            period = _PERIOD.search(sentence) if domain == "payment" else None
            if period and start and end and end >= start:
                day = int(period["day"])
                step = {"月": 1, "季度": 3, "年": 12}[period["period"]]
                months = (end.year - start.year) * 12 + end.month - start.month
                if 1 <= day <= 31 and months <= 120:
                    first = True
                    for offset in range(0, months + 1, step):
                        year, month = _month_add(start.year, start.month, offset)
                        due = date(year, month, min(day, monthrange(year, month)[1]))
                        if start <= due <= end:
                            item = _obligation(
                                version,
                                clause,
                                domain,
                                "周期付款",
                                {
                                    "kind": "explicit",
                                    "text": period.group(),
                                    "due_date": due.isoformat(),
                                },
                                source=sentence,
                                suffix=f"calendar-{index}-{due.isoformat()}",
                            )
                            if first and existing:
                                existing.update(
                                    {k: item[k] for k in ("date_rule", "due_date", "source")}
                                )
                                existing["amount"] = amount_text
                            else:
                                result.append(item | {"amount": amount_text})
                            first = False
                    continue
            rule = _date_rule(sentence)
            if existing:
                if rule["kind"] != "unspecified":
                    existing.update(date_rule=rule, due_date=rule.get("due_date"))
                if amount_text:
                    existing["amount"] = amount_text
                continue
            item = _obligation(
                version,
                clause,
                domain,
                "付款事项" if domain == "payment" else "验收事项",
                rule,
                source=sentence,
                suffix=f"calendar-{index}",
            )
            result.append(item | {"amount": amount_text})
    return list({item["id"]: item for item in result}.values())
