"""Check local quotations against public official texts.

Run from backend with python tools/verify_sources.py. Only fixed public URLs
are requested. A successful text match does not establish case applicability.
"""

import html
import json
import re
from pathlib import Path

import httpx

URL = "https://www.court.gov.cn/zixun/xiangqing/233181.html"
SOURCES = {
    "中华人民共和国民法典": URL,
    "计算机软件保护条例": "https://xzfg.moj.gov.cn/front/law/detail?LawID=914",
    "最高人民法院关于审理著作权民事纠纷案件适用法律若干问题的解释": "https://www.court.gov.cn/zixun/xiangqing/282671.html",
    "住房租赁条例": "https://xzfg.moj.gov.cn/front/law/detail?LawID=1774",
}
DATA = Path(__file__).resolve().parents[1] / "lexguard" / "law_data.json"


def main() -> int:
    records = json.loads(DATA.read_text(encoding="utf-8"))
    texts = {}
    for url in set(SOURCES.values()):
        response = httpx.get(url, timeout=30, follow_redirects=False)
        response.raise_for_status()
        text = response.content.decode("utf-8")
        text = html.unescape(re.sub(r"<[^>]+>", "", text))
        texts[url] = re.sub(r"\s+", "", text)
    failures = []
    for record in records:
        url = SOURCES.get(record["law"])
        if not url or record["url"] != url:
            failures.append(record["id"])
            continue
        if record["article"] + record["quote"] not in texts[url]:
            failures.append(record["id"])
    if failures:
        print("Source mismatch:", ", ".join(failures))
        return 1
    print(f"Matched {len(records)} quotations against {len(texts)} official sources")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
