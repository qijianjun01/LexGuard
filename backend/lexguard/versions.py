"""Deterministic document version comparison for contract workspaces."""

from collections import defaultdict


def compare_documents(old: dict, new: dict) -> dict:
    """Compare clauses by their stable anchor and position.

    Anchors are the parser's human-readable locations. Duplicate anchors are
    matched in document order, which keeps table rows deterministic.
    """

    old_clauses = old.get("clauses", [])
    new_clauses = new.get("clauses", [])
    old_by_anchor = defaultdict(list)
    for index, clause in enumerate(old_clauses):
        old_by_anchor[clause.get("anchor", "")].append((index, clause))
    used_old = set()
    changes = []

    for new_index, current in enumerate(new_clauses):
        candidates = old_by_anchor.get(current.get("anchor", ""), [])
        previous = next((item for item in candidates if item[0] not in used_old), None)
        if previous is None:
            changes.append(_change("added", None, current))
            continue
        old_index, original = previous
        used_old.add(old_index)
        kind = "unchanged" if original.get("text", "") == current.get("text", "") else "changed"
        changes.append(_change(kind, original, current))

    for old_index, original in enumerate(old_clauses):
        if old_index not in used_old:
            changes.append(_change("removed", original, None))

    counts = {name: sum(change["kind"] == name for change in changes) for name in ("added", "removed", "changed", "unchanged")}
    return {"counts": counts, "changes": changes}


def _change(kind: str, old: dict | None, new: dict | None) -> dict:
    clause = new or old or {}
    return {
        "kind": kind,
        "anchor": clause.get("anchor", ""),
        "old": None if old is None else {"id": old.get("id", ""), "text": old.get("text", "")},
        "new": None if new is None else {"id": new.get("id", ""), "text": new.get("text", "")},
    }
