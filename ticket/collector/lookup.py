"""申込受付情報の機械検索（Yahoo!検索の上位結果を開いて、受付期間・当選発表日・プレイガイドへのリンクを拾う）。

* クエリはイベントの種類に合わせる: 舞台挨拶系は「作品名 舞台挨拶」、それ以外は「イベント名 先行」。
* 上位結果（公式・劇場・受付ページ・ニュース）を開く。ドメインで捨てるのは SNS・Q&A・検索ページのみ。
* 映画のグループに舞台のページ（逆も）を採用しない。
* 見つからなかった場合は長く覚えず、次回は別のクエリで再試行する。
"""
from __future__ import annotations

import html as htmlmod
import re
import unicodedata
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from .group import norm_key
from .net import fetch, qs
from .yahoo import next_data

SEARCH_URL = "https://search.yahoo.co.jp/search"

# プレイガイド（受付ページの判定用）: (ホスト末尾, 表示名)
GUIDE_HOSTS = [
    ("t.pia.jp", "ぴあ"), ("w.pia.jp", "ぴあ"), ("ticket.pia.jp", "ぴあ"), ("pia.jp", "ぴあ"),
    ("l-tike.com", "ローチケ"),
    ("eplus.jp", "イープラス"),
    ("ticket.rakuten.co.jp", "楽天チケット"),
    ("livepocket.jp", "ライブポケット"), ("t.livepocket.jp", "ライブポケット"),
    ("tixplus.jp", "チケプラ"), ("ticketdive.com", "Ticket Dive"),
    ("tohotheater.jp", "TOHOシネマズ"), ("tohostage.com", "TOHO-ONE"),
    ("ticket.tv-asahi.co.jp", "テレ朝チケット"), ("tickets.tbs.co.jp", "TBSチケット"), ("ticket.tbs.co.jp", "TBSチケット"),
    ("cnplayguide.com", "CNプレイガイド"), ("ticketboard.jp", "チケットボード"), ("airwait.jp", "airwait"),
    ("kktix.com", "KKTIX"), ("teket.jp", "teket"), ("confetti-web.com", "カンフェティ"), ("umegei.com", "梅田芸術劇場"),
]
SKIP_HOSTS = ("x.com", "twitter.com", "instagram.com", "tiktok.com", "youtube.com", "facebook.com", "threads.net",
              "chiebukuro.yahoo.co.jp", "search.yahoo.co.jp", "ameblo.jp", "note.com", "hatenablog", "line.me")
# プレイガイド内の「検索ページ」は不可
SEARCH_PAGE_RE = re.compile(r"search|keyword|srchwd|[?&]q=|/st1/|/s/\?|perform_search|/sch|findrelease|/sf/word/", re.I)
# 受付ページではないページ（規約・会社情報・ヘルプ・ログイン等）
NON_RECEPTION_RE = re.compile(r"privacy|policy|company|corporate|faq|help|/guide|support|terms|kiyaku|about|recruit|sitemap|"
                              r"login|mypage|member/|entry/regist|/hc/|inquiry|contact", re.I)
# 公式サイトとはみなさない参照・辞書・ニュース系
NOT_OFFICIAL_HOSTS = ("wikipedia.org", "weblio.jp", "eiga.com", "abema.tv", "natalie.mu", "oricon.co.jp", "modelpress.jp",
                      "cinematoday.jp", "mantan-web.jp", "crank-in.net", "thetv.jp", "filmarks.com", "yahoo.co.jp",
                      "walkerplus.com", "kotobank.jp", "pixiv", "nicovideo.jp", "amazon.co.jp", "rakuten.co.jp")

FILM_RE = re.compile(r"映画|上映|舞台挨拶|劇場版|公開記念|完成披露|試写会|シネマ")
STAGE_RE = re.compile(r"舞台(?!挨拶)|ミュージカル|朗読劇|上演|劇場公演|ステージ")

D = r"(?:(?:20\d{2})\s*[年/.]\s*)?\d{1,2}\s*[月/.]\s*\d{1,2}\s*日?\s*(?:[(（][^)）]{1,4}[)）])?\s*(?:\d{1,2}\s*[:：時]\s*\d{0,2}\s*分?)?"
RANGE_RE = re.compile(r"(" + D + r")\s*(?:[～〜~\-－–]|から)\s*(" + D + r"|\d{1,2}\s*[:：]\s*\d{2})")
PERIOD_KW_RE = re.compile(r"(受付期間|申込期間|申し込み期間|申込受付期間|応募期間|応募受付期間|抽選受付期間|先行受付期間|販売期間|受付日時|受付[:：])"
                          r"|(抽選先行|先行抽選|最速先行|プレリクエスト|プレオーダー|抽選受付|先行受付|オフィシャル先行|先行販売|抽選販売)")
ANNOUNCE_KW_RE = re.compile(r"当選発表|当落発表|抽選結果発表|抽選結果|結果発表|当選結果|当落|結果通知|当選者発表")
DATE1_RE = re.compile(D)
RECEPTION_WORD_RE = re.compile(r"チケット|申込|申し込|受付|購入|先行|抽選|販売|予約|ticket|buy", re.I)


def guide_name(url: str):
    host = urllib.parse.urlsplit(url).hostname or ""
    for h, name in GUIDE_HOSTS:
        if host == h or host.endswith("." + h):
            return name
    return None


def is_reception_url(url: str) -> bool:
    u = urllib.parse.urlsplit(url)
    if not guide_name(url):
        return False
    if SEARCH_PAGE_RE.search(u.path + "?" + u.query):
        return False
    if NON_RECEPTION_RE.search((u.hostname or "") + u.path):
        return False
    if re.search(r"/(?:article|news|column|topics|feature/news)/", u.path):
        return False
    # トップページ（パスなし）は受付ページではない
    return len(u.path.strip("/")) > 0


def medium_of(types: list[str]):
    if any(t in ("舞台挨拶", "映画", "完成披露") for t in types):
        return "film"
    if any(t in ("舞台", "ミュージカル", "朗読劇") for t in types):
        return "stage"
    return None


TV_RE = re.compile(r"TVアニメ|テレビアニメ|TVドラマ|連続ドラマ|ドラマ|アニメ|番組")


def medium_ok(group_medium, text: str) -> bool:
    """映画のグループに舞台・TVアニメ/ドラマのページ、舞台のグループに映画のページを採用しない。"""
    if not group_medium:
        return True
    film = len(FILM_RE.findall(text))
    stage = len(STAGE_RE.findall(text))
    tv = len(TV_RE.findall(text))
    if group_medium == "film":
        return not ((stage > 0 or tv > 0) and film == 0)
    return not ((film > 0 or tv > 0) and stage == 0)


def relevant(member_keys, text: str) -> bool:
    """イベント名（構成キー）を含むか。英字だけの名前は別の英字語の一部（KING OF PRISM の PRISM）なら不一致。"""
    t = norm_key(text)
    raw = unicodedata.normalize("NFKC", text).lower()
    for k in member_keys:
        if len(k) < 2 or k not in t:
            continue
        if re.fullmatch(r"[a-z0-9]+", k):
            if not re.search(r"(?<![a-z0-9][\s\-.])(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", raw):
                continue
        return True
    return False


OFFICIAL_TITLE_RE = re.compile(r"公式(?!レポ|X|アカウント|Twitter|ツイッター|インスタ|YouTube|ブログ|通販|ショップ)|"
                               r"official(?!\s*report)|オフィシャル(?!レポ)", re.I)


def looks_official(member_keys, title: str, url: str = "", now: float | None = None) -> bool:
    """公式サイトとみなす条件: タイトルにイベント名と「公式」等があり、参照・ニュース系サイトでなく、過去年のページでない。"""
    host = urllib.parse.urlsplit(url).hostname or ""
    path = urllib.parse.urlsplit(url).path
    if any(h in host for h in NOT_OFFICIAL_HOSTS):
        return False
    if re.search(r"/(?:article|column|news/detail)/", path) and not OFFICIAL_TITLE_RE.search(host):
        pass
    if not OFFICIAL_TITLE_RE.search(title):
        return False
    if not relevant(member_keys, title):
        return False
    year = time.gmtime((now or time.time()) + 9 * 3600).tm_year
    ys = [int(y) for y in re.findall(r"20\d{2}", title)]
    if ys and max(ys) < year:
        return False
    return True


def search(query: str):
    _, html = fetch(qs(SEARCH_URL, p=query, ei="UTF-8"))
    pd = next_data(html)["props"]["pageProps"]["initialProps"]["pageData"]
    out = []
    for a in pd.get("algos") or []:
        url = a.get("url")
        if not url:
            continue
        out.append({
            "url": url,
            "title": htmlmod.unescape(re.sub(r"<[^>]+>", "", a.get("title") or "")),
            "desc": htmlmod.unescape(re.sub(r"<[^>]+>", "", a.get("description") or "")),
            "site": a.get("siteName") or "",
        })
    return out


def html_text(html: str) -> str:
    h = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html)
    h = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d|dt|dd)>", "\n", h)
    h = re.sub(r"<[^>]+>", " ", h)
    h = htmlmod.unescape(h)
    return re.sub(r"[ \t\u3000]+", " ", h)


def page_links(html: str, base: str):
    out = []
    for m in re.finditer(r"<a\b[^>]*href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", html, re.S | re.I):
        href = htmlmod.unescape(m.group(1)).strip()
        if href.startswith("javascript:") or href.startswith("mailto:"):
            continue
        url = urllib.parse.urljoin(base, href)
        out.append((url, re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))).strip()))
    return out


def _fmt(d: str) -> str:
    d = re.sub(r"\s+", "", d)
    return d


def find_period(text: str, now: float | None = None):
    """受付期間（日付範囲）を、受付を表す語の直後から探す。終了済みの期間は採用しない。"""
    now = now or time.time()
    for kw in PERIOD_KW_RE.finditer(text):
        # 期間を表す語の直後（「受付期間」は40字以内、「抽選先行」等は15字以内）に日付範囲があるものだけ
        reach = 40 if kw.group(1) else 15
        window = text[kw.start(): kw.end() + reach + 60]
        m = RANGE_RE.search(window)
        if not m or m.start() > (kw.end() - kw.start()) + reach:
            continue
        after = text[kw.start() + m.end(): kw.start() + m.end() + 30]
        if re.search(r"終了|締め切りました|受付は締切", after):
            continue
        start, end = m.group(1), m.group(2)
        sy = re.search(r"(20\d{2})\s*[年/.]", start)
        end_s = end if re.search(r"\d\s*[月/.]\s*\d", end) else start
        if sy and not re.search(r"20\d{2}", end_s):
            # 「2026年9月12日〜9月18日」: 終了日の年は開始日の年に合わせる
            em = re.search(r"(\d{1,2})\s*[月/.]\s*(\d{1,2})", end_s)
            sm = re.search(r"(\d{1,2})\s*[月/.]\s*(\d{1,2})", start[sy.end():])
            y = int(sy.group(1)) + (1 if sm and em and int(em.group(1)) < int(sm.group(1)) else 0)
            end_s = f"{y}年{em.group(1)}月{em.group(2)}日"
        if not _acceptable(end_s, now):
            continue
        label = kw.group(0).rstrip(":：")
        ctx = re.sub(r"\s+", " ", text[max(0, kw.start() - 30): kw.start() + m.end() + 10])
        return f"{_fmt(start)}〜{_fmt(end)}", label, ctx
    return None, None, None


def find_announce(text: str, now: float | None = None):
    now = now or time.time()
    for kw in ANNOUNCE_KW_RE.finditer(text):
        window = text[kw.end(): kw.end() + 60]
        m = DATE1_RE.search(window)
        if m and re.search(r"\d\s*[月/.]\s*\d", m.group(0)):
            if _acceptable(m.group(0), now):
                return _fmt(m.group(0))
    return None


def _is_past(iso: str, now: float) -> bool:
    today = time.strftime("%Y-%m-%d", time.gmtime(now + 9 * 3600 - 86400))
    return iso < today


WEEKDAYS = "月火水木金土日"


def resolve_date(s: str, ref_epoch: float):
    """日付文字列 → (ISO日付, 年が確定しているか)。

    年の書かれていない日付は、曜日（例: 7月22日(水)）が書かれていればその曜日に合う年に確定する。
    曜日も無ければ基準日に近い年を仮に当て、確定扱いにはしない。
    """
    import datetime as dt
    if not s:
        return None, False
    m = re.search(r"(?:(20\d{2})\s*[年/.]\s*)?(\d{1,2})\s*[月/.]\s*(\d{1,2})\s*日?\s*(?:[(（]\s*([月火水木金土日])[^)）]{0,3}[)）])?", s)
    if not m:
        return None, False
    y, mo, d, wd = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return None, False
    ref = dt.datetime.utcfromtimestamp(ref_epoch + 9 * 3600).date()

    def mk(yy):
        try:
            return dt.date(yy, mo, d)
        except ValueError:
            return None
    if y:
        x = mk(int(y))
        return (x.isoformat(), True) if x else (None, False)
    if wd:
        cands = [x for x in (mk(ref.year - 1), mk(ref.year), mk(ref.year + 1)) if x and WEEKDAYS[x.weekday()] == wd]
        if not cands:
            return None, False
        x = min(cands, key=lambda c: abs((c - ref).days))
        return x.isoformat(), True
    cands = [x for x in (mk(ref.year), mk(ref.year + 1)) if x]
    x = min(cands, key=lambda c: abs((c - ref).days)) if cands else None
    return (x.isoformat(), False) if x else (None, False)


def period_bounds(period: str, ref_epoch: float):
    """「2027/1/20(水)18:00〜1/26(火)23:59」→ (開始ISO, 終了ISO, 終了時刻)。読めない部分は None。"""
    if not period:
        return None, None, None
    parts = re.split(r"\s*[〜~～ー－-]\s*(?=\d|$)", period, maxsplit=1)
    a = parts[0]
    b = parts[1] if len(parts) > 1 else ""
    start, _ = resolve_date(a, ref_epoch)
    end = None
    if re.search(r"\d\s*[月/.]\s*\d", b):
        if not re.search(r"20\d{2}", b) and start:
            # 終了日に年が無ければ開始日の年（月が戻っていれば翌年）
            em = re.search(r"(\d{1,2})\s*[月/.]\s*(\d{1,2})", b)
            y = int(start[:4]) + (1 if int(em.group(1)) < int(start[5:7]) else 0)
            end, _ = resolve_date(f"{y}年{em.group(1)}月{em.group(2)}日", ref_epoch)
        else:
            end, _ = resolve_date(b, ref_epoch)
    elif re.fullmatch(r"\s*\d{1,2}[:：]\d{2}\s*", b or "x"):
        end = start  # 同日内（「12/20 10:00〜18:00」）
    tm = re.search(r"(\d{1,2})[:：](\d{2})\s*$", b)
    return start, end, (f"{int(tm.group(1)):02d}:{tm.group(2)}" if tm and end else None)


def parse_md(s: str, ref_epoch: float):
    return resolve_date(s, ref_epoch)[0]


def _acceptable(s: str, now: float) -> bool:
    """過去の日付は採用しない。年が確定できない日付は90日以内のものだけ採用する。"""
    iso, certain = resolve_date(s, now)
    if not iso or _is_past(iso, now):
        return False
    if not certain:
        lim = time.strftime("%Y-%m-%d", time.gmtime(now + 9 * 3600 + 90 * 86400))
        return iso <= lim
    return True


def queries_for(name: str, types: list[str]):
    base = re.sub(r"\s+", " ", name).strip()
    # 人名＋次回作/長期 のグループは人名で探す
    base = re.sub(r"\s*(?:次回作|長期|作品通し)$", "", base)
    if "舞台挨拶" in types:
        return [f"{base} 舞台挨拶", f"{base} 舞台挨拶 チケット", f"{base} 公式"]
    return [f"{base} 先行", f"{base} チケット 抽選", f"{base} 公式"]


def lookup_group(name: str, member_keys, types, attempt: int = 0, log=print, kind: str = "work"):
    """1グループ分の受付情報を探す。戻り値: dict（links/official/period/announce/query/sources）"""
    qlist = queries_for(name, types)
    query = qlist[attempt % len(qlist)]
    gm = medium_of(types)
    res = {"query": query, "links": [], "official": None, "period": None, "periodLabel": None,
           "announce": None, "sources": []}
    try:
        results = search(query)
    except Exception as e:  # noqa: BLE001
        log(f"    search failed: {query}: {e}")
        res["error"] = str(e)
        return res
    cands = []
    for r in results[:8]:
        host = urllib.parse.urlsplit(r["url"]).hostname or ""
        if any(host == h or host.endswith("." + h) or h in host for h in SKIP_HOSTS):
            continue
        blob = r["title"] + " " + r["desc"]
        if not relevant(member_keys, blob):
            continue
        if not medium_ok(gm, r["title"]):
            continue
        cands.append(r)
    links = {}

    def add_link(url, from_page):
        name_ = guide_name(url)
        if not name_ or not is_reception_url(url):
            return
        u = urllib.parse.urlsplit(url)
        segs = [x for x in u.path.split("/") if x]
        # 1階層だけのパス（l-tike.com/cinema 等のカテゴリトップ）は、イベント名を含むか ID 付きのときだけ
        has_id = re.search(r"(?:mid|gLcode|eventBundleCd|eventCd|id|code)=", u.query, re.I)
        if len(segs) <= 1 and not has_id:
            if not relevant(member_keys, segs[0] if segs else ""):
                return
        if not has_id and segs and re.fullmatch(r"(?i)event|events|ticket|tickets|top|index(?:\.html?)?|list|cinema|concert|play|sports|leisure|stage|movie|music", segs[-1]):
            return
        links.setdefault(name_, {"name": name_, "url": url, "from": from_page})

    # 検索結果そのものが受付ページ
    for r in cands:
        if is_reception_url(r["url"]):
            add_link(r["url"], r["url"])
            if not res["period"]:
                p, lbl, ctx = find_period(r["desc"])
                if p:
                    res["period"], res["periodLabel"], res["periodContext"] = p, lbl, ctx
                    res["sources"].append(r["url"])

    def open_page(r):
        try:
            final, h = fetch(r["url"], timeout=15, retries=1)
            return r, final, h
        except Exception as e:  # noqa: BLE001
            return r, None, None

    with ThreadPoolExecutor(max_workers=5) as ex:
        pages = list(ex.map(open_page, cands[:5]))
    for r, final, h in pages:
        if not h:
            continue
        text = html_text(h)
        title_m = re.search(r"(?is)<title[^>]*>(.*?)</title>", h)
        title = htmlmod.unescape(title_m.group(1)).strip() if title_m else r["title"]
        if not relevant(member_keys, title + " " + text[:20000]):
            continue
        if not medium_ok(gm, title):
            continue
        # 本文中の受付期間・当選発表日
        if not res["period"]:
            p, lbl, ctx = find_period(text)
            if p:
                res["period"], res["periodLabel"], res["periodContext"] = p, lbl, ctx
                res["sources"].append(final)
        if not res["announce"]:
            a = find_announce(text)
            if a:
                res["announce"] = a
                if final not in res["sources"]:
                    res["sources"].append(final)
        # ページ内のプレイガイドへのリンク
        for url, label in page_links(h, final):
            # ページ内リンクは、リンク文言がイベント名か申込を示すもの（広告・関連記事のリンクは拾わない）
            if guide_name(url) and (relevant(member_keys, label) or RECEPTION_WORD_RE.search(label)):
                add_link(url, final)
        # 公式サイト候補（プレイガイドでないページ）
        if not res["official"] and not guide_name(final) and looks_official(member_keys, title, final):
            res["official"] = {"url": final, "title": title[:80]}
    if not res["official"]:
        for r in cands:
            if not guide_name(r["url"]) and looks_official(member_keys, r["title"], r["url"]):
                res["official"] = {"url": r["url"], "title": r["title"][:80]}
                break
    res["links"] = [{"name": v["name"], "url": v["url"]} for v in links.values()][:5]
    if kind == "person":
        # 「人名＋次回作/長期」は特定の受付が無いので、公式サイトだけを採用する
        res["links"], res["period"], res["periodLabel"], res["announce"] = [], None, None, None
        res.pop("periodContext", None)
    return res
