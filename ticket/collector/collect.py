"""収集の実行: Yahoo!リアルタイム検索 → 投稿保存（1週間・ID重複排除）→ グループ化 → 受付情報 → groups.json

  python -m collector.collect               # 収集して更新（GitHub Actions が毎日 9:00 / 18:00 JST に実行）
  python -m collector.collect --no-fetch    # 収集せず、保存済み投稿から作り直す
  python -m collector.collect --no-lookup   # 受付情報の機械検索をしない（キャッシュとAI調査済み情報は使う）
"""
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from . import store
from .build import MIN_COUNT, assemble, match_info, prune
from .lookup import lookup_group, parse_md, period_bounds

WEEK = 7 * 86400
FOUND_TTL = 3 * 86400       # 見つかった受付情報は3日間使い回す（期間が更新されるため定期的に再確認）
NOTFOUND_TTL = 6 * 3600     # 見つからなかった結果は長く覚えない（次回更新で別クエリ再試行）
EVENT_INFO_DAYS = 90
SEEN_DAYS = 90


def log(*a):
    print(*a, flush=True)


def run(fetch: bool = True, lookup: bool = True, now: float | None = None):
    now = now or time.time()
    posts = {p["id"]: p for p in store.load(store.POSTS, [])}
    meta = store.load(store.META, {})
    seen = store.load(store.SEEN, {})
    ai = store.load(store.EVENT_INFO, {})
    cache = store.load(store.LOOKUP, {})
    errors = []
    fetched = 0

    if fetch:
        from .yahoo import crawl
        log("収集: Yahoo!リアルタイム検索 #チケット協力")
        try:
            got = crawl(set(posts), since_epoch=int(now - WEEK))
            for p in got:
                if p["id"] not in posts:
                    fetched += 1
                posts[p["id"]] = p
            meta["lastFetchAt"] = int(now)
            meta["lastFetchOk"] = True
        except Exception as e:  # noqa: BLE001
            errors.append(f"fetch: {e}")
            meta["lastFetchOk"] = False
            log("  収集に失敗:", e)
        log(f"  新規 {fetched} 件")

    # 1週間より古い投稿は削除
    posts = {k: p for k, p in posts.items() if p["createdAt"] >= now - WEEK}
    plist = sorted(posts.values(), key=lambda p: -p["createdAt"])

    groups, seen = assemble(plist, seen, now)
    seen = {k: v for k, v in seen.items() if v >= now - SEEN_DAYS * 86400}
    # 新着用: 4件に届いた時刻は一度記録したら後から遅くしない（古い投稿が1週間で消えても変わらない）
    reached = store.load(store.REACHED, {})
    for g in groups:
        if not g.get("reachedAt"):
            continue
        keys = set(g["members"]) | {g["key"]}
        known = [reached[k] for k in keys if k in reached]
        t = min(known + [g["reachedAt"]])
        g["reachedAt"] = t
        for k in keys:
            reached[k] = t
    reached = {k: v for k, v in reached.items() if v >= now - SEEN_DAYS * 86400}
    ai = prune(ai, "savedAt", EVENT_INFO_DAYS, now)

    # 受付情報: AI調査済み > 機械検索（キャッシュ or 今回検索）
    shown = [g for g in groups if g["count"] >= MIN_COUNT]
    todo = []
    for g in shown:
        k, info = match_info(g, ai)
        if info:
            g["info"] = _ai_info(info, now)
            continue
        c = cache.get(g["key"])
        if c and c.get("status") == "found" and now - c["checkedAt"] < FOUND_TTL:
            g["info"] = _auto_info(c, now)
            continue
        if c and c.get("status") == "none" and now - c["checkedAt"] < NOTFOUND_TTL:
            g["info"] = None
            continue
        todo.append((g, c))

    if lookup and todo:
        log(f"受付情報の機械検索: {len(todo)} グループ")

        def work(arg):
            g, c = arg
            attempt = (c.get("attempt", 0) + 1) if c and c.get("status") == "none" else 0
            r = lookup_group(g["name"], g["members"], g["types"], attempt=attempt, log=log, kind=g["kind"])
            found = bool(r["links"] or r["official"] or r["period"] or r["announce"])
            entry = dict(r, status="found" if found else "none", checkedAt=int(now), attempt=attempt, name=g["name"])
            log(f"  {g['name']}: q='{r['query']}' links={len(r['links'])} official={'有' if r['official'] else '無'} "
                f"period={r['period'] or '-'} announce={r['announce'] or '-'}")
            return g, entry

        with ThreadPoolExecutor(max_workers=3) as ex:
            for g, entry in ex.map(work, todo):
                cache[g["key"]] = entry
                g["info"] = _auto_info(entry, now) if entry["status"] == "found" else None
    else:
        for g, c in todo:
            g["info"] = _auto_info(c, now) if c and c.get("status") == "found" else None

    for g in shown:
        g["apply"] = apply_window(g, now)

    # キャッシュ整理
    cache = {k: v for k, v in cache.items()
             if (v.get("status") == "found" and now - v["checkedAt"] < 14 * 86400)
             or (v.get("status") == "none" and now - v["checkedAt"] < 2 * 86400)}

    meta.update({
        "generatedAt": int(now),
        "postsStored": len(plist),
        "fetchedThisRun": fetched,
        "groupsTotal": len(groups),
        "groupsShown": len(shown),
        "minCount": MIN_COUNT,
        "errors": errors,
    })
    store.save(store.POSTS, plist, compact=True)
    store.save(store.SEEN, seen)
    store.save(store.REACHED, reached)
    store.save(store.EVENT_INFO, ai)
    store.save(store.LOOKUP, cache)
    store.save(store.META, meta)
    store.save(store.GROUPS, {"generatedAt": int(now), "minCount": MIN_COUNT, "groups": groups})
    log(f"完了: 投稿 {len(plist)} 件 / グループ {len(groups)}（表示 {len(shown)}）")
    return groups, meta


def apply_window(g: dict, now: float):
    """申込期間。受付ページ（AI調査・機械検索）で分かった期間を優先し、無ければポストに書かれた締切を使う。
    どちらも無ければ None（画面では「不明」）。"""
    info = g.get("info") or {}
    if info.get("period"):
        start, end, end_time = period_bounds(info["period"], info.get("checkedAt") or now)
        if end:
            return {"start": start, "end": end, "endTime": end_time, "text": info["period"],
                    "label": info.get("periodLabel"), "source": "info"}
    today = time.strftime("%Y-%m-%d", time.gmtime(now + 9 * 3600))
    dls = g["sup"].get("deadlineDates") or []
    future = sorted(d for d in dls if d >= today)
    if future or dls:
        end = future[0] if future else max(dls)
        return {"start": None, "end": end, "endTime": None, "text": None, "label": None, "source": "post"}
    return None


def _ai_info(info: dict, now: float):
    return {
        "source": "ai",
        "links": info.get("links") or [],
        "official": info.get("official"),
        "period": info.get("period"),
        "periodLabel": info.get("periodLabel"),
        "announce": info.get("announce"),
        "announceDate": info.get("announceDate") or parse_md(info.get("announce") or "", info.get("researchedAt") or now),
        "checkedAt": info.get("researchedAt") or info.get("savedAt"),
    }


def _auto_info(c: dict, now: float):
    if not c:
        return None
    return {
        "source": "auto",
        "links": c.get("links") or [],
        "official": c.get("official"),
        "period": c.get("period"),
        "periodLabel": c.get("periodLabel"),
        "announce": c.get("announce"),
        "announceDate": parse_md(c.get("announce") or "", c.get("checkedAt") or now),
        "checkedAt": c.get("checkedAt"),
        "query": c.get("query"),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--no-lookup", action="store_true")
    a = ap.parse_args(argv)
    run(fetch=not a.no_fetch, lookup=not a.no_lookup)
    return 0


if __name__ == "__main__":
    sys.exit(main())
