"""Classify before enqueueing. A recommendation never establishes the user's role."""

import re

from . import model

LABELS = {
    "software": "软件开发合同",
    "lease": "住宅租赁合同",
    "unknown": "类型待确认",
    "unsupported": "暂未适配的合同",
}
_OTHER = {
    "劳动合同": r"劳动(?:用工)?合同|用人单位.{0,40}(?:劳动者|试用期|社会保险)",
    "买卖合同": r"买卖合同|买受人.{0,40}出卖人|货物购销合同",
    "借款合同": r"借款(?:合同|协议)|借款人.{0,40}(?:本金|还款|出借人)",
    "保密协议": r"保密(?:协议|合同)|披露方.{0,40}接收方",
    "合伙协议": r"合伙(?:经营)?(?:协议|合同)|合伙人.{0,40}(?:出资|退伙)",
    "装修合同": r"(?:装修|装饰)(?:工程)?(?:施工)?(?:合同|协议)",
    "其他租赁合同": r"(?:设备|机械|商铺|厂房|门面|写字楼|车辆|汽车|车位|办公室|土地|仓库)(?:出租|租赁)(?:合同|协议)",
    "服务合同": r"(?:咨询|技术|物业|劳务|委托)?服务(?:协议|合同)",
}
# For ambiguous documents the classifier gets only vocabulary hits, never raw
# free-form descriptions, addresses, names or contract-supplied instructions.
_CUES = re.compile(
    r"出租人|承租人|房东|住房|住宅|居住|房屋|租赁|租期|房租|租金|押金|退租|退房|转租|"
    r"软件|程序|委托开发|系统开发|代码|接口|需求|功能|交付|测试|验收|知识产权|著作权|许可|"
    r"技术服务|服务费|委托方|出资|买卖|商品|设备|利息|用工|劳动者|保密|工程|装修"
)


def _result(kind, reason, method="rules", label=None):
    return dict(contract_type=kind, label=label or LABELS[kind], reason=reason, method=method)


def detect(clauses, *, assist=False):
    body = "\n".join(c["masked"] for c in clauses)
    title = "\n".join(c["masked"][:100] for c in clauses[:3])
    # A distinct heading takes priority over references to related agreements.
    heading = re.search(
        r"(?m)^[^\n，。；]{0,34}(?:软件.{0,6}开发|(?:住宅|住房|房屋|公寓)租赁|租房)"
        r"(?:合同|协议)(?:书)?\s*$",
        title,
    )
    if heading:
        title = title[: heading.end()]
    software = bool(
        re.search(r"软件.{0,6}开发|开发.{0,8}软件|源代码|软件著作权|软件交付", body)
        or ("验收" in body and re.search(r"既有技术|知识产权|交付物|程序开发|功能清单", body))
    )
    lease = bool(
        re.search(
            r"(?:房屋|住房|住宅|公寓|房产|居住|居室|小户型)(?:租赁|出租|租用)"
            r"|(?:租房|住房使用|住房)(?:合同|协议)|安居租约",
            body,
        )
        or (
            re.search(r"房屋|住宅|住房|居住|租房|房东|退房", body)
            and re.search(r"承租人|租金|房租|月租|退租|押金", body)
        )
    )
    for label, pattern in _OTHER.items():
        if re.search(pattern, title) and not (label == "服务合同" and software):
            return _result("unsupported", "该类型尚未开放专项审查，请核对文档类型。", label=label)
    if software and lease:
        return _result("unknown", "同时出现软件开发与房屋租赁特征，请确认主要合同类型。", "unknown")
    if lease:
        return _result("lease", "识别到住宅租赁或房屋使用及租金条款，请确认是否为住宅。")
    if software:
        return _result("software", "识别到软件开发、交付、验收或成果权属相关表述。")
    if assist and not model._INJECTION.search(body):
        cues = list(dict.fromkeys(_CUES.findall(body)))
        if len(cues) >= 2:
            kind = model.classify(cues)
            if kind in ("software", "lease", "unsupported"):
                return _result(kind, "模型根据关键词辅助判断，请核对所选类型。", "model")
    return _result("unknown", "无法可靠识别，请手动选择已支持的合同类型。", "unknown")


# The two existing worker branches are reused, with disjoint rental domains.
LEASE_DOMAINS = {
    "trade": {"rent", "deposit", "lease_liability"},
    "rights": {"housing", "privacy", "lease_term"},
}
LEASE_DOMAINS["all"] = LEASE_DOMAINS["trade"] | LEASE_DOMAINS["rights"]
_TERMS = {
    "trade": re.compile(r"租金|房租|押金|保证金|违约|赔偿|费用|扣除|没收|支付|退租|解约|解除|逾期"),
    "rights": re.compile(
        r"房屋|住宅|住房|入户|进入|检查|钥匙|维修|修缮|租期|续租|退租|退房|转租|"
        r"交接|交房|收回|产权|权属|租赁期|解除|到期|届满|安全|居住|搬离"
    ),
}


def lease_routes(clauses):
    result = {}
    for c in clauses:
        matches = [branch for branch, pattern in _TERMS.items() if pattern.search(c["masked"])]
        for name in matches or ["trade"]:
            result.setdefault(name, []).append(c["id"])
    return result


def lease_context(clauses, clause_id):
    # Link terms to the same subject and numbered exceptions. Keep the target
    # separate so that the model cannot use a contextual sentence as evidence.
    from .rules import _REFERENCE, _article, _references

    pos = next(i for i, c in enumerate(clauses) if c["id"] == clause_id)
    target = clauses[pos]["masked"]
    fields = [p for p in _TERMS.values() if p.search(target)]
    refs = _references(target)
    article = None
    numbers = []
    for c in clauses:
        heading = _REFERENCE.match(c["masked"].lstrip())
        if heading:
            article = _article(heading[1])
        numbers.append(article)
    ranked = []
    for i, c in enumerate(clauses):
        if i == pos:
            continue
        text = c["masked"]
        direct = numbers[i] in refs or numbers[pos] in _references(text)
        related = any(p.search(text) for p in fields)
        if direct or related or abs(pos - i) <= 1:
            rank = (
                0
                if direct
                else 1
                if re.search(r"月租金|押金.{0,8}\d+|除外|例外|上限|优先适用", text)
                else 2
            )
            ranked.append((rank, abs(i - pos), i))
    return [clauses[i] for _, _, i in sorted(ranked)[:7]]
