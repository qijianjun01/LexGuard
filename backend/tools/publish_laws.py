"""Validate a reviewed batch of replacement quotations and append to the release file.

Run from backend with python -m tools.publish_laws revisions.json --reviewed-by NAME.
A dry run does not change the release file. Add --publish to apply the reviewed batch.
"""

import argparse
import html
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from lexguard import laws
from tools.verify_sources import SOURCES


def official_text(url):
    result = httpx.get(url, timeout=30, follow_redirects=False)
    result.raise_for_status()
    text = html.unescape(re.sub(r"<[^>]+>", "", result.content.decode("utf-8")))
    return re.sub(r"\s+", "", text)


def release(records, reviewer, dest, *, publish):
    if not isinstance(records, list) or not records or not reviewer.strip():
        raise ValueError("需要非空修订清单和复核人")
    previous = dest.read_bytes() if dest.exists() else b"[]"
    entries = json.loads(previous)
    by_id = {r["id"]: r for r in laws._BASE}
    for entry in entries:
        by_id[entry["record"]["id"]] = entry["record"]
    texts = {}
    for r in records:
        if not isinstance(r, dict) or set(r) != laws._FIELDS | {"keywords"}:
            raise ValueError("法源字段不完整或多余")
        if any(not isinstance(r[k], str) or not r[k].strip() for k in laws._FIELDS - {"expires"}):
            raise ValueError("法源文本字段无效")
        old = by_id.get(r["id"])
        if not old or any(r[k] != old[k] for k in ("law", "article", "domain")):
            raise ValueError("需要单独核准新法条的适用范围")
        if r["url"] != SOURCES.get(r["law"]) or r["kind"] not in {"statutory", "default_rule"}:
            raise ValueError("法源地址或类型未核准")
        if not isinstance(r["keywords"], list) or not all(
            isinstance(k, str) and k.strip() for k in r["keywords"]
        ):
            raise ValueError("关键词格式不正确")
        start = date.fromisoformat(r["effective"])
        if start <= date.fromisoformat(old["effective"]) or r["version"] == old["version"]:
            raise ValueError("修订必须使用新版本和更晚的生效日期")
        if r["expires"] is not None and (
            not isinstance(r["expires"], str) or date.fromisoformat(r["expires"]) <= start
        ):
            raise ValueError("失效日须晚于生效日")
        url = r["url"]
        if url not in texts:
            texts[url] = official_text(url)
        if re.sub(r"\s+", "", r["article"] + r["quote"]) not in texts[url]:
            raise ValueError("条号和引文未通过官方原文核对")
        by_id[r["id"]] = r
        entries.append(
            {"reviewed_by": reviewer.strip(), "reviewed_at": datetime.now(UTC).isoformat(), "record": r}
        )
    if publish:
        pending = dest.with_suffix(".pending")
        stream = pending.open("x", encoding="utf8")
        try:
            with stream:
                json.dump(entries, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            if (dest.read_bytes() if dest.exists() else b"[]") != previous:
                raise ValueError("发布文件已变化，请重新核对")
            pending.replace(dest)
        except BaseException:
            pending.unlink(missing_ok=True)
            raise


def main():
    parser = argparse.ArgumentParser(description="人工核准后发布法源修订")
    parser.add_argument("file", type=Path)
    parser.add_argument("--reviewed-by", required=True)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    records = json.loads(args.file.read_text(encoding="utf8"))
    release(records, args.reviewed_by, laws.UPDATES, publish=args.publish)
    print("已写入新版本，重新部署后生效。" if args.publish else "校验通过，尚未发布。")


if __name__ == "__main__":
    main()
