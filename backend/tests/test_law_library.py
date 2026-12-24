"""Law searches are local and publication never rewrites a historical quote."""

import json
from datetime import date

import pytest

from lexguard import laws


def test_law_search_is_authenticated_local_and_versioned(api, monkeypatch):
    assert api.get("/laws", headers={"Authorization": "Bearer invalid"}).status_code == 401
    assert api.get("/laws?offset=-1").status_code == 422
    first = api.get("/laws?domain=payment").json()["items"][0]
    assert first["current"] and first["quote"] and first["version"]
    assert api.get("/laws", params={"q": first["article"], "domain": "payment"}).json()["items"]
    assert api.get("/laws?contract_type=lease&domain=payment").json()["items"] == []
    record = next(r for r in laws._RECORDS if r["id"] == first["id"])
    replacement = record | {"effective": "2031-01-01", "version": "测试修订版", "quote": "合成修订引文"}
    monkeypatch.setattr(laws, "_RECORDS", [*laws._RECORDS, replacement])
    old = laws._citation(record)
    monkeypatch.setattr(laws, "_today", lambda: date(2030, 12, 31))
    assert laws.verify("payment", old)
    assert not laws.verify("payment", laws._citation(replacement))
    monkeypatch.setattr(laws, "_today", lambda: date(2031, 1, 1))
    assert not laws.verify("payment", old)
    assert laws.verify("payment", laws._citation(replacement))
    assert laws._citation(replacement) in laws.search("payment")
    history = api.get(
        "/laws", params={"q": first["article"], "domain": "payment", "history": True}
    ).json()["items"]
    assert sorted(r["current"] for r in history if r["id"] == first["id"]) == [False, True]
    assert not api.get("/laws", params={"q": "不存在的检索词"}).json()["items"]


def test_law_release_rejects_inexact_source_and_keeps_prior_file(tmp_path, monkeypatch):
    from tools import publish_laws

    dest = tmp_path / "law_updates.json"
    record = laws._RECORDS[0] | {
        "effective": "2031-01-01",
        "version": "测试修订版",
        "quote": "合成修订文本。",
    }
    monkeypatch.setattr(publish_laws, "official_text", lambda url: record["article"] + record["quote"])
    for bad in (
        {"quote": "不一致"},
        {"url": "https://example.test/"},
        {"domain": "payment"},
        {"effective": "2000-01-01"},
        {"expires": "2029-02-02"},
        {"id": "unknown"},
    ):
        with pytest.raises(ValueError):
            publish_laws.release([record | bad], "复核员", dest, publish=True)
    assert not dest.exists()
    publish_laws.release([record], "复核员", dest, publish=False)
    assert not dest.exists()
    publish_laws.release([record], "复核员", dest, publish=True)
    previous = dest.read_bytes()
    assert json.loads(previous)[0]["record"] == record
    with pytest.raises(ValueError):
        publish_laws.release([record], "复核员", dest, publish=True)
    assert dest.read_bytes() == previous


def test_release_does_not_remove_next_publishers_pending_file(tmp_path, monkeypatch):
    from tools import publish_laws

    dest = tmp_path / "law_updates.json"
    record = laws._RECORDS[0] | {"effective": "2031-01-01", "version": "修订版"}
    monkeypatch.setattr(publish_laws, "official_text", lambda url: record["article"] + record["quote"])
    replace = type(dest).replace

    def next_publisher(pending, target):
        replace(pending, target)
        pending.write_bytes(b"next release")

    monkeypatch.setattr(type(dest), "replace", next_publisher)
    publish_laws.release([record], "复核员", dest, publish=True)
    assert dest.with_suffix(".pending").read_bytes() == b"next release"
