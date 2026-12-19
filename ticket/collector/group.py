"""項目を「同じと思われる内容」ごとにまとめる。

* キー = 核の正規化（NFKC・小文字・空白/記号除去）。日付・プレイガイド・締切・金額・種別は
  parse 段階で核から外れているので、それらの表記差では割れない。
* イベント名として成立するキー = いずれかの項目でポジティブな根拠（「」/種別語/日付・会場/人名＋次回作等）
  を伴って現れたキー。根拠なしでしか現れない核（例: 電話番号認証）はどのカードにもならない。
* 長い核が既知のキーを含む場合（例: 「ユニ春 Aぇ group」⊃「ユニ春」、「九条の大罪 まだ見ぬ君へ」）は、
  含まれるキーに振り分ける。
* 英字表記とカナ表記の並記（PRISM プリズム、ENJU エンジュ）と、括弧内の別表記
  （刀ミュ(ミュージカル刀剣乱舞)）は同一視する。
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict

from .parse import NAME_CHAR_RE


def norm_key(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = re.sub(r"[\s!?'’・.,:;\-_/~〜～]+", "", s)
    s = s.replace("髙", "高").replace("﨑", "崎")
    s = re.sub(r"(?<=[\u4e00-\u9fff])(?:さん|くん|ちゃん|様)$", "", s)
    return s


def is_abbrev(short: str, long: str) -> bool:
    """short が long の略記か（先頭文字が同じで、文字が順番どおりに long に含まれる）。例: レコ大 / レコード大賞"""
    if len(short) >= len(long) or len(short) < 3:
        return False
    i = 0
    for ch in long:
        if i < len(short) and ch == short[i]:
            i += 1
    return i == len(short)


# ---------------------------------------------------------------------------
# 英字とカナの読みの一致（PRISM ↔ プリズム）
# ---------------------------------------------------------------------------
_KANA = {
    "ア": "a", "イ": "i", "ウ": "u", "エ": "e", "オ": "o",
    "カ": "ka", "キ": "ki", "ク": "ku", "ケ": "ke", "コ": "ko",
    "ガ": "ga", "ギ": "gi", "グ": "gu", "ゲ": "ge", "ゴ": "go",
    "サ": "sa", "シ": "shi", "ス": "su", "セ": "se", "ソ": "so",
    "ザ": "za", "ジ": "ji", "ズ": "zu", "ゼ": "ze", "ゾ": "zo",
    "タ": "ta", "チ": "chi", "ツ": "tsu", "テ": "te", "ト": "to",
    "ダ": "da", "ヂ": "ji", "ヅ": "zu", "デ": "de", "ド": "do",
    "ナ": "na", "ニ": "ni", "ヌ": "nu", "ネ": "ne", "ノ": "no",
    "ハ": "ha", "ヒ": "hi", "フ": "fu", "ヘ": "he", "ホ": "ho",
    "バ": "ba", "ビ": "bi", "ブ": "bu", "ベ": "be", "ボ": "bo",
    "パ": "pa", "ピ": "pi", "プ": "pu", "ペ": "pe", "ポ": "po",
    "マ": "ma", "ミ": "mi", "ム": "mu", "メ": "me", "モ": "mo",
    "ヤ": "ya", "ユ": "yu", "ヨ": "yo",
    "ラ": "ra", "リ": "ri", "ル": "ru", "レ": "re", "ロ": "ro",
    "ワ": "wa", "ヲ": "o", "ン": "n", "ヴ": "bu",
    "ャ": "ya", "ュ": "yu", "ョ": "yo", "ァ": "a", "ィ": "i", "ゥ": "u", "ェ": "e", "ォ": "o", "ッ": "", "ー": "",
}


def _skeleton(roman: str) -> str:
    r = roman.lower()
    r = r.replace("sh", "s").replace("ch", "t").replace("ts", "t").replace("ph", "f")
    table = str.maketrans({"z": "s", "j": "s", "g": "k", "c": "k", "q": "k", "d": "t", "b": "p",
                           "v": "p", "f": "h", "l": "r", "x": "k"})
    r = r.translate(table)
    r = re.sub(r"[aeiouyhw]", "", r)
    return re.sub(r"(.)\1+", r"\1", r)


def kana_skeleton(kata: str) -> str:
    return _skeleton("".join(_KANA.get(c, "") for c in kata))


def latin_kana_aliases(core: str):
    """核の中で隣り合う英字語とカタカナ語の読みが一致すれば別表記として返す。"""
    toks = re.findall(r"[A-Za-z][A-Za-z0-9]*(?:\s[A-Za-z][A-Za-z0-9]*)*|[\u30a0-\u30ffー]+", core)
    out = []
    for a, b in zip(toks, toks[1:]):
        lat, kat = (a, b) if re.match(r"[A-Za-z]", a) else (b, a)
        if not re.match(r"[A-Za-z]", lat) or re.match(r"[A-Za-z]", kat):
            continue
        sl, sk = _skeleton(lat), kana_skeleton(kat)
        if len(sl) >= 2 and sl == sk:
            out.append((lat, kat))
    return out


class UF:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            # 短い方（＝より一般的な表記）を代表に
            if (len(rb), rb) < (len(ra), ra):
                ra, rb = rb, ra
            self.p[rb] = ra


MIN_SUBKEY = 3


def _contained_keys(L: str, valid: set[str]):
    """L に含まれる既知キーを、長いもの優先・重なりなしで返す（出現順）。"""
    cands = [k for k in valid if k != L and len(k) >= MIN_SUBKEY and k in L]
    cands.sort(key=len, reverse=True)
    taken = []
    used = [False] * len(L)
    for k in cands:
        start = 0
        while True:
            i = L.find(k, start)
            if i < 0:
                break
            if not any(used[i:i + len(k)]):
                for j in range(i, i + len(k)):
                    used[j] = True
                taken.append((i, k))
                break
            start = i + 1
    taken.sort()
    return [k for _, k in taken]


def _lead_latin(core: str):
    m = re.match(r"([A-Za-z][A-Za-z0-9]{3,})(?:\s|$|(?=[^A-Za-z0-9]))", core.strip())
    return m.group(1).lower() if m else None


def build_groups(entries):
    """entries: [{post: {...}, item: {...}}] → グループ dict のリスト（全件。表示閾値は後段）。"""
    key_items = defaultdict(list)
    evidence = defaultdict(set)
    uf = UF()
    lead = defaultdict(set)
    for e in entries:
        it = e["item"]
        k = norm_key(it["core"])
        if len(k) < 2:
            continue
        e["key"] = k
        key_items[k].append(e)
        for ev in it.get("evidence", []):
            evidence[k].add(ev)
        for al in it.get("aliases", []):
            ak = norm_key(al)
            if len(ak) >= 2:
                evidence[ak].add("type")
                uf.union(k, ak)
        for lat, kat in latin_kana_aliases(it["core"]):
            uf.union(norm_key(lat), norm_key(kat))
        w = _lead_latin(it["core"])
        if w:
            lead[w].add(k)

    valid = {k for k, ev in evidence.items() if ev}

    # 先頭の英字語が同じキー（CDTVサポートメンバー / CDTV サポメン、ACEes / ACEes Starting Up）
    for w, ks in lead.items():
        ks = [k for k in ks if k in valid]
        if w in valid:
            ks.append(w)
        for a, b in zip(ks, ks[1:]):
            uf.union(a, b)

    # 既知キーを1つだけ含む長いキーは同じもの（ユニ春2027 / ユニ春 Aぇ group 等は後段）
    subs = {}
    for L in set(key_items) | valid:
        sub = _contained_keys(L, valid)
        subs[L] = sub
        if L in valid and len(sub) == 1:
            uf.union(L, sub[0])
        # 同じ項目に並記された正式名と略記（日本レコード大賞 レコ大）
        if len(sub) == 2:
            a, b = sorted(sub, key=len)
            if is_abbrev(a, b):
                uf.union(a, b)

    def cluster_ev(k):
        r = uf.find(k)
        return cluster_evs.get(r, set())

    cluster_evs = defaultdict(set)
    for k in valid:
        cluster_evs[uf.find(k)] |= evidence[k]

    def targets(L, item):
        sub = subs.get(L, [])
        roots = []
        for s_ in sub:
            r = uf.find(s_)
            if r not in roots:
                roots.append(r)
        if L in valid and uf.find(L) not in roots and (len(roots) <= 1 and sub == []):
            return [uf.find(L)]
        if not roots:
            return [uf.find(L)] if L in valid else []
        if len(roots) == 1:
            return roots
        # 複数の既知キーを含む: 作品（「」/種別語つきで現れたもの）には全部、人名系は次回作/長期等の指定がある時だけ
        works = [r for r in roots if cluster_ev(r) & {"bracket", "type"}]
        persons = [r for r in roots if r not in works]
        out = list(works)
        if item.get("person_kw"):
            out += persons
        if not out:
            out = [roots[0]]
        return out

    groups = defaultdict(lambda: {"entries": [], "keys": Counter()})
    for k, es in key_items.items():
        for e in es:
            for root in targets(k, e["item"]):
                g = groups[root]
                g["entries"].append(e)
                g["keys"][k] += 1
    out = []
    for root, g in groups.items():
        seen = set()
        uniq = []
        for e in g["entries"]:
            pid = e["post"]["id"]
            if pid in seen:
                continue
            seen.add(pid)
            uniq.append(e)
        members = sorted({k for k in valid if uf.find(k) == root})
        out.append({"root": root, "entries": uniq, "keys": g["keys"], "members": members,
                    "evidence": sorted(cluster_evs.get(root, set()))})
    return out
