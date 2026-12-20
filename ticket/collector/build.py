"""保存済みの投稿からグループ一覧（groups.json）を組み立てる。"""
from __future__ import annotations

import re
import time
import urllib.parse
from collections import Counter

from .group import build_groups, norm_key
from .parse import parse_post, split_sections
from .talents import find_talents

MIN_COUNT = 4  # 新着・人気で表示する最小件数（3件以下は非表示）


def deadline_iso(d: str, post_epoch: float):
    """ポストに書かれた締切（12/21・21日・本日・明日）を、そのポストの投稿日を基準に日付へ直す。"""
    import datetime as dt
    from .lookup import resolve_date
    base = dt.datetime.utcfromtimestamp(post_epoch + 9 * 3600).date()
    if d == "本日":
        return base.isoformat()
    if d == "明日":
        return (base + dt.timedelta(days=1)).isoformat()
    m = re.match(r"(\d{1,2})日$", d)
    if m:
        day = int(m.group(1))
        y, mo = base.year, base.month
        if day < base.day:  # 投稿日より前の日なら翌月
            mo += 1
            if mo > 12:
                y, mo = y + 1, 1
        try:
            return dt.date(y, mo, day).isoformat()
        except ValueError:
            return None
    iso, _ = resolve_date(d, post_epoch)
    if iso and iso < (base - dt.timedelta(days=1)).isoformat():
        return None  # 投稿日より前の締切は読み違い
    return iso


def _month_day(d: str):
    m = re.search(r"(?:(?:20)?\d{2}\s*[./年]\s*)?(\d{1,2})\s*[/月.]\s*(\d{1,2})", d)
    if m:
        mo, dd = int(m.group(1)), int(m.group(2))
        if 1 <= mo <= 12 and 1 <= dd <= 31:
            return f"{mo}/{dd}"
    return None


def _top(counter: Counter, n: int, min_share: float = 0.0, total: int = 1):
    out = []
    for k, c in counter.most_common():
        if len(out) >= n:
            break
        if c / max(total, 1) < min_share and out:
            break
        out.append(k)
    return out


def _range(vals):
    if not vals:
        return None
    vs = sorted(vals, key=lambda v: v["value"])
    lo, hi = vs[0], vs[-1]
    if lo["value"] == hi["value"]:
        return {"min": lo["text"], "max": None, "minValue": lo["value"], "maxValue": hi["value"]}
    return {"min": lo["text"], "max": hi["text"], "minValue": lo["value"], "maxValue": hi["value"]}


GUIDE_ORDER = ["ぴあ", "ローチケ", "イープラス", "TOHO-ONE", "ライブポケット", "楽天チケット", "チケプラ", "テレ朝チケット", "TBSチケット", "FANY", "アミュプラ"]


def display_name(g) -> tuple[str, str]:
    """表示名と種類（work/person）。"""
    # もっとも多く使われたキーの、もっとも多い表記
    key_counts = Counter()
    forms = {}
    for e in g["entries"]:
        k = e["key"]
        key_counts[k] += 1
        forms.setdefault(k, Counter())[e["item"]["core"]] += 1
    # 代表キー: クラスタ内の有効キー（members）のうち最多。無ければ最多キー
    members = set(g["members"])
    best = None
    for k, _ in key_counts.most_common():
        if k in members:
            best = k
            break
    if best is None:
        best = key_counts.most_common(1)[0][0]
    # 最多の表記が別の構成キー＋出演者等（ユニ春 Aぇ group）なら、短い方の構成キー（ユニ春）を名前にする
    total = len(g["entries"])
    for k in sorted(members, key=len):
        if k != best and best.startswith(k) and key_counts.get(k, 0) >= 0.15 * total and k in forms:
            best = k
            break
    form = forms[best].most_common(1)[0][0]
    form = re.sub(r"(?<=[\u4e00-\u9fff])(?:さん|様)$", "", form).strip()
    person_only = not (set(g["evidence"]) & {"bracket", "type", "date"}) and "person" in g["evidence"]
    kind = "person" if person_only else "work"
    if kind == "person":
        kws = Counter(kw for e in g["entries"] for kw in e["item"]["person_kw"] if kw in ("次回作", "長期", "作品通し"))
        if kws:
            form = f"{form} {kws.most_common(1)[0][0]}"
    return form, kind


def assemble(posts: list[dict], seen: dict, now: float):
    """posts → (groups, seen)。groups は件数に関係なく全件（表示側で閾値を適用）。"""
    entries = []
    for p in posts:
        items, amounts = parse_post(p["text"])
        for it in items:
            others = [x for x in items if x is not it]
            entries.append({"post": p, "item": it, "amounts": amounts, "single": len(items) == 1,
                            "others": others})
    raw_groups = build_groups(entries)
    out = []
    for g in raw_groups:
        es = g["entries"]
        name, kind = display_name(g)
        posts_in = {e["post"]["id"]: e for e in es}
        n = len(posts_in)
        # 補足（短い情報だけ）
        guides, deadlines, kinds, dates, venues = Counter(), Counter(), Counter(), Counter(), Counter()
        dl_iso = Counter()
        for e in es:
            it = e["item"]
            for x in set(it["guides"]):
                guides[x] += 1
            for x in set(it["deadlines"]):
                deadlines[x] += 1
                iso = deadline_iso(x, e["post"]["createdAt"])
                if iso:
                    dl_iso[iso] += 1
            for x in set(it["types"]):
                if x in ("舞台挨拶", "完成披露", "観覧"):
                    kinds[x] += 1
            for x in set(it["conds"]):
                kinds[x] += 1
            for x in set(it["person_kw"]):
                if x in ("次回作", "長期", "作品通し"):
                    kinds[x] += 1
            for x in it["dates"]:
                md = _month_day(x)
                if md:
                    dates[md + ("公開" if x.endswith("公開") else "")] += 1
            for x in set(it["venues"]):
                venues[x] += 1
        guide_list = [x for x in _top(guides, 4, 0.1, n)]
        guide_list.sort(key=lambda x: GUIDE_ORDER.index(x) if x in GUIDE_ORDER else 99)
        sup = {
            "guides": guide_list,
            "deadline": _top(deadlines, 1, 0.1, n),
            # ポストに書かれた締切（日付に直したもの・多い順）。受付ページで期間が分からないときの目安に使う
            "deadlineDates": [d for d, _ in dl_iso.most_common(3)],
            "kinds": [k for k in _top(kinds, 3, 0.15, n)],
            "dates": _top(dates, 2, 0.15, n),
            "venues": _top(venues, 1, 0.15, n),
        }
        # 金額（ポスト単位）
        apply_v, win_v, plain_v = [], [], []
        best_win, best_plain = None, None
        latest = None
        for pid, e in posts_in.items():
            am = e["amounts"] or {"apply": [], "win": [], "plain": []}
            apply_v += am["apply"]
            win_v += am["win"]
            plain_v += am["plain"]
            mw = max((v["value"] for v in am["win"]), default=None)
            mp = max((v["value"] for v in am["plain"]), default=None)
            t = e["post"]["createdAt"]
            if mw is not None and (best_win is None or (mw, t) > best_win[0]):
                best_win = ((mw, t), e["post"])
            if mp is not None and (best_plain is None or (mp, t) > best_plain[0]):
                best_plain = ((mp, t), e["post"])
            if latest is None or t > latest["createdAt"]:
                latest = e["post"]
        ref = (best_win or best_plain or (None, latest))[1]
        first_post = min(e["post"]["createdAt"] for e in es)
        keys_all = sorted(set(g["members"]) | {e["key"] for e in es})
        first_seen = min([first_post] + [seen[k] for k in keys_all if k in seen])
        types_all = Counter(t for e in es for t in e["item"]["types"])
        # ジャニーズ判定: ポスト（【譲】の部分は除く）にタレント名・グループ名が書かれている割合で決める。
        # 同じタレントが書かれたポストが2件以上かつ15%以上なら、その作品はそのタレントの作品とみなす。
        # 名前そのものがタレントのグループ（〜長期・次回作）も対象。
        tal = Counter()
        for pid, e in posts_in.items():
            qiu, _, head = split_sections(e["post"]["text"])
            tags = " ".join(re.findall(r"#(\S+)", e["post"]["text"]))
            for x in set(find_talents(" ".join([head or "", qiu or "", tags]))):
                tal[x] += 1
        own = find_talents(name)
        strong = [x for x, c in tal.most_common() if c >= 2 and c >= 0.15 * n]
        talents = own + [x for x in strong if x not in own]
        out.append({
            "key": g["root"],
            "johnnys": talents[:2],
            "members": sorted(set(g["members"]) or {g["root"]}),
            "name": name,
            "kind": kind,
            "count": n,
            "firstSeen": int(first_seen),
            # 表示件数（MIN_COUNT 件）に届いた時刻＝MIN_COUNT 件目のポストの投稿時刻（保存中の投稿から計算）
            # 最初の頃の投稿が保存期間（1週間）を過ぎて消えている場合は分からないので、初登場時刻を使う（新着に出しすぎない側）
            "reachedAt": (int(sorted(e["post"]["createdAt"] for e in posts_in.values())[MIN_COUNT - 1])
                          if first_post <= first_seen + 3600 else int(first_seen)) if n >= MIN_COUNT else None,
            "xSearchUrl": "https://x.com/search?" + urllib.parse.urlencode({"q": name, "f": "live"}),
            "sup": sup,
            "types": [t for t, _ in types_all.most_common()],
            "amounts": {"apply": _range(apply_v), "win": _range(win_v), "plain": _range(plain_v)},
            "refPost": ref["url"] if ref else None,
        })
        for k in keys_all:
            seen[k] = int(min(seen.get(k, first_seen), first_seen))
    out.sort(key=lambda x: (-x["count"], x["name"]))
    return out, seen


def match_info(group: dict, store: dict):
    """グループのキー（構成キーを含む）に一致する保存済み情報を返す。"""
    keys = [group["key"]] + group.get("members", [])
    for k in keys:
        if k in store:
            return k, store[k]
    nk = {norm_key(k) for k in keys}
    for k, v in store.items():
        if norm_key(k) in nk or norm_key(v.get("name", "")) in nk:
            return k, v
    return None, None


def prune(d: dict, field: str, max_age_days: float, now: float):
    lim = now - max_age_days * 86400
    return {k: v for k, v in d.items() if (v.get(field) or 0) >= lim}


def now_epoch() -> float:
    return time.time()
