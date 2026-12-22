"""Integrity checks for the sealed independent evaluation set."""

import hashlib
import json
from pathlib import Path

import pytest

from eval import run
from eval.cases import cases

DATA = Path(__file__).resolve().parents[1] / "eval"


def require(condition, message):
    if not condition:
        pytest.fail(message, pytrace=False)


@pytest.mark.parametrize(
    ("split", "size", "digest_expected"),
    [
        ("independent", 15, "e82b92b2df2fd13f61b42fc0a70ff2d0c2f898db1572ab701020ccf56b01cc3e"),
        ("validation", 22, "da788a71b1d3755d2a306991623b96a47b2d0e89969a0b7cde3a2d00d8040f39"),
    ],
)
def test_independent_integrity(split, size, digest_expected):
    raw = (DATA / (split + ".json")).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == digest_expected, "sealed dataset digest changed")
    rows = json.loads(raw.decode("utf-8-sig"))
    require(isinstance(rows, list) and bool(rows), "invalid dataset shape")
    require(len(rows) == size, "independent case count changed")
    require(len({r["id"] for r in rows}) == len(rows), "duplicate case IDs")
    fingerprints = set()
    domains = {"acceptance", "payment", "liability", "ip"}
    for row in rows:
        paragraphs = row["paragraphs"]
        require(
            bool(paragraphs) and all(isinstance(p, str) and p.strip() for p in paragraphs),
            "invalid paragraph structure",
        )
        digest = hashlib.sha256("\n".join(paragraphs).encode()).hexdigest()
        require(row["fingerprint"] == digest, "invalid case fingerprint")
        fingerprints.add(digest)
        for label in row["labels"]:
            require(
                label["domain"] in domains
                and type(label["position"]) is int
                and 0 <= label["position"] <= len(paragraphs)
                and label["severity"] in {"high", "medium", "low"}
                and bool(label["basis"]),
                "invalid label structure",
            )
    require(len(fingerprints) == len(rows), "duplicate independent contracts")
    require(
        not fingerprints.intersection(r["fingerprint"] for r in cases("all")),
        "independent contract overlaps existing sets",
    )
    if split == "validation":
        require(
            not fingerprints.intersection(r["fingerprint"] for r in run.load_split("independent")),
            "second independent sample overlaps first sample",
        )


def test_split_loader_preserves_legacy_and_requires_model_permission():
    require(len(run.load_split("dev")) == len(cases("dev")), "dev split changed")
    require(len(run.load_split("holdout")) == len(cases("holdout")), "holdout split changed")
    require(len(run.load_split("all")) == len(cases("all")), "all split changed")
    require(bool(run.load_split("independent")), "independent split unavailable")


def test_model_requires_explicit_permission(monkeypatch):
    monkeypatch.setattr(
        "sys.argv",
        ["eval.run", "--split", "independent", "--mode", "dual", "--api-url", "https://127.0.0.1:8443"],
    )
    with pytest.raises(SystemExit) as exc:
        run.main()
    require(exc.value.code == 2, "model mode should require permission")
