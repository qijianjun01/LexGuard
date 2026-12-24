"""Compare stored contract clauses while preserving their original locations."""

import re
import unicodedata
from bisect import bisect_left
from collections import Counter, defaultdict, deque
from difflib import SequenceMatcher

# Only remove a leading section number. Amounts, dates and percentages remain
# part of the clause text used for comparison.
_NUMBER = re.compile(
    r"^\s*((?:第[一二三四五六七八九十百千万零〇两\d]+[条章节款项])|"
    r"(?:[（(](?:[一二三四五六七八九十百零〇两]+|\d{1,3})[）)])|"
    r"(?:\d{1,3}(?:\.\d{1,2}){1,4}(?:[、．]|\.(?!\d)|(?=\s))"
    r"(?!\s*(?:[万亿千百]?元|[%％‰年月日])))|"
    r"(?:[一二三四五六七八九十百零〇]+[、．.])|(?:\d{1,3}[、．.](?!\d)))\s*"
)


def _parts(text):
    text = unicodedata.normalize("NFC", text or "").strip()
    match = _NUMBER.match(text)
    if (
        match
        and match.group(1).startswith("第")
        and re.match(r"\s*(?:约定的|规定的|所述|所列|项下|规定之|约定之)", text[match.end() :])
    ):
        match = None
    number = match.group(1) if match else ""
    body = text[match.end() :] if match else text
    return number, re.sub(r"\s+", "", body)


def _grams(text):
    # Bound work on very long paragraphs, while retaining both ends.
    sample = text if len(text) <= 512 else text[:256] + text[-256:]
    return {sample[i : i + 3] for i in range(max(0, len(sample) - 2))}


def _similarity(a, b):
    if not a or not b:
        return 0
    if a == b:
        return 1
    a = a if len(a) <= 512 else a[:256] + a[-256:]
    b = b if len(b) <= 512 else b[:256] + b[-256:]
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def _stationary(pairs):
    """Indices in a longest increasing sequence of old positions."""
    tails, tail_indices, previous = [], [], []
    for index, old_index in enumerate(pairs):
        pos = bisect_left(tails, old_index)
        previous.append(tail_indices[pos - 1] if pos else -1)
        if pos == len(tails):
            tails.append(old_index)
            tail_indices.append(index)
        else:
            tails[pos], tail_indices[pos] = old_index, index
    result = set()
    cursor = tail_indices[-1] if tail_indices else -1
    while cursor != -1:
        result.add(pairs[cursor])
        cursor = previous[cursor]
    return result


def compare_documents(old: dict, new: dict) -> dict:
    """Match content first, then bounded similar candidates and remaining anchors.

    Movement is measured relative to other matched clauses, so insertion and
    deletion alone do not mark every subsequent paragraph as moved.
    """
    before, after = old.get("clauses", []), new.get("clauses", [])
    op = [_parts(c.get("text", "")) for c in before]
    np = [_parts(c.get("text", "")) for c in after]
    oc, nc = Counter(body for _, body in op), Counter(body for _, body in np)
    exact = defaultdict(deque)
    for i, (_, body) in enumerate(op):
        if body:
            exact[body].append(i)
    matches, used, uncertain = {}, set(), set()
    for j, (_, body) in enumerate(np):
        if body and exact[body]:
            i = exact[body].popleft()
            matches[j] = i
            used.add(i)
            if oc[body] > 1 or nc[body] > 1:
                uncertain.add(j)

    # Limit each posting list and the number of comparisons per paragraph.
    # Repeated boilerplate can otherwise produce quadratic matching costs.
    postings = defaultdict(list)
    anchors = defaultdict(deque)
    for i, clause in enumerate(before):
        if i in used:
            continue
        anchors[clause.get("anchor", "")].append(i)
        for gram in _grams(op[i][1]):
            if len(postings[gram]) < 32:
                postings[gram].append(i)
    candidate_pairs = []
    for j, clause in enumerate(after):
        if j in matches:
            continue
        votes = Counter(i for gram in _grams(np[j][1]) for i in postings.get(gram, ()) if i not in used)
        candidates = [i for i, _ in sorted(votes.items(), key=lambda item: (-item[1], item[0]))[:8]]
        ranked = sorted(
            ((_similarity(op[i][1], np[j][1]), i) for i in candidates),
            key=lambda item: (-item[0], item[1]),
        )
        for score, i in ranked:
            if score >= 0.65:
                candidate_pairs.append((score, i, j, ranked))

    # Reserve content matches before considering positions for rewritten clauses.
    for score, i, j, ranked in sorted(candidate_pairs, key=lambda item: (-item[0], item[1], item[2])):
        if i in used or j in matches:
            continue
        matches[j] = i
        used.add(i)
        if any(other != i and abs(score - other_score) < 0.08 for other_score, other in ranked):
            uncertain.add(j)

    for j, clause in enumerate(after):
        if j in matches or not clause.get("anchor"):
            continue
        same_anchor = anchors.get(clause["anchor"], deque())
        while same_anchor and same_anchor[0] in used:
            same_anchor.popleft()
        if same_anchor:
            i = same_anchor.popleft()
            matches[j] = i
            used.add(i)
            uncertain.add(j)

    old_order = [matches[j] for j in sorted(matches)]
    stationary = _stationary(old_order)
    changes = []
    for j, current in enumerate(after):
        if j not in matches:
            changes.append(_change("added", None, current, ambiguous=nc[np[j][1]] > 1))
            continue
        i = matches[j]
        original = before[i]
        kind = "unchanged" if op[i][1] == np[j][1] else "changed"
        renumbered = op[i][0] != np[j][0]
        changes.append(
            _change(
                kind,
                original,
                current,
                moved=i not in stationary,
                renumbered=renumbered,
                ambiguous=j in uncertain,
            )
        )
    for i, original in enumerate(before):
        if i not in used:
            body = op[i][1]
            changes.append(_change("removed", original, None, ambiguous=oc[body] > 1))
    counts = {
        name: sum(c["kind"] == name for c in changes)
        for name in ("added", "removed", "changed", "unchanged")
    }
    movement = {name: sum(c[name] for c in changes) for name in ("moved", "renumbered")}
    return {"counts": counts, "changes": changes, "movement_counts": movement}


def _change(kind, old, new, *, moved=False, renumbered=False, ambiguous=False):
    clause = new or old or {}

    def location(value):
        return None if value is None else {key: value.get(key, "") for key in ("id", "text", "anchor")}

    return {
        "kind": kind,
        "anchor": clause.get("anchor", ""),
        "old": location(old),
        "new": location(new),
        "moved": moved,
        "renumbered": renumbered,
        "ambiguous": ambiguous,
    }
