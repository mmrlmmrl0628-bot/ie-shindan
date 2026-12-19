"""setEventInfo: AI が調べた受付情報をグループのキーに対して保存する。

機械検索の結果より優先して表示され、機械検索で上書きされない。約90日保持し、グループが再登場したら再利用する。

  # 受付情報の無い表示グループを一覧（キー・名前）
  python -m collector.set_event_info --list

  # 保存（--key はグループのキー、または表示名でも可）
  python -m collector.set_event_info --key 夜中に犬に起こった奇妙な事件 \\
      --link "ぴあ=https://w.pia.jp/t/xxxx/" --link "ローチケ=https://l-tike.com/order/?gLcode=xxxxx" \\
      --official https://example.com/ --period "12/17(木)12:00〜12/23(水)23:59" --announce "12/25(金)18:00"

  # JSON でまとめて保存
  echo '[{"key": "...", "links": [{"name": "ぴあ", "url": "..."}], "period": "...", "announce": "..."}]' \\
      | python -m collector.set_event_info --json -

  # 削除
  python -m collector.set_event_info --key xxx --delete
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from . import store
from .build import MIN_COUNT
from .group import norm_key
from .lookup import parse_md


def resolve_key(key_or_name: str, groups: list[dict]) -> str:
    nk = norm_key(key_or_name)
    for g in groups:
        if g["key"] == key_or_name or nk == g["key"] or nk in g.get("members", []) or norm_key(g["name"]) == nk:
            return g["key"]
    return nk


def set_event_info(key: str, links=None, official=None, period=None, announce=None, researched_at=None, name=None,
                   rebuild: bool = True, period_label=None):
    data = store.load(store.GROUPS, {"groups": []})
    k = resolve_key(key, data["groups"])
    g = next((x for x in data["groups"] if x["key"] == k), None)
    now = time.time()
    info = store.load(store.EVENT_INFO, {})
    off = None
    if official:
        off = official if isinstance(official, dict) else {"url": official, "title": "公式サイト"}
    rec = {
        "name": name or (g["name"] if g else key),
        "links": [_link(x) for x in (links or [])],
        "official": off,
        "period": period or None,
        "periodLabel": period_label or None,  # 例: サポートメンバー先行・プレイガイド先行
        "announce": announce or None,
        "announceDate": parse_md(announce or "", researched_at or now),
        "researchedAt": int(researched_at or now),
        "savedAt": int(now),
    }
    info[k] = rec
    store.save(store.EVENT_INFO, info)
    if rebuild:
        _rebuild()
    return k, rec


def _link(x):
    if isinstance(x, dict):
        return {"name": x["name"], "url": x["url"]}
    name, _, url = x.partition("=")
    return {"name": name.strip(), "url": url.strip()}


def _rebuild():
    from .collect import run
    run(fetch=False, lookup=False)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true", help="受付情報の無い（または機械検索のみの）表示グループを一覧")
    ap.add_argument("--key")
    ap.add_argument("--name")
    ap.add_argument("--link", action="append", default=[], help="サイト名=受付ページURL（複数可）")
    ap.add_argument("--official")
    ap.add_argument("--period")
    ap.add_argument("--label", help="受付の種類（例: サポートメンバー先行）")
    ap.add_argument("--announce")
    ap.add_argument("--researched-at", type=float)
    ap.add_argument("--delete", action="store_true")
    ap.add_argument("--json", help="JSON ファイル（- で標準入力）")
    a = ap.parse_args(argv)

    if a.list:
        data = store.load(store.GROUPS, {"groups": []})
        for g in data["groups"]:
            if g["count"] < MIN_COUNT:
                continue
            src = (g.get("info") or {}).get("source", "-")
            print(f"{g['count']:4d}  [{src:4s}]  key={g['key']}  name={g['name']}")
        return 0
    if a.json:
        raw = sys.stdin.read() if a.json == "-" else open(a.json, encoding="utf-8").read()
        recs = json.loads(raw)
        if isinstance(recs, dict):
            recs = [recs]
        for r in recs:
            k, _ = set_event_info(r["key"], r.get("links"), r.get("official"), r.get("period"), r.get("announce"),
                                  r.get("researchedAt"), r.get("name"), rebuild=False,
                                  period_label=r.get("periodLabel"))
            print("saved:", k)
        _rebuild()
        return 0
    if not a.key:
        ap.error("--key が必要です")
    if a.delete:
        info = store.load(store.EVENT_INFO, {})
        data = store.load(store.GROUPS, {"groups": []})
        k = resolve_key(a.key, data["groups"])
        info.pop(k, None)
        store.save(store.EVENT_INFO, info)
        _rebuild()
        print("deleted:", k)
        return 0
    k, rec = set_event_info(a.key, a.link, a.official, a.period, a.announce, a.researched_at, a.name,
                            period_label=a.label)
    print("saved:", k, json.dumps(rec, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
