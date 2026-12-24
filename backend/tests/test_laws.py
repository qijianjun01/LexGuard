import asyncio
from datetime import date

import pytest

from lexguard import laws
from lexguard.laws import search, verify


@pytest.mark.parametrize("domain", ["acceptance", "payment", "liability", "ip"])
def test_search_and_verify(domain):
    citations = search(domain)
    assert citations
    assert all(c["domain"] == domain and verify(domain, c) for c in citations)
    assert len({c["id"] for c in citations}) == len(citations)


def test_rejects_tampering_and_cross_domain():
    citation = search("payment")[0]
    for field in (
        "id",
        "law",
        "article",
        "quote",
        "url",
        "version",
        "effective",
        "expires",
        "domain",
        "kind",
        "applicability",
    ):
        altered = {**citation, field: "tampered"}
        assert not verify("payment", altered), field
    assert not verify("ip", citation)
    assert not verify("payment", {**citation, "unexpected": "value"})
    assert not verify("payment", {})
    assert not verify("payment", None)


@pytest.mark.parametrize("domain", ["", "unknown", "payment\nsecret", None])
def test_invalid_domain_never_searches(domain):
    with pytest.raises(ValueError):
        search(domain)
    assert not verify(domain, {})


def test_sync_api_inside_running_loop():
    async def run():
        assert verify("ip", search("ip")[0])

    asyncio.run(run())


def test_effective_dates_and_applicability(monkeypatch):
    citation = search("payment")[0]
    monkeypatch.setattr(laws, "_today", lambda: date(2020, 12, 31))
    assert not verify("payment", citation)
    monkeypatch.setattr(laws, "_today", lambda: date(2021, 1, 1))
    assert verify("payment", citation)
    monkeypatch.setitem(laws._APPLICABLE, citation["id"], "ip")
    assert not verify("payment", citation)


def test_software_copyright_sources():
    citations = search("ip")
    assert [c["id"] for c in citations[:2]] == ["software-11", "copyright-interpretation-12"]
    assert all(verify("ip", c) for c in citations[:2])
    assert not verify("payment", citations[0])


def test_mcp_timeout(monkeypatch):
    async def stalled(domain):
        await asyncio.sleep(10)

    monkeypatch.setattr(laws, "_call_mcp", stalled)
    monkeypatch.setattr(laws, "_MCP_TIMEOUT_SECONDS", 0.01)
    with pytest.raises(TimeoutError):
        search("ip")
