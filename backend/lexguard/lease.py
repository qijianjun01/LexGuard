"""Deterministic first-pass screening for Chinese residential leases."""

import re
from decimal import Decimal

from . import rules

_RULES = {
    "unconditional_deposit_loss": (
        "deposit",
        "high",
        "押金被无条件扣留",
        "押金用于结算有凭据的欠费和应由承租人承担的损失，交接完成后七日内退还剩余部分。",
        "请逐项列明允许扣款的事由、凭证和押金退还期限。",
        "即便租金和费用已结清且房屋完好，仍可能损失整笔押金。",
    ),
    "rent_penalty_unbounded": (
        "lease_liability",
        "high",
        "租金逾期违约金可能过高或没有累计上限",
        "双方可结合欠付金额、持续时间和实际损失协商合理的逾期责任及累计上限。",
        "建议结合逾期租金、实际损失和救济条件核对违约金比例及累计金额。",
        "高比例的日违约金会随逾期天数快速增加，合同还应明确累计上限。",
    ),
    "early_exit_double_recovery": (
        "lease_liability",
        "high",
        "提前退租可能同时承担违约金并损失全部押金",
        "提前解除时按约定结算已发生的租金和有依据的费用；押金余额在交接后约定期限内退还。",
        "建议说明提前解除违约金与押金扣除的关系，避免同一解除事由下重复计收。",
        "按合同中的月租金和押金计算，提前退租时违约金和押金合计可能为 {amount} 元；实际结算仍需核实欠费、损坏和其他适用约定。",
    ),
    "landlord_exit_double_recovery": (
        "lease_liability",
        "medium",
        "提前退租约定可能引发重复费用结算争议",
        "明确违约金、欠费、实际损坏和押金返还之间的抵扣顺序，避免重复计算。",
        "建议把违约金与押金扣款的结算项目、凭据和退还时间分别列明。",
        "同时没收押金并收取违约金可能引发费用是否重复及实际损失是否充分说明的争议。",
    ),
    "unbounded_rent_increase": (
        "rent",
        "high",
        "租金调整缺少明确条件或通知限制",
        "租期内租金不作调整；续租租金由双方另行协商并签署书面协议。",
        "建议明确租金调整的时间、条件、幅度和通知方式。",
        "单方调整租金可能导致租住成本不确定。",
    ),
    "unilateral_service_charge": (
        "rent",
        "high",
        "出租人可单方增加承租人的物业费用",
        "明确物业费承担方、计费标准和调整程序，变更承担方式须由双方书面确认。",
        "请提供物业账单，并确认承担方及调价条件。",
        "出租人可自行加价并要求承租人付款，实际租住成本可能超出原约定。",
    ),
    "deposit_no_return_terms": (
        "deposit",
        "medium",
        "押金返还条件或结算期限不明确",
        "双方完成房屋交接并结清费用后，出租人应在七个自然日内退还押金余额；扣款须列明依据和金额。",
        "建议约定验收交接、费用结算、扣款凭据和押金返还期限。",
        "缺少结算和返还期限会增加退租争议。",
    ),
    "unrestricted_landlord_entry": (
        "privacy",
        "high",
        "出租人入户条件或通知程序不明确",
        "出租人检查或维修应提前通知承租人并约定时间；紧急情况应尽快告知。",
        "建议约定合理提前通知、入户时间和紧急例外。",
        "无明确程序的入户安排可能影响承租人对房屋的正常使用和隐私。",
    ),
    "tenant_all_repairs": (
        "housing",
        "medium",
        "房屋维修责任可能被概括转由承租人承担",
        "自然损耗及非因承租人原因产生的维修由出租人负责；因承租人过错产生的合理修复费用由承租人承担。",
        "建议区分自然损耗、房屋固有问题和承租人过错造成的损坏。",
        "概括分配维修费用会使双方难以判断维修责任和费用承担。",
    ),
    "unsafe_housing": (
        "housing",
        "high",
        "房屋危及安全或健康时仍限制解除",
        "房屋危及承租人安全或健康时，承租人可以解除合同，双方据实结清租金、押金及相关费用。",
        "请明确危险房屋的停用、解除及退费处理方式。",
        "即使房屋危及安全或健康也限制退出，可能使居住者继续面临危险。",
    ),
    "unrestricted_sublet": (
        "lease_term",
        "medium",
        "转租授权未限定对象和条件",
        "转租须事先取得出租人书面同意，双方核对次承租人、用途、期限和责任承担。",
        "建议在转租前确认实际居住人及其使用条件。",
        "概括授权可能使出租人难以掌握实际使用人及房屋使用情况。",
    ),
    "automatic_renewal": (
        "lease_term",
        "medium",
        "无条件续租限制到期安排",
        "租期届满前双方协商续租期限和租金，同等条件下承租人享有优先承租权。",
        "请核对续租条件、期限和通知要求。",
        "无条件续租可能影响房屋到期收回或重新定价。",
    ),
}

_EXIT = re.compile(
    r"提前(?:解除|终止|退租|退房|解约|搬离|搬出)|租期未满|未到期.{0,5}退租"
    r"|(?:租期|合同|租约)(?:届满|到期)前.{0,6}(?:搬离|搬出|退房|退租|解除)"
)
_LANDLORD_EXIT = re.compile(r"提前(?:收回|收房)|(?:出租[人方]|房东).{0,12}提前(?:解除|终止|解约)")
_FORFEIT = re.compile(
    r"(?:押金|保证金).{0,14}(?:全额归|全部归|归(?:甲方|房东|出租)|没收|扣光|(?:全额|全部|一律)扣|不(?:予|再)?(?:退|返))"
    r"|(?:没收|全额扣(?:除|留)?|全部扣(?:除|留)?|扣(?:除|留)全部|不(?:予|再)?(?:退还|返还)).{0,8}(?:押金|保证金)"
    r"|(?:全部|全额)(?:押金|保证金).{0,6}(?:扣留|扣除|没收)"
)
_OFFSET = re.compile(
    r"择一|二选一|不重复|不另(?:行)?(?:支付|收取)|无需.{0,10}违约金|免(?:付|收|除).{0,8}违约金"
    r"|(?:押金|保证金).{0,12}(?:冲抵|抵扣|抵作|抵充|抵偿|充抵|转为|扣抵).{0,14}违约金"
    r"|违约金.{0,10}(?:从|由).{0,6}(?:押金|保证金).{0,8}(?:抵|扣)"
    r"|(?:不得|禁止|不再).{0,8}(?:没收|扣留|扣除)(?:全部)?(?:押金|保证金)"
    r"|(?:押金|保证金).{0,12}(?:不得|禁止|不再|无权).{0,5}(?:没收|扣留|扣除)"
)
_NUMBER = {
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
    "十": 10,
}
_FIGURE = r"(?:人民币|[¥￥])?\s*([0-9][0-9,，]{0,13}(?:\.\d{1,2})?)\s*元"
_RENT_VALUE = re.compile(
    r"(?:每月(?:租金|房租)|月租金?|租金(?:每月|按月)|每月(?:支付|收取)租金)\s*(?:为|是|共计|[:：])?\s*"
    + _FIGURE
)
_DEPOSIT_VALUE = re.compile(r"(?:押金|保证金)\s*(?:为|是|共计|[:：])?\s*" + _FIGURE)
_MONTHS = re.compile(r"([一二两三四五六七八九十]|\d{1,2})个?月(?:的)?(?:租金|房租|月租)")
_DAILY = re.compile(r"按日|每天|每日|每.{0,6}(?:一|1)(?:天|日)|日利率|日费率|日万分|日千分|日百分|逐日")
_RATE = re.compile(
    r"(\d{1,4}(?:\.\d{1,6})?)\s*([%％‰])"
    r"|([百千万])分之([零〇一二两三四五六七八九十](?:点[零〇一二三四五六七八九]{1,5})?|\d{1,4}(?:\.\d{1,5})?)"
    r"(?![零〇一二两三四五六七八九十点\d])"
)
_CAP = re.compile(
    r"(?:累计|合计|总(?:金)?额|最高|封顶|上限).{0,12}(?:不超过|不得超过|为|不高于|不得高于|限于|封顶)|以.{1,16}为限"
)
_LANDLORD = re.compile(r"出租[人方]|房东|甲方")
_BROAD = re.compile(
    r"随时|任[意何]|自行|单方|擅自|无条件|自由|无需|无须|不[用经]|未经|可直接|有权直接|不必|不受限制"
)
_DENIED = re.compile(r"不得|不能|禁止|无权|不可|不允许|不应|不可以|严禁")
_UNCONDITIONAL = re.compile(r"无论|不论|任何情况|一概|概不|一律|无条件|签约(?:时|后)?即归|不管是否")
_ENTRY = re.compile(
    r"进入(?!第|下一|新年|次年|续租期|租期|下个|签约|履行)|入户|入室|进屋|入内|进房|进出"
)


def _unique_amount(clauses, pattern):
    candidates = {}
    for clause in clauses:
        for match in pattern.finditer(clause["masked"]):
            raw = match[1].replace("，", ",")
            if re.fullmatch(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?", raw):
                candidates.setdefault(Decimal(raw.replace(",", "")), clause["id"])
    return next(iter(candidates.items())) if len(candidates) == 1 else (None, None)


def _high_daily_rate(text):
    if not (_DAILY.search(text) and re.search(r"逾期|拖欠|延迟|迟延|滞纳|违约金|欠租", text)):
        return False
    if _CAP.search(text) or re.search(r"无需支付|免收|不计收|不收取|不得收取", text):
        return False
    match = _RATE.search(text)
    if not match:
        return False
    if match[1]:
        rate = float(match[1]) / (10 if match[2] == "‰" else 1)
    else:
        value = "".join(str(_NUMBER.get(ch, ch)) for ch in match[4].replace("点", "."))
        rate = float(value) / {"百": 1, "千": 10, "万": 100}[match[3]]
    # Screening threshold, not a statutory limit.
    return rate >= 0.5


def _double_charge(clauses, add, perspective):
    rent, rid = _unique_amount(clauses, _RENT_VALUE)
    deposit, did = _unique_amount(clauses, _DEPOSIT_VALUE)
    forfeits = [
        c for c in clauses if _FORFEIT.search(c["masked"]) and not _LANDLORD_EXIT.search(c["masked"])
    ]
    if not forfeits:
        return
    for index, clause in enumerate(clauses):
        text = clause["masked"]
        if "违约金" not in text or _OFFSET.search(text):
            continue
        if _LANDLORD_EXIT.search(text) or re.search(r"(?:无论|不论|不管)是否提前", text):
            continue
        event = None
        if not _EXIT.search(text):
            previous = clauses[index - 1] if index else None
            if not (
                previous
                and _EXIT.search(previous["masked"])
                and not _LANDLORD_EXIT.search(previous["masked"])
                and _FORFEIT.search(text)
                and re.search("上述|前款|该情形|通知|同时适用", text)
            ):
                continue
            event = previous["id"]
        # Only a connected settlement provision can offset this charge. A
        # waiver for a different termination event does not waive this one.
        following = clauses[index + 1]["masked"] if index + 1 < len(clauses) else ""
        if (
            _OFFSET.search(following)
            and re.match(r"(?:前款|上款|上一条|上述|该笔|该项|押金|保证金|违约金|提前退租时)", following)
            and not _LANDLORD_EXIT.search(following)
        ):
            continue
        # Require the same event or a continuation, never a generic right
        # to withhold a deposit for damage or arrears elsewhere in the lease.
        linked = (
            clause
            if _FORFEIT.search(text)
            else next(
                (
                    c
                    for c in forfeits
                    if (
                        _EXIT.search(c["masked"])
                        or (
                            index + 1 < len(clauses)
                            and c is clauses[index + 1]
                            and re.match(
                                r"(?:此外|同时|另行|另|并|且)?(?:押金|保证金|没收|上述情形|该情形)",
                                c["masked"],
                            )
                        )
                    )
                ),
                None,
            )
        )
        if linked is None or _OFFSET.search(linked["masked"]):
            continue
        if linked is not clause and _UNCONDITIONAL.search(linked["masked"]):
            continue
        if re.search(r"[。；](?:无论|不论|不管).{0,16}(?:履约|履行|违约)", text):
            continue
        related = list(dict.fromkeys(v for v in (linked["id"], event, rid, did) if v))
        if perspective == "landlord":
            add("landlord_exit_double_recovery", clause, text, related=related)
            continue
        months = _MONTHS.search(text)
        reason = "提前退租可能同时产生违约金和押金损失，需结合违约金计算方式和实际押金数额核实。"
        if months and rent and deposit:
            n = int(_NUMBER.get(months[1], months[1]))
            total = rent * n + deposit
            amount = f"{total:,.2f}".removesuffix(".00")
            reason = _RULES["early_exit_double_recovery"][5].format(amount=amount)
            reason = f"月租 {rent:,} 元 × {n} 个月 + 押金 {deposit:,} 元。{reason}"
        add("early_exit_double_recovery", clause, text, related=related, reason=reason)


def scan(clauses: list[dict], perspective: str = "tenant") -> list[dict]:
    """Return grounded negotiation signals for a renter or landlord."""
    if perspective not in {"tenant", "landlord"}:
        raise ValueError("perspective must be tenant or landlord")
    results = {}

    def add(
        name: str,
        clause: dict,
        evidence: str,
        *,
        related: list[str] | None = None,
        reason: str | None = None,
        high: bool = False,
    ) -> None:
        key = (clause["id"], name)
        if key in results and (not high or results[key]["severity"] == "high"):
            return
        domain, severity, title, suggestion, message, default_reason = _RULES[name]
        item = rules._item(
            domain,
            clause["id"],
            name,
            "high" if high else severity,
            title,
            evidence,
            suggestion,
            message,
            reason or default_reason,
        )
        if related:
            item["related_clause_ids"] = [
                identifier for identifier in related if identifier != clause["id"]
            ]
        results[key] = item

    _double_charge(clauses, add, perspective)
    combined_fees = {item["clause_id"] for item in results.values()}
    refund_deadline = any(
        re.search(r"押金|保证金", c["masked"])
        and re.search(r"退还|返还|退回", c["masked"])
        and re.search(
            r"(?:\d+|[一二三四五六七八九十]+)\s*个?(?:工作日|自然日|日|天)内|当日|当天|当场", c["masked"]
        )
        for c in clauses
    )
    for i, clause in enumerate(clauses):
        text = clause["masked"]
        next_text = clauses[i + 1]["masked"] if i + 1 < len(clauses) else ""
        for sentence in re.findall(r"[^。！？\n]+", text):
            if _high_daily_rate(sentence) and not (
                re.search(r"违约金|滞纳金", next_text)
                and _CAP.search(next_text)
                or re.search(r"违约金|滞纳金", text)
                and _CAP.search(text)
            ):
                add("rent_penalty_unbounded", clause, sentence)
            if _LANDLORD.search(sentence) and not _DENIED.search(
                re.sub(
                    r"(?:不得|无权|不能).{0,6}(?:拒绝|阻拦|阻止|阻碍|干涉|反对|维持原价|异议)",
                    "",
                    sentence,
                )
            ):
                increase = re.search(
                    r"(?:涨租|调租|加租|上调|调高|提高|增加|调整|变更|确定|决定|重定|改价)", sentence
                )
                if (
                    increase
                    and re.search(r"租金|房租|租价|租额|涨租|调租|加租|欠租", sentence)
                    and (_BROAD.search(sentence) or re.search(r"认为.{0,10}即可.{0,6}改价", sentence))
                    and not re.search(r"协商一致|书面同意后|续租时|涨幅不超过|每年不超过", sentence)
                ):
                    add("unbounded_rent_increase", clause, sentence)
                elif (
                    re.search(r"(?:自行|单方|任意|随时).{0,8}(?:上调|调高|提高|增加)物业费", sentence)
                    and re.search(r"(?:承租[人方]|租客|乙方).{0,6}(?:支付|承担|缴纳)", sentence)
                    and not re.search("协商一致|同意后", sentence)
                ):
                    add("unilateral_service_charge", clause, sentence)
                entry = _ENTRY.search(sentence)
                if (
                    entry
                    and _BROAD.search(sentence)
                    and not re.search(
                        r"紧急|抢修|抢险|漏水|火灾|燃气泄漏|经双方约定"
                        r"|(?<!未)经(?:承租[人方]|租客|乙方)(?:事先)?(?:书面)?同意后",
                        re.sub(r"除(?:上述)?紧急(?:情况|情形)(?:以)?外", "", sentence),
                    )
                ):
                    add("unrestricted_landlord_entry", clause, sentence)
            if (
                clause["id"] not in combined_fees
                and (
                    _UNCONDITIONAL.search(sentence)
                    or re.search(r"永久归|正常(?:期满|到期|退房)|无欠(?:费|款)|房屋完好", sentence)
                    or re.search(r"(?:剩余金额|余额|余款).{0,5}不(?:予|再)?(?:退|返)", sentence)
                )
                and re.search("押金|保证金", sentence)
                and (
                    _FORFEIT.search(sentence)
                    or re.search(
                        r"(?:不予?|不再|无须|无需)(?:退|返)|不得(?:申请|请求|要求)?(?:退|返)"
                        r"|作为.{0,12}(?:收入|报酬|固定收益)",
                        sentence,
                    )
                )
                and not _OFFSET.search(sentence)
            ):
                add("unconditional_deposit_loss", clause, sentence)
            elif (
                clause["id"] not in combined_fees
                and not refund_deadline
                and re.search("退还|返还|退回", sentence)
                and re.search("押金|保证金", sentence)
                and not _FORFEIT.search(sentence)
            ):
                add("deposit_no_return_terms", clause, sentence)
            repair = re.search(
                r"(?:维修|修理|修缮|维护|加固).{0,18}(?:均由|全部由|概由|一律由)(?:承租[人方]|租客|乙方)|"
                r"(?:承租[人方]|租客|乙方).{0,18}(?:承担|负责).{0,8}(?:全部|一切|所有)(?:维修|修理|修缮|维护)",
                sentence,
            )
            structure = re.search(
                r"房屋主体|房屋结构|主体结构|承重|自然损耗|自然老化|地基|沉降|楼板|屋面|外墙", sentence
            )
            if repair and re.search(
                r"因(?:承租[人方]|租客|乙方).{0,14}(?:损坏|过错|人为|不当|违规)"
                r"|(?:租客|承租[人方]|乙方).{0,4}(?:无需|不得|不必)|除外|另由出租人",
                sentence,
            ):
                repair = None
            if (
                repair
                and structure
                and re.search(r"不论|无论|不分原因|包括|全部|一切|所有|均由|一律由", sentence)
            ):
                add("tenant_all_repairs", clause, sentence, high=True)
            elif repair and not re.search(r"因.{0,12}(?:损坏|过错|人为|不当)|不得|无需", sentence):
                add("tenant_all_repairs", clause, sentence)
            if (
                re.search(r"漏电|冒火花|有害气体|严重霉菌|楼板变形|污水倒灌|墙体剥落|管道污染", sentence)
                or re.search(r"危及|危害|重大隐患|安全隐患|不适宜居住", sentence)
                and re.search("安全|健康|居住", sentence)
            ) and re.search(
                r"(?:不得|不允许|无权|禁止).{0,10}(?:解除|退租|解约|搬离|撤离)"
                r"|(?:必须|仍须|继续|须)(?:居)?住至(?:租期届满|期满)",
                sentence,
            ):
                add("unsafe_housing", clause, sentence)
            if perspective == "landlord":
                if (
                    re.search(r"转租", sentence)
                    and re.search(r"无需|无须|不经|随意|自行|任意|自由", sentence)
                    and not _DENIED.search(sentence)
                ):
                    add("unrestricted_sublet", clause, sentence)
                if re.search("无条件续租|不得拒绝续租|自动无限续期", sentence):
                    add("automatic_renewal", clause, sentence)
    return list(results.values())
