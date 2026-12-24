"""Compare stored findings using document alignment, never version-specific finding IDs."""

from collections import Counter, defaultdict

_LEVEL = {"low": 1, "medium": 2, "high": 3}
_KINDS = ("added", "resolved", "upgraded", "downgraded", "unchanged", "uncertain")


def _totals(items):
    if items is None:
        return None
    levels = Counter(item["severity"] for item in items)
    return {level: levels[level] for level in _LEVEL} | {"total": len(items)}


def _display(item):
    if item is None:
        return None
    return {
        field: item.get(field, "") for field in ("title", "domain", "risk_type", "anchor", "severity")
    }


def _aligned(changes, side):
    # Whole-document checks use an empty clause ID in every version.
    positions = {"": -1}
    for index, change in enumerate(changes):
        clause = change.get(side)
        if clause and clause.get("id") and not change.get("ambiguous"):
            positions[clause["id"]] = index
    return positions


def _groups(items, positions, field):
    groups = defaultdict(list)
    for i, item in items.items():
        position = positions.get(item.get("clause_id"))
        if position is None:
            continue
        value = item.get(field, "")
        if field == "rule":
            if value == "model":
                continue
        elif item.get("rule") not in (None, "", "model"):
            continue
        value = "".join(value.split())
        if value:
            groups[position, item["domain"], value].append(i)
    return groups


def _topic(item):
    return item["domain"], item.get("rule") or "model"


def compare_risks(changes, old_report, new_report, *, incomplete=False):
    """Use the selected direction. Missing snapshots and incomplete coverage are not clean bills."""
    before = (old_report or {}).get("findings")
    after = (new_report or {}).get("findings")
    counts = dict.fromkeys(_KINDS, 0)
    rows = []
    result = {
        "before": _totals(before),
        "after": _totals(after),
        "counts": counts,
        "changes": rows,
    }
    if before is None or after is None:
        return result | {
            "status": "unavailable",
            "notice": "所选版本中有审查未完成或缺少报告，暂不能判断风险变化。仍可核对条款差异。",
        }

    incomplete = incomplete or any(
        report.get("metrics", {}).get("errors") for report in (old_report, new_report)
    )
    positions = (_aligned(changes, "old"), _aligned(changes, "new"))
    old, new = dict(enumerate(before)), dict(enumerate(after))

    def record(kind, a, b):
        counts[kind] += 1
        if kind != "unchanged":
            rows.append({"kind": kind, "old": _display(a), "new": _display(b)})

    # Rules carry a specific stable code. For model results a generic 'model'
    # rule is never a match on its own. Require a unique quote or title on both sides.
    for field in ("rule", "evidence", "title"):
        left = _groups(old, positions[0], field)
        right = _groups(new, positions[1], field)
        for key, indices in left.items():
            matches = right.get(key, [])
            if len(indices) != 1 or len(matches) != 1:
                continue
            a, b = old.pop(indices[0]), new.pop(matches[0])
            delta = _LEVEL[b["severity"]] - _LEVEL[a["severity"]]
            if not delta:
                kind = "unchanged"
            elif not a.get("verified") or not b.get("verified"):
                kind = "uncertain"
            else:
                kind = "upgraded" if delta > 0 else "downgraded"
            record(kind, a, b)

    # A moved or rewritten risk with no unique clause mapping must not be
    # reported twice as both eliminated and newly introduced.
    unresolved = {_topic(x) for x in old.values()} & {_topic(x) for x in new.values()}
    # A rule and a model may describe the same issue differently. Do not
    # announce both a removal and an addition for a change of detector.
    detectors = defaultdict(set)
    for items, locations in ((old, positions[0]), (new, positions[1])):
        for item in items.values():
            key = locations.get(item.get("clause_id")), item["domain"]
            detectors[key].add(_topic(item)[1] == "model")
    edited = {i for i, change in enumerate(changes) if change["kind"] != "unchanged"}
    for items, locations, kind in ((old, positions[0], "resolved"), (new, positions[1], "added")):
        for item in items.values():
            position = locations.get(item.get("clause_id"))
            uncertain = (
                incomplete
                or not item.get("verified")
                or position is None
                or len(detectors[position, item["domain"]]) > 1
                or _topic(item) in unresolved
                or (not edited if position == -1 else position not in edited)
            )
            a, b = (item, None) if kind == "resolved" else (None, item)
            record("uncertain" if uncertain else kind, a, b)

    partial = bool(incomplete or counts["uncertain"])
    note = "“已消除”仅表示新版审查未检出该项，仍需人工核对原文。"
    if partial:
        note = "部分报告、依据或条款匹配不充分，无法确认的变化列为待核实。" + note
    return result | {"status": "partial" if partial else "complete", "notice": note}
