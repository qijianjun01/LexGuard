"""Deterministic screening of masked software development contract clauses.

Matches are negotiation signals. Absence is assessed across the supplied
clauses and must be verified by a reviewer.
"""

import re

_TERMS = {
    "acceptance": re.compile(r"验收|复验|试运行|测试|交付标准|签收|会签|合格|确认通过"),
    "payment": re.compile(
        r"付款|支付|回款|结算|尾款|进度款|价款|款项|付清|付费|应付|拨款|付讫|项目款|余款|"
        r"服务费|首款|货款|冲抵|抵扣|扣留|扣减|收款|付至|付给"
    ),
    "liability": re.compile(
        r"违约|赔偿|赔付|损失|责任上限|责任限额|无限责任|无上限责任|承担全部责任|解除|终止"
    ),
    "ip": re.compile(
        r"知识产权|著作权|源代码|源码|著作财产权|版权|既有技术|背景技术|通用组件|"
        r"既有组件|底层框架|专利|软件交付|成果.{0,12}(?:归|转让|权利)|"
        r"所有权|(?:全部|所有|一切)权利|(?:工具|组件|代码|模块|技术|版本|开发成果|程序|平台)"
        r".{0,22}(?:归|权利|转让|让与|许可|取得|复用|使用权)|独占许可|排他许可"
    ),
}
_BRANCH = {"acceptance": "trade", "payment": "trade", "liability": "rights", "ip": "rights"}

# Each pattern matches a short phrase in a single sentence. The matched
# substring is returned verbatim so the caller can check it against masked text.
_RULES = (
    (
        "acceptance",
        "subjective_acceptance",
        "high",
        "验收标准由甲方主观决定",
        r"(?:以|由|须经|需经|取决于)甲方(?:的)?(?:主观)?(?:满意|认可|确认满意|主观判断)|"
        r"甲方(?:认为|认定)(?:不)?满意|甲方(?:有权|可)?(?:单方|自行|独自)决定(?:是否)?(?:通过)?验收",
        "双方应按本合同附件约定的功能清单和可验证的测试标准进行验收，甲方应书面列明未通过的具体事项。",
        "建议将验收标准写成可验证的清单，便于双方确认交付结果。",
        "主观认可可能导致验收结果和回款时间难以确定。",
    ),
    (
        "acceptance",
        "unlimited_acceptance",
        "high",
        "验收期限可能无上限",
        r"(?:甲方|委托方)(?:可|可以|有权)(?:无限期|随时|任意)(?:进行|推迟|延长)?(?:验收|复验)|"
        r"(?:验收|复验)(?:期限|次数|时间)(?:由甲方(?:自行)?决定|不作限制|不设上限|不限|不受限制)",
        "甲方应在收到交付物后十个工作日内完成验收，并一次性书面提出具体异议；逾期未提出异议的，视为该阶段验收通过。",
        "建议明确验收期限和逾期处理，避免项目长期悬而未决。",
        "没有明确期限可能使乙方长期等待验收。",
    ),
    (
        "payment",
        "payment_discretion",
        "high",
        "付款时间由甲方决定",
        r"(?:付款|支付|结算)(?:时间|期限|日期)?(?:由甲方(?:自行)?(?:决定|确定)|视甲方情况(?:而定)?|另行协商)|甲方(?:可|可以|有权)(?:自行|随时)?(?:决定|确定)(?:付款|支付)(?:时间|期限|日期)",
        "甲方应在对应阶段验收通过且收到乙方依法开具的发票后十个工作日内支付该阶段款项。",
        "建议约定明确的付款起算点和期限，方便双方安排现金流。",
        "付款期限不确定可能导致乙方回款延迟。",
    ),
    (
        "payment",
        "unilateral_setoff",
        "high",
        "甲方可单方抵扣大额价款",
        r"甲方(?:可|有权)(?:以[^。；]{0,20}为由)?(?:自行|单方|直接)?(?:将|用)?"
        r"(?:全部|所有|全额)(?:未付|应付)?(?:款项|价款|尾款|项目款|余款)(?:冲抵|抵扣|扣除|抵销)|"
        r"甲方(?:可|有权)(?:自行|单方|直接)?(?:冲抵|抵扣|扣除|扣留)(?:全部|所有)(?:未付|应付)?(?:款项|价款|尾款|项目款|余款)",
        "甲方仅可在双方书面确认或生效裁判确定的到期债权范围内抵扣价款，无争议部分应按约支付。",
        "请明确抵扣的依据、金额和程序，保证无争议款项正常支付。",
        "全额抵扣安排可能导致乙方已完成的工作不能获得相应对价。",
    ),
    (
        "payment",
        "third_party_payment",
        "high",
        "付款取决于第三方回款",
        r"(?:收到|取得|收齐)(?:第三方|业主|最终客户|客户|上游)(?:支付|拨付)?(?:的)?(?:全部|相应)?"
        r"(?:款项|付款|回款|项目款|价款)后[，,]?(?:甲方)?(?:才|方可|再|才予|方才|方)?(?:向乙方)?(?:付款|支付|结算)|"
        r"(?:向乙方)?(?:付款|款项|首款|尾款|进度款)(?:以|须以)(?:第三方|业主|最终客户|客户|上游)"
        r"(?:付款|回款|到账)(?:为|作为)(?:前提|条件)",
        "甲方对乙方的付款义务不以任何第三方付款为前提，甲方应在对应阶段验收通过且收到发票后十个工作日内付款。",
        "建议将乙方回款与甲方的第三方收款安排分开约定。",
        "第三方回款由乙方无法控制的因素决定。",
    ),
    (
        "liability",
        "unlimited_liability",
        "high",
        "乙方赔偿责任范围过宽",
        r"乙方(?:应|须|需|必须)?(?:承担|赔偿)(?:甲方的)?(?:全部|一切|所有)"
        r"(?:(?:直接和间接|直接及间接|间接|经济)?损失|责任)|乙方(?:承担|赔偿)无(?:限|上限)责任|"
        r"乙方(?:的)?(?:累计)?(?:赔偿|违约|赔付)(?:责任|金额|总额)?(?:不设|无|没有|不受)(?:任何)?(?:上限|限额|限制)",
        "除法律规定不得限制的责任外，乙方仅对其违约直接造成且经证明的实际损失承担赔偿责任，累计赔偿责任以本合同已支付的服务费用为限。",
        "建议明确可赔偿损失范围和责任上限，同时保留依法不得限制的责任。",
        "无限或过宽的赔偿范围可能使乙方承担不可控损失。",
    ),
    (
        "liability",
        "penalty_adjustment",
        "medium",
        "违约金调整权受限，需核对适用条件",
        r"违约金[^。；]{0,32}(?:不得|无权|放弃)[^。；]{0,12}(?:调减|调整|减少|降低)|"
        r"(?:乙方|双方|违约方)(?:不得|无权|放弃)[^。；]{0,12}(?:调减|调整|减少|降低)违约金",
        "双方按约承担违约责任，保留在符合法定条件时请求人民法院或者仲裁机构调整违约金的权利。",
        "建议保留双方在符合条件时申请调整违约金的途径。",
        "条款限制请求调整违约金的途径，需结合实际损失、约定金额和争议解决方式复核。",
    ),
    (
        "liability",
        "unilateral_termination",
        "high",
        "甲方可单方解除合同",
        r"仅(?:有)?甲方(?:有权|可以)(?:随时|单方)?(?:解除|终止)|甲方(?:有权|可以)(?:随时|无条件|任意)(?:解除|终止)",
        "任何一方严重违约且在收到书面通知后十五个工作日内未改正的，守约方有权解除合同；解除时双方应结算已完成的工作及已发生的合理费用。",
        "建议约定双方适用的解除条件和已完成工作的结算方式。",
        "单方解除可能造成已投入成本无法收回。",
    ),
    (
        "ip",
        "unconditional_ip_transfer",
        "high",
        "成果权利转移条件不明确",
        r"(?:成果|软件|知识产权|著作权|著作财产权)(?:的)?(?:全部)?(?:自交付时起|交付后即|交付即|一经交付即|无条件)"
        r"(?:归|转归|转让给)甲方|乙方(?:须|应)?无偿(?:转让|移交)(?:全部)?(?:知识产权|著作权)|"
        r"(?:既有技术|背景技术|通用组件|既有组件|底层框架)(?:及通用组件)?(?:的知识产权)?"
        r"(?:也|均|全部|一并|无偿|均无偿)?(?:归|转归|转让给)甲方|"
        r"甲方(?:即|同时|一并|自动)?(?:取得|享有|独占)乙方[^，。；]{0,20}"
        r"(?:既有|已有|原有|历史版本|通用|底层|工具)[^，。；]{0,14}(?:全部|一切|所有)权利",
        "本项目定制成果中可转让的著作财产权在甲方付清对应阶段全部款项后转移给甲方；乙方既有技术、通用组件及其改进仍归乙方所有，甲方在使用成果所必需的范围内享有使用许可。",
        "建议明确权利转移与付款的关系，并保留乙方既有技术的权利。",
        "交付即转移或无偿转让可能削弱乙方的回款保障。",
    ),
)
_COMPILED = tuple(
    (domain, name, level, title, re.compile(pattern), suggestion, message, reason)
    for domain, name, level, title, pattern, suggestion, message, reason in _RULES
)
_SENTENCE = re.compile(r"[^。；;\n]+")
_NEGATED = re.compile(
    r"(?:不得|不能|不可|无权|不应|不许|禁止|并非|不代表|不以|不允许|不享有|不承担|不适用|不因)[^，。；;\n]{0,12}$"
)
_REFERENCE = re.compile(r"第\s*([一二三四五六七八九十百零〇\d]+)\s*条")
_DIGITS = str.maketrans("〇零一二三四五六七八九", "00123456789")
_DEFINITION = re.compile(r"定义|是指|本合同所称|以下简称")


def _article(number):
    number = number.translate(_DIGITS)
    if "十" in number and "百" not in number:
        tens, _, units = number.partition("十")
        return (tens or "1") + (units or "0")
    return number


def _references(text):
    return {_article(n) for n in _REFERENCE.findall(text)}


def _domains(text: str) -> set[str]:
    return {domain for domain, pattern in _TERMS.items() if pattern.search(text)}


# Check the actual allocation of risk. An absent negotiating detail is not
# evidence of a critical loss, even when the model assigns high severity.
_MATERIAL = {
    "acceptance": re.compile(
        r"主观|满意|单方|单独决定|自行决定|任意|无限|无期限|不限|不设|不受限制|"
        r"仅凭|唯[一有]|一人裁定|最终决定|全权|直至甲方|直至其同意|反复修改|无次数限制|"
        r"不视为|不得视为|随时拒绝|拒不验收|由甲方.{0,5}(?:决定|认定)|唯一标准|"
        r"(?:无须|无需|不必|不作|不予|不受|没有).{0,10}(?:时限|期限|时间限制)|"
        r"不得要求|有权推迟|不受限|无限次|不作承诺|自行裁量|最终解释权"
    ),
    "payment": re.compile(
        r"第三方|最终客户|上游|业主|总包|客户回款|客户付款|拨款到位|资金到位|审批通过后方|"
        r"不负付款|不负支付|暂停支付|暂缓支付|拒付|免付|永久|放弃追索|不再支付|无需付款|"
        r"无限|无期限|自行决定|任意|单方|有权拒付|拒绝支付|无需支付|不予支付|不予结算|"
        r"不承担付款|扣留|扣除全部|不设.{0,5}(?:期限|上限)|视甲方|由甲方.{0,4}(?:决定|确定)|"
        r"冲抵|抵扣|抵销|扣减|不再结算|顺延至|回款后|尚未结算|永久免除|自行安排"
    ),
    "liability": re.compile(
        r"无限|无上限|没有上限|不设|不受限制|不封顶|间接损失|可得利益|一切损失|全部损失|所有损失|"
        r"预期利润|全部赔偿|一切责任|任何损失|不限额|无需.{0,5}(?:理由|补偿|结算)|"
        r"全部责任|无条件|无理由|单方|随时|任意|不予结算|不予补偿|免除.{0,6}责任|"
        r"退还全部|全额退|立即解除|任一违约|任何违约|概不负责|一律不予|"
        r"违约金.{0,16}(?:每日|每天|按日|倍|全额)|(?:每日|每天|按日|倍|全额).{0,16}违约金"
    ),
    "ip": re.compile(
        r"无偿|无条件|不论|无论|未付|付款前|付清前|不以付款|自.{0,8}(?:完成|形成|签订|交付)|"
        r"甲方.{0,6}(?:独占|取得|享有).{0,22}(?:原有|既有|通用|背景|项目启动前)|"
        r"(?:交付|完成|形成|签约|签署).{0,9}(?:即|自动|归甲方|取得|享有)|"
        r"(?:全部|所有|一切)权利|不得.{0,6}(?:使用|复用|再用|向其他)|不影响取得|"
        r"(?:既有|背景|通用|原有|底层|已有|预先)[^，。；]{0,24}(?:归甲方|让与|转让|转归|甲方所有|独占)"
    ),
}
_CAP = re.compile(
    r"(?:累计|总额|合计|赔偿|责任)[^。；]{0,22}(?:为(?:上限|限额|限)|不超过|不得超过|最高为|封顶)"
)
_SETTLED = re.compile(
    r"(?:应|须|仍需|按实|据实|足额)(?:当)?(?:支付|结算|补偿).{0,15}(?:完成|投入|费用|成本)"
)
_SAFE_PAYMENT = re.compile(
    r"不以.{0,15}(?:回款|付款|支付|到账)|(?:不论|无论|不受).{0,15}(?:回款|付款|支付|到账)|"
    r"(?:最迟|至迟|不晚于).{0,25}(?:支付|付款|结清)|(?:不得|无权).{0,8}(?:拒付|扣留|拖延)"
)


def _protected(domain, quote, text):
    if domain == "liability":
        if re.search("解除|终止", quote):
            return bool(_SETTLED.search(text))
        for part in re.split("[，。；]", text):
            if _CAP.search(part) and not re.search(
                "甲方(?:的)?(?:累计|赔偿|责任|违约)|不受.{0,8}限制|不以.{0,18}为限|除外|不适用", part
            ):
                return True
    if domain == "payment":
        return bool(_SAFE_PAYMENT.search(text))
    if domain == "acceptance":
        return bool(re.search(r"逾期[^。；]{0,15}(?<!不)(?<!不得)视为(?:验收)?通过", text))
    return False


def severity(row, text):
    """Calibrate the proposed level against the sentence bearing the evidence."""
    level = row.get("severity", "medium")
    if level != "high":
        return level
    domain, quote = row["domain"], row["evidence"]
    pos = text.find(quote)
    if pos < 0 or not quote.strip():
        return "medium"
    start = text.rfind("。", 0, pos) + 1
    end = text.find("。", pos + len(quote) - 1)
    sentence = text[start : end if end >= 0 else None]
    if row["rule"] == "model" and not _MATERIAL[domain].search(sentence):
        return "medium"
    if _protected(domain, quote, sentence) or (domain == "payment" and "另行协商" in quote):
        return "medium"
    return "high"


def apply_limits(item, text, clauses):
    """Apply a protection elsewhere only if it specifically governs this obligation."""
    item["severity"] = severity(item, text)
    if item["severity"] != "high":
        return
    heading = _REFERENCE.match(text.lstrip())
    if not heading:
        return
    number = _article(heading[1])
    for c in clauses:
        if c["id"] == item["clause_id"]:
            continue
        for sentence in re.split("[。；]", c["masked"]):
            if number not in _references(sentence) or re.search("除外|不适用|不受限制", sentence):
                continue
            if _protected(item["domain"], item["evidence"], sentence):
                item["related_clause_ids"] = [c["id"]]
                item["severity"] = "medium"
                return


def _item(domain, clause_id, rule, severity, title, evidence, suggestion, message, reason):
    return dict(
        domain=domain,
        clause_id=clause_id,
        rule=rule,
        severity=severity,
        title=title,
        evidence=evidence,
        suggestion=suggestion,
        message=message,
        reason=reason,
    )


def scan(clauses: list[dict]) -> list[dict]:
    """Return rule hits and missing domain signals from masked text only."""
    if not clauses:
        return []
    found = set()
    results = []
    seen = set()
    for clause in clauses:
        text = clause["masked"]
        found.update(_domains(text))
        for sentence in _SENTENCE.finditer(text):
            part = sentence.group()
            for domain, name, level, title, pattern, suggestion, message, reason in _COMPILED:
                key = (clause["id"], name)
                if key in seen:
                    continue
                for match in pattern.finditer(part):
                    # Negation and exceptions require human interpretation. Avoid
                    # flagging an explicitly prohibited action as a granted right.
                    prefix = part[max(0, match.start() - 16) : match.start()]
                    if _NEGATED.search(prefix):
                        continue
                    if re.match(
                        r"(?:合同)?(?:的)?(?:条款|约定|规定)?(?:不适用|无效|已废止)", part[match.end() :]
                    ):
                        continue
                    if domain == "acceptance" and not _TERMS[domain].search(text):
                        continue
                    if name == "unilateral_setoff" and re.search("乙方.{0,6}(?:同意|确认)", part):
                        continue
                    if (
                        name == "unconditional_ip_transfer"
                        and re.search(r"(?:付清|付讫|结清|全额支付).{0,18}$", part[: match.start()])
                        and "既有" not in match.group()
                    ):
                        continue
                    seen.add(key)
                    item = _item(
                        domain,
                        clause["id"],
                        name,
                        level,
                        title,
                        match.group(),
                        suggestion,
                        message,
                        reason,
                    )
                    apply_limits(item, text, clauses)
                    results.append(item)
                    break
    for domain in _TERMS:
        if domain not in found:
            label = {"acceptance": "验收", "payment": "付款", "liability": "违约责任", "ip": "知识产权"}[
                domain
            ]
            results.append(
                _item(
                    domain,
                    "",
                    "missing_" + domain,
                    "medium",
                    "未识别到" + label + "约定",
                    "",
                    f"双方应另行书面明确本项目的{label}安排、适用条件及处理期限。",
                    f"建议补充或提供{label}相关约定，便于双方核实。",
                    f"已解析条款中未发现{label}关键词，需核对附件及交叉引用。",
                )
            )
    return results


def routes(clauses: list[dict]) -> dict[str, list[str]]:
    """Route each clause to relevant branches, with trade as the fallback."""
    result = {}
    for clause in clauses:
        branches = {_BRANCH[domain] for domain in _domains(clause["masked"])}
        for branch in ("trade", "rights"):
            if branch in branches or (not branches and branch == "trade"):
                ids = result.setdefault(branch, [])
                if clause["id"] not in ids:
                    ids.append(clause["id"])
    return result


def context(clauses: list[dict], clause_id: str) -> list[dict]:
    """Return the target and up to seven related masked clauses."""
    target = next((c for c in clauses if c["id"] == clause_id), None)
    if target is None:
        return []
    target_index = clauses.index(target)
    text = target["masked"]
    references = _references(text)
    heading = _REFERENCE.match(text.lstrip())
    number = _article(heading[1]) if heading else None
    domains = _domains(text)
    ranked = []
    for index, clause in enumerate(clauses):
        if clause["id"] == clause_id:
            continue
        content = clause["masked"]
        other = _REFERENCE.match(content.lstrip())
        direct = other is not None and _article(other[1]) in references
        reverse = number is not None and number in _references(content)
        definition = bool(_DEFINITION.search(content))
        other_domains = _domains(content)
        related = bool(domains.intersection(other_domains))
        linked = any(
            domains & pair and other_domains & pair
            for pair in ({"acceptance", "payment"}, {"payment", "ip"}, {"payment", "liability"})
        )
        if direct or reverse or definition or related or linked:
            priority = 0 if direct or reverse else 1 if definition else 2 if related else 3
            ranked.append((priority, abs(index - target_index), index, clause))
    ranked.sort(key=lambda item: (item[0], item[1]))
    selected = [target] + [item[3] for item in ranked[:7]]
    return [{"id": c["id"], "masked": c["masked"][:1200]} for c in selected]
