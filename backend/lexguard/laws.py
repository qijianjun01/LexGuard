"""Read-only, local Civil Code lookup via the MCP SDK's memory transport."""

from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import ToolAnnotations

Domain = Literal[
    "acceptance",
    "payment",
    "liability",
    "ip",
    "rent",
    "deposit",
    "lease_liability",
    "housing",
    "privacy",
    "lease_term",
]
Keyword = Literal[
    "验收",
    "交付",
    "质量",
    "标准",
    "接受",
    "成果",
    "支付",
    "报酬",
    "违约",
    "责任",
    "损失",
    "违约金",
    "赔偿",
    "专利",
    "委托开发",
    "改进",
    "软件",
    "著作权",
    "技术成果",
    "约定",
    "住房",
    "城镇国有土地",
    "押金",
    "返还",
    "扣减",
]
_DOMAINS = {
    "acceptance",
    "payment",
    "liability",
    "ip",
    "rent",
    "deposit",
    "lease_liability",
    "housing",
    "privacy",
    "lease_term",
}
_FIELDS = {
    "id",
    "law",
    "article",
    "quote",
    "url",
    "version",
    "effective",
    "expires",
    "domain",
    "applicability",
    "kind",
}
# Separately maintained scope allowlist. Inclusion means relevant for review,
# not a finding that the provision necessarily governs a particular contract.
_APPLICABLE = {
    "civil-566": "liability",
    "software-11": "ip",
    "copyright-interpretation-12": "ip",
    "civil-780": "acceptance",
    "civil-781": "acceptance",
    "civil-845": "acceptance",
    "civil-852": "acceptance",
    "civil-882": "acceptance",
    "civil-579": "payment",
    "civil-782": "payment",
    "civil-846": "payment",
    "civil-577": "liability",
    "civil-584": "liability",
    "civil-585": "liability",
    "civil-859": "ip",
    "civil-875": "ip",
    "civil-876": "ip",
    "civil-885": "ip",
    "lease-civil-579": "rent",
    "civil-721": "rent",
    "civil-722": "rent",
    "lease-civil-585": "lease_liability",
    "lease-civil-566": "lease_liability",
    "civil-708": "housing",
    "civil-712": "housing",
    "civil-713": "housing",
    "civil-731": "housing",
    "civil-1033": "privacy",
    "civil-705": "lease_term",
    "civil-716": "lease_term",
    "civil-718": "lease_term",
    "civil-730": "lease_term",
    "civil-733": "lease_term",
    "civil-734": "lease_term",
    "housing-rental-2": "deposit",
    "housing-rental-10": "deposit",
}
_BASE = json.loads(Path(__file__).with_name("law_data.json").read_text(encoding="utf-8"))
UPDATES = Path(__file__).with_name("law_updates.json")
_RECORDS = list(_BASE)
if UPDATES.is_file():
    _RECORDS.extend(entry["record"] for entry in json.loads(UPDATES.read_text(encoding="utf8")))
_mcp = FastMCP("lexguard-local-laws")
_MCP_TIMEOUT_SECONDS = 5.0


def _today() -> date:
    return date.today()


def _current(record: dict) -> bool:
    try:
        start = date.fromisoformat(record["effective"])
        end = date.fromisoformat(record["expires"]) if record["expires"] is not None else None
        today = _today()
        return (
            start <= today
            and (end is None or today < end)
            and not any(
                r["id"] == record["id"] and start < date.fromisoformat(r["effective"]) <= today
                for r in _RECORDS
            )
        )
    except (TypeError, ValueError, KeyError):
        return False


def _citation(record: dict) -> dict:
    return {key: record[key] for key in _FIELDS}


def catalog(q, domain, contract_type, history, offset):
    needle = q.strip().casefold()
    software = {"acceptance", "payment", "liability", "ip"}
    matches = []
    for record in reversed(_RECORDS):
        area = record["domain"]
        if _APPLICABLE.get(record["id"]) != area or (domain and area != domain):
            continue
        if contract_type and (contract_type == "software") != (area in software):
            continue
        current = _current(record)
        if not current and not history:
            continue
        terms = [record[k] for k in ("law", "article", "quote", "version", "applicability")]
        if needle and needle not in " ".join(terms + record["keywords"]).casefold():
            continue
        matches.append(_citation(record) | {"current": current})
    return {
        "items": matches[offset : offset + 40],
        "next_offset": offset + 40 if len(matches) > offset + 40 else None,
    }


@_mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
def lookup_laws(domain: Domain, keyword: Keyword | None = None) -> list[dict]:
    """Search the local, fixed law corpus by approved domain and optional keyword."""
    if domain not in _DOMAINS:
        raise ValueError("Unsupported domain")
    return [
        _citation(record)
        for record in _RECORDS
        if record["domain"] == domain
        and _APPLICABLE.get(record["id"]) == domain
        and _current(record)
        and (keyword is None or keyword in record["keywords"])
    ]


async def _search_mcp(domain: str) -> list[dict]:
    async with asyncio.timeout(_MCP_TIMEOUT_SECONDS):
        return await _call_mcp(domain)


async def _call_mcp(domain: str) -> list[dict]:
    async with create_connected_server_and_client_session(_mcp) as session:
        result = await session.call_tool("lookup_laws", {"domain": domain})
        if result.isError:
            raise RuntimeError("Local law lookup failed")
        payload = result.structuredContent
        if isinstance(payload, dict) and isinstance(payload.get("result"), list):
            return payload["result"]
        # Some SDK versions encode each list element as its own text block.
        rows = []
        for item in result.content:
            if item.type != "text":
                raise RuntimeError("Unexpected MCP result")
            rows.append(json.loads(item.text))
        return rows


def search(domain: str) -> list[dict]:
    """Synchronously query the local MCP tool using a fixed domain only."""
    if not isinstance(domain, str) or domain not in _DOMAINS:
        raise ValueError("Unsupported domain")
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_search_mcp(domain))
    # A synchronous caller may itself be inside an ASGI event loop.
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(_search_mcp(domain))).result()


def verify(domain: str, citation: dict) -> bool:
    """Check exact source fields, effective dates and independently allowed domain."""
    if not isinstance(domain, str) or domain not in _DOMAINS or not isinstance(citation, dict):
        return False
    if set(citation) != _FIELDS or not isinstance(citation.get("id"), str):
        return False
    record = next((r for r in _RECORDS if r["id"] == citation["id"] and _current(r)), None)
    if record is None or _APPLICABLE.get(citation["id"]) != domain:
        return False
    return (
        record["domain"] == domain
        and _current(record)
        and record["kind"] in {"statutory", "default_rule"}
        and citation == _citation(record)
    )
