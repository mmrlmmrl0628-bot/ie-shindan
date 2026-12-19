"""Yahoo!リアルタイム検索（#チケット協力）の HTML に埋め込まれた JSON からポストを取り出す。"""
from __future__ import annotations

import json
import re
import time

from .net import fetch, qs

QUERY = "#チケット協力"
RT_URL = "https://search.yahoo.co.jp/realtime/search"
NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def next_data(html: str) -> dict:
    m = NEXT_DATA_RE.search(html)
    if not m:
        raise ValueError("__NEXT_DATA__ が見つかりません")
    return json.loads(m.group(1))


def _clean_url(u: str) -> str:
    return re.sub(r"\?utm_[^#]*$", "", u or "")


def page(oldest_id: str | None = None):
    params = {"p": QUERY}
    if oldest_id:
        params["oldestTweetId"] = oldest_id
    _, html = fetch(qs(RT_URL, **params))
    pd = next_data(html)["props"]["pageProps"]["pageData"]
    entries = (pd.get("timeline") or {}).get("entry") or []
    posts = []
    for e in entries:
        if not e.get("id") or not e.get("displayText"):
            continue
        posts.append({
            "id": str(e["id"]),
            "text": e["displayText"],
            "createdAt": int(e.get("createdAt") or 0),
            "url": _clean_url(e.get("url") or f"https://x.com/i/status/{e['id']}"),
        })
    oldest = (pd.get("timelineSettings") or {}).get("oldestTweetId")
    return posts, oldest


def crawl(known_ids: set[str], since_epoch: int, max_pages: int = 150, sleep: float = 1.0, log=print):
    """新しい順にページをたどり、既知のポストに追いつくか since_epoch より古くなったら止める。"""
    got = {}
    oldest = None
    for i in range(max_pages):
        posts, nxt = page(oldest)
        if not posts:
            break
        new = [p for p in posts if p["id"] not in known_ids]
        for p in posts:
            got[p["id"]] = p
        last_t = min(p["createdAt"] for p in posts)
        log(f"  page {i + 1}: {len(posts)} posts ({len(new)} new), oldest {time.strftime('%m/%d %H:%M', time.gmtime(last_t + 9 * 3600))} JST")
        # 1ページ丸ごと既知になったら追いついた
        if not new and known_ids:
            break
        if last_t < since_epoch:
            break
        if not nxt or nxt == oldest:
            break
        oldest = nxt
        time.sleep(sleep)
    return list(got.values())
