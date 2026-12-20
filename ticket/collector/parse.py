"""ポスト本文を機械的に読み、【求】の項目と【譲】の金額を取り出す。

方針:
  * 判定はポジティブ条件のみ。「イベント名・公演名・作品名として成立するもの」だけを残す。
    - 核（属性語を取り除いた後に残る固有名詞部分）が存在すること
    - さらに、その核が作品名である根拠（「」括り / 種別語 / 日付・会場 / 人名＋次回作・長期・作品通し）
      が同じ項目内にあること
  * ここに並ぶ語彙は「除外語」ではなく、日付・プレイガイド・締切・金額・種別・申込条件といった
    「属性」を表す語彙。核を取り出す（正規化する）ために使う。
"""
from __future__ import annotations

import re
import unicodedata

# ---------------------------------------------------------------------------
# 属性語彙
# ---------------------------------------------------------------------------

NAMECH = r"A-Za-z0-9\u3040-\u30ff\u4e00-\u9fff々ー"


def standalone(words: str) -> str:
    """前後が文字でないときだけ一致させる（「夜中に犬」の「夜」、「コント」の「コン」を守る）。"""
    return r"(?<![%s])(?:%s)(?![%s])" % (NAMECH, words, NAMECH)



# プレイガイド（申込先）。(正規表現, 表示名)
PLAYGUIDES = [
    (r"ぴあ(?:ふぇす|フェス)", None),  # イベント名の一部なので申込先として扱わない（核に残す）
    (r"チケットぴあ|チケぴあ|チケぴ|ぴあ\s*プレ(?:ミアム)?(?:枠)?|ぴあ一般|(?<![ぁ-ん])ぴあ(?![ぁ-んァ-ヶ])", "ぴあ"),
    (r"ローソンチケット|ローソンプレミアム|ローチケ\s*プレ(?:ミアム)?|ローチケ|ロープレ|Lコード", "ローチケ"),
    (r"イープラス|イープラ|e\s*\+|eプラス|e＋|エルアン(?:コール)?", "イープラス"),
    (r"ライブポケット|ライポケ|live\s*pocket", "ライブポケット"),
    (r"TOHO[\s\-]*ONE\s*(?:プレミアム|プレ)?|TOHO\s*プレ(?:ミアム)?|東宝ナビザ(?:ーブ)?|ナビザ", "TOHO-ONE"),
    (r"楽天チケット", "楽天チケット"),
    (r"チケプラ|チケトレ", "チケプラ"),
    (r"テレ朝チケ(?:ット)?|テレ朝", "テレ朝チケット"),
    (r"TBSチケット", "TBSチケット"),
    (r"FANN?Y\s*プレ|FANN?Y", "FANY"),
    (r"アミュプラ|アミューズ", "アミュプラ"),
    (r"明治座\s*ゴールド|御園座\s*ゴールド|梅芸(?:ネット会員|有料)?", None),
    (r"BUZZチケ|Ticket\s*Dive|チケットダイブ|airwait|トークポート|リミスタ|Lencore|Bunkamura", None),
    (r"LINE\s*(?:整理券|整番)|整理券|整番|" + standalone("LINE"), None),
    (r"エムアイカード|Vpass|JCB|NICOS|EPOS|カード枠", None),
    (r"プレイガイド|プレガ|各種プレイガイド|各プレイガイド", None),
]
PLAYGUIDE_RES = [(re.compile(p, re.I), name) for p, name in PLAYGUIDES]

# 種別語（作品名である根拠になり、同時に核からは取り除く）
TYPE_WORDS = [
    ("舞台挨拶", r"(?:公開記念|公開御礼|新春御礼|御礼|初日|完成披露|大ヒット|男子会|ファイナル|\s)*舞台挨拶(?:付き)?(?:上映)?"),
    ("完成披露", r"完成披露(?:試写会)?|試写会|上映会|応援上映"),
    ("映画", r"劇場版|実写版|実写映画|映画"),
    ("ミュージカル", r"ミュージカル"),
    ("朗読劇", r"朗読劇"),
    ("舞台", r"舞台|演劇|上演|本公演|新作公演|大型公演|公演"),
    ("ライブ", r"ライブツアー|大型ライブ|ライブ|LIVE|ツアー|TOUR|コンサート|FC先行|" + standalone("コン")),
    ("イベント", r"ファンミーティング|ファンミ|イベント|フェス|感謝祭|生誕祭|授賞式|握手会|リリイベ|上映|" + standalone("祭")),
    ("観覧", r"番組観覧|観覧|収録"),
]
TYPE_RES = [(label, re.compile(p, re.I)) for label, p in TYPE_WORDS]

# 人名＋次回作/長期/作品通し 型のキーワード
PERSON_KW = r"次回作品?|次回|次の作品|長期|作品通し|関連作品|関連|出演作品?|主演作品?|主演|今作|未決定次回作|単発"
PERSON_KW_RE = re.compile(PERSON_KW)

# 申込条件などの属性語（核から取り除く）
COND_ANYWHERE = (
    r"各種一般|一般販売|一般発売|一般先着|一般抽選|一般枠|一般名義|一般|再販|先行抽選|先行先着|最速先行|先行|"
    r"[0-9一二三]次(?:先行|抽選|募集)?|二次|抽選申し?込み?|抽選|先着取得|先着|チケット|チケ発|発券|未使用|使用済み?|申し?込み?開始|申込受付|受付期間|"
    r"申し?込み?|応募|プレ枠同士|プレ同士|プレ枠|プレミアム枠|名義|会員登録|新規会員|既存会員|会員|既存|新規|登録|"
    r"作品通し|作品ごと|単発|長期|短期|優先|希望|のみ|限定|可能|同士|相互協力|相互|協力|求む|"
    r"詳細未定|未定|予定|予想|確定|公開日|公開|開催|発売|クレカ決済|クレカ|コンビニ決済|カード払い|決済|入金|"
    r"出演日|日程未定|日程|全日|各日|昼公演|夜公演|画像参照|新作|新春|御礼|記念|大ヒット|以降|以前|中旬|上旬|下旬|"
    r"枠|その他|少数|複数|多数|若干|端末|ご入用の方|の方|できる方|出来る方|いただける方|頂ける方|して|ください|下さい"
)
COND_STANDALONE = (
    r"可|不可|OK|ok|🉑|プレ|プレミアム|求|譲|交換|U\d{2}|学生|社会人|女性|男性|成人|大人|子供|昼|夜|部|回|方|"
    r"他|ほか|等|など|etc|含む|頃|末|上記|下記|最後の|最後|大阪|東京|名古屋|福岡|札幌|沖縄|京都|神戸|横浜|仙台|広島|全国|都内|"
    r"媒体|画像|参照|添付|ALT|詳細|ゲスト|非会員|有料|無料|FC|ファンクラブ|出演|主演|流し|コンビニ|"
    r"または|もしくは|又は|or|OR|and|&|＆"
)
COND_RE = re.compile(COND_ANYWHERE + "|" + standalone(COND_STANDALONE), re.I)

# 日付・時刻
DATE_PATTERNS = [
    r"(?:20)?\d{2}\s*[./年]\s*\d{1,2}\s*[./月]\s*\d{1,2}\s*日?",  # 2026.12/28 2027年3月5日
    r"(?:20)?\d{2}年\s*\d{1,2}\s*月",  # 2027年3月
    r"\d{1,2}\s*月\s*\d{1,2}\s*日",
    r"\d{1,2}\s*/\s*\d{1,2}(?:\s*[.・,、]\s*\d{1,2})*",  # 1/16.17
    r"\d{1,2}\s*[~〜～\-]\s*\d{1,2}\s*月",
    r"\d{1,2}\s*月",
    r"\d{1,2}\s*日(?:〆|締切|まで)?",
    r"20\d{2}\s*年?",
    r"\d{2}年",
    r"\d{2}\.\d{1,2}(?:\s*[\-~〜]\s*\d{1,2})?",  # 27.4-6
    r"\(\s*[月火水木金土日祝]\s*\)",
    r"[月火水木金土日]曜日?",
    r"\d{1,2}\s*[:：]\s*\d{2}\s*[~〜～\-]?",
    r"\d{1,2}\s*時\s*[~〜～\-]?",
    r"(?:AM|PM|午前|午後|夕方)\s*\d{0,2}",
    r"本日|明日|今日|来年|来夏|今年|今冬|今春|来春|年末|年始|年明け|正午|午前中",
    standalone(r"春|夏|秋|冬|朝"),
]
DATE_RE = re.compile("|".join(DATE_PATTERNS), re.I)
# 「日付がある」ことの根拠として数える日付表現（単なる「本日」等は根拠にしない）
DATE_EVIDENCE_RE = re.compile(r"\d{1,2}\s*/\s*\d{1,2}|\d{1,2}\s*月|20\d{2}|\d{2}年|\d{2}\.\d{1,2}")

DEADLINE_RE = re.compile(
    r"(?:(?:申込|申し込み|受付)?(?:締め?切り?|〆切?|〆)\s*[:：]?\s*(\d{1,2}\s*[/月]\s*\d{1,2}日?)"
    r"|(\d{1,2}\s*[/月]\s*\d{1,2}日?)(?:\s*\([^)]{1,3}\))?\s*(?:\d{1,2}[:：]\d{2})?\s*(?:まで|迄)?\s*(?:締め?切り?|〆切?|〆)"
    r"|(\d{1,2})日\s*(?:申込)?(?:締め?切り?|〆切?|〆)"
    r"|(本日|明日)\s*(?:申込)?(?:締め?切り?|〆切?|〆))"
)

VENUE_RE = re.compile(r"[\w\u3040-\u30ff\u4e00-\u9fff]{1,12}(?:ホール|アリーナ|ドーム|劇場|シアター|会館|スタジアム|ガーデン|国際フォーラム|武道館|明治座|帝国劇場|御園座)")

# 金額
AMOUNT_RE = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(万円?|円)?")
LABEL_RE = re.compile(r"(申し?込み?時?|申込時|応募時?|落選時?|当選時?|取得時?|使用時|早番入金時|早番)")
APPLY_LABELS = ("申", "応", "落")

# 定型文・指示文の目印（【求】の後ろに続く散文を切り落とす）
PROSE_RE = re.compile(
    r"ご対応|迅速|お願い|ください|下さい|ます|です|DM|dm|ＤＭ|いいね|♡|リプ|ご連絡|お心当たり|お心あたり|心当たり|"
    r"ご協力|ご希望|お気軽|お声|反応|フォロー|詳細は|詳細を|明記|記載の上|。"
)

SIDE_OFFER_RE = re.compile(r"協力(?:いた|致)します|協力(?:でき|可能|可)(?:ます|です)|協力します|お手伝い(?:します|いたします)")
SIDE_ASK_RE = re.compile(r"探して|募集|求めて|いただける|頂ける|して(?:くださる|くれる)|いただけ|頂け|お願い")

QIU_RE = re.compile(r"[【\[［〖〔(（]\s*求\s*[】\]］〗〕)）]|(?:(?<=\s)|^)求\s*(?:[:：｜|→⌇）)>＞]|➡️?|⇒)?\s*(?=\S)")
YUZU_RE = re.compile(r"[【\[［〖〔(（]\s*[譲讓穣]\s*[】\]］〗〕)）]|(?:(?<=\s)|^)[譲讓穣]\s*(?:[:：｜|→⌇）)>＞]|➡️?|⇒)?\s*(?=\S)")

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
KEYCAP_RE = re.compile(r"([1-9])\ufe0f?\u20e3")

BRACKET_RE = re.compile(r"[「『〈《\"“]\s*([^」』〉》\"”]{1,60}?)\s*[」』〉》\"”]")

EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u2300-\u23FF\uFE0F\u200D\u2190-\u21FF\u25A0-\u25FF\u3030\u303D\u3297\u3299]+"
)


def nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s)


# ---------------------------------------------------------------------------
# 前処理
# ---------------------------------------------------------------------------

_SEP_CHARS = "/／._!・|"


def unobfuscate(s: str) -> str:
    """「長/尾/謙/杜」「P.R.ISM」「長i尾謙杜」のような検索避けの区切りを取り除く。"""
    # 漢字に挟まれた半角英小文字1字（長i尾謙杜 → 長尾謙杜）
    s = re.sub(r"(?<=[\u4e00-\u9fff])[a-z](?=[\u4e00-\u9fff])", "", s)
    # 区切り文字で 1〜2 文字ずつ刻まれている並び
    pat = re.compile(r"(?:[^\s%s]{1,3}\s?[%s]{1,2}\s?){2,}[^\s%s]{1,3}" % ((re.escape(_SEP_CHARS),) * 3))

    def fix(m: re.Match) -> str:
        t = m.group(0)
        if re.search(r"\d\s?[/.]\s?\d", t):  # 日付は触らない
            return t
        return re.sub(r"\s?[%s]{1,2}\s?" % re.escape(_SEP_CHARS), "", t)

    s = pat.sub(fix, s)
    # 2文字以下の断片が区切られている（髙//橋 など）
    s = re.sub(r"(?<=[\u4e00-\u9fff])[/／._](?=[\u4e00-\u9fff])", "", s)
    return s


def split_sections(text: str):
    """本文から【求】部分と【譲】部分を取り出す。求が無ければ None。"""
    t = text
    q = QIU_RE.search(t)
    if not q:
        return None, None, t
    # 譲の位置
    ys = [m for m in YUZU_RE.finditer(t)]
    y_after = next((m for m in ys if m.start() >= q.end()), None)
    y_before = next((m for m in reversed(ys) if m.start() < q.start()), None)
    qiu_end = y_after.start() if y_after else len(t)
    qiu = t[q.end():qiu_end]
    if y_after:
        nq = QIU_RE.search(t, y_after.end())
        yuzu = t[y_after.end(): nq.start() if nq else len(t)]
    elif y_before:
        yuzu = t[y_before.end(): q.start()]
    else:
        yuzu = ""
    head = t[: min(q.start(), y_before.start() if y_before else q.start())]
    qiu = qiu.split("#")[0]
    yuzu = yuzu.split("#")[0]
    return qiu, yuzu, head


def cut_prose(sec: str) -> str:
    """【求】の後ろに続く定型文・DM指示などの散文行を切り落とす。"""
    lines = re.split(r"\s{2,}|\n", sec)
    keep = []
    for i, ln in enumerate(lines):
        ln = ln.strip()
        if not ln:
            continue
        if PROSE_RE.search(ln):
            # 行頭に項目があり後ろに散文が続く場合は、散文の手前まで残す
            m = PROSE_RE.search(ln)
            pre = ln[: m.start()]
            # 「お心当たり〜」等の手前で句点や空白で区切られている部分だけ残す
            pre = re.split(r"[。!！]", pre)[0]
            if " " in pre.strip() and re.search(r"[ぁ-ん]", pre.strip().split(" ")[-1]):
                pre = pre.strip().rsplit(" ", 1)[0]
            if keep and len(pre) < 2:
                break
            if pre.strip():
                keep.append(pre.strip())
            break
        keep.append(ln)
    return "  ".join(keep)


def split_numbered(sec: str):
    """①②… / 1️⃣ / 1 2 3 / ・ などの番号付き列挙を項目ごとに分割する。"""
    s = KEYCAP_RE.sub(lambda m: CIRCLED[int(m.group(1)) - 1], sec)
    if any(c in s for c in CIRCLED):
        parts = re.split("[" + CIRCLED + "]", s)
        return [p for p in parts if p.strip()]
    # 「1映画… 2舞台…」形式：1,2(,3…) が順番に現れるときだけ分割
    cands = [m for m in re.finditer(r"(?:(?<=\s)|^|(?<=[>＞]))([1-9])(?=[^\d/.:月年日時部枚名回列端]|\.\s)", s)]
    seq = []
    want = 1
    for m in cands:
        if int(m.group(1)) == want:
            seq.append(m)
            want += 1
    if len(seq) >= 2:
        parts = []
        for i, m in enumerate(seq):
            end = seq[i + 1].start() if i + 1 < len(seq) else len(s)
            parts.append(s[m.end(): end].lstrip(". "))
        pre = s[: seq[0].start()]
        if pre.strip():
            parts = [pre + " " + parts[0]] + parts[1:] if not re.search(r"\w{2,}", pre) else [pre] + parts
        return [p for p in parts if p.strip()]
    # 行頭の・ / ⭐️ などの箇条書き
    if re.search(r"(?:^|\s)[・●◯○◎■□▶︎▷★☆]\s*\S", s):
        parts = re.split(r"(?:^|\s)[・●◯○◎■□▶︎▷★☆]\s*", s)
        parts = [p for p in parts if p.strip()]
        if len(parts) >= 2:
            return parts
    return [s]


SEGMENT_SPLIT_RE = re.compile(r"\s*(?:[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u2300-\u23FF]\ufe0f?|[、,，>＞→]|(?<!\d)[/／]|[/／](?!\d)|(?<=\s)(?:or|OR|または|もしくは|又は|or)(?=\s)|(?<=[^\sA-Za-z])or(?=[^\sA-Za-z])|もしくは|または|又は)\s*")


# ---------------------------------------------------------------------------
# 項目の解析
# ---------------------------------------------------------------------------

def strip_attrs(s: str, info: dict) -> str:
    """属性語を取り除き、核を返す。取り除いた属性は info に記録する。"""
    for rx, name in PLAYGUIDE_RES:
        if name is None and rx.pattern.startswith("ぴあ(?:ふぇす"):
            continue
        for m in rx.finditer(s):
            if name:
                info["guides"].append(name)
        s = rx.sub(" ", s)
    # 締切
    for m in DEADLINE_RE.finditer(s):
        d = next((g for g in m.groups() if g), None)
        if d:
            info["deadlines"].append(_fmt_date(d))
    s = DEADLINE_RE.sub(" ", s)
    s = re.sub(r"(?:申込|申し込み)?(?:締め?切り?|〆切?|〆)", " ", s)
    # 金額
    s = re.sub(r"(?:PayPay|paypay|Paypay|ペイペイ)\s*[\d.]*", " ", s)
    s = re.sub(r"[+＋]\s*[αaＡ]", " ", s)
    # 会場
    for m in VENUE_RE.finditer(s):
        info["venues"].append(m.group(0).strip())
    s = VENUE_RE.sub(" ", s)
    # 日付
    for m in DATE_RE.finditer(s):
        if DATE_EVIDENCE_RE.search(m.group(0)):
            tail = s[m.end(): m.end() + 4].strip()
            info["dates"].append(m.group(0).strip() + ("公開" if tail.startswith("公開") else ""))
    s = DATE_RE.sub(" ", s)
    # 種別語
    for label, rx in TYPE_RES:
        if rx.search(s):
            info["types"].append(label)
        s = rx.sub(" ", s)
    # 人名＋次回作/長期/作品通し
    for m in PERSON_KW_RE.finditer(s):
        info["person_kw"].append(_norm_person_kw(m.group(0)))
    s = PERSON_KW_RE.sub(" ", s)
    # 申込条件語
    for m in re.finditer(r"各種一般|プレ枠|一般|先着|抽選", s):
        info["conds"].append({"各種一般": "各種一般", "プレ枠": "プレ枠"}.get(m.group(0), m.group(0)))
    s = COND_RE.sub(" ", s)
    s = re.sub(r"(?<=[\u4e00-\u9fffー])の(?=\s|$)", " ", s)
    s = COND_RE.sub(" ", s)
    # 「〜系」はジャンル指定であって名前ではない
    s = re.sub(r"\S+系(?=\s|$)", " ", s)
    # 残った数字・記号
    s = EMOJI_RE.sub(" ", s)
    s = re.sub(r"[\d.]+\s*(?:枚|名|人|回線|端末|列|件|部)", " ", s)
    s = re.sub(standalone(r"\d+(?:\.\d+)?"), " ", s)
    s = re.sub(r"(?<=\S)[!！?？'’]+(?=\S)", "!", s)
    s = re.sub(r"[()（）\[\]［］【】〖〗{}<>＜＞※*＊~〜～\-‐–—:：;；,，、。・+＋=＝@＠%％#＃\"”`|｜⚠︎◎○◯●◆◇■□★☆♪♡♥☺︎]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    # 両端の助詞・つなぎ語
    s = re.sub(r"^(?:の|に|で|を|は|が|と|も|へ|から|まで|より)(?:\s+|(?=[\u4e00-\u9fff\u30a0-\u30ff]))", "", s)
    s = re.sub(r"(?<=\s)(?:の|に|で|を|は|が|と|も|へ)(?=[\u4e00-\u9fff\u30a0-\u30ff])", "", s)
    s = re.sub(r"\s+(?:の|に|で|を|は|が|と|も|へ|から|まで|より|さん|くん|君|ちゃん|様)$", "", s)
    # 1文字だけ残った断片（「新」「時」など）は核にしない
    toks = [t for t in s.split(" ") if len(NAME_CHAR_RE.findall(t)) >= 2 or re.search(r"[A-Za-z]", t)]
    toks = [t.strip("!！?？'’") for t in toks]
    return " ".join(toks).strip()


def _norm_person_kw(w: str) -> str:
    if w.startswith("次") or w in ("今作", "未決定次回作"):
        return "次回作"
    if w in ("作品通し",):
        return "作品通し"
    if w in ("長期",):
        return "長期"
    if w == "単発":
        return "単発"
    return "関連"


def _fmt_date(d: str) -> str:
    d = nfkc(d).replace(" ", "")
    if d in ("本日", "明日"):
        return d
    m = re.match(r"(\d{1,2})[/月](\d{1,2})", d)
    if m:
        return f"{int(m.group(1))}/{int(m.group(2))}"
    m = re.match(r"(\d{1,2})日?$", d)
    if m:
        return f"{int(m.group(1))}日"
    return d


NAME_CHAR_RE = re.compile(r"[A-Za-z\u30a0-\u30ff\u4e00-\u9fff々]")


def has_core(core: str, n: int = 2) -> bool:
    """核が固有名詞として成立する最低限の形をしているか（漢字・カタカナ・英字を n 字以上含む）。"""
    return len(NAME_CHAR_RE.findall(core)) >= n


def norm_simple(s: str) -> str:
    return re.sub(r"[\s!！?？'’・]+", "", nfkc(s)).lower()


# 「」括りでない核は、固有名詞として成立する長さ（3字以上、うち漢字・カタカナ・英字2字以上）を求める
MIN_NAME_CHARS = 3


def analyze_segment(seg: str, ctx_types: list[str]):
    """1つの項目（区切り済み）を解析し、イベント名として成立すれば dict を返す。"""
    info = {"guides": [], "deadlines": [], "venues": [], "dates": [], "types": [], "person_kw": [], "conds": []}
    raw = seg.strip()
    brackets = [b.strip() for b in BRACKET_RE.findall(raw) if has_core(b)]
    # 括弧内の別名（例: 刀ミュ(ミュージカル刀剣乱舞)）
    aliases = []

    def paren_sub(m):
        inner = m.group(1)
        tmp = {"guides": [], "deadlines": [], "venues": [], "dates": [], "types": [], "person_kw": [], "conds": []}
        c = strip_attrs(inner, tmp)
        for k in info:
            info[k].extend(tmp[k])
        # 「刀ミュ(ミュージカル刀剣乱舞)」のように、括弧内が「種別語＋名前」だけなら別表記とみなす
        lead = re.match(r"\s*(?:%s)\s*" % "|".join(p for _, p in TYPE_WORDS), inner)
        if c and has_core(c, 3) and lead and norm_simple(inner[lead.end():]) == norm_simple(c):
            aliases.append(c)
        return " "

    work = BRACKET_RE.sub(lambda m: " " + m.group(1) + " " if not has_core(m.group(1)) else " ", raw)
    work = re.sub(r"[(（]([^()（）]{0,40})[)）]", paren_sub, work)
    rest = strip_attrs(work, info)
    if brackets:
        # 「」括りの作品名が核。括りの外に残った語（出演者名など）は補助情報
        cores = []
        for b in brackets:
            tmp = {"guides": [], "deadlines": [], "venues": [], "dates": [], "types": [], "person_kw": [], "conds": []}
            c = strip_attrs(b, tmp)
            for k in info:
                info[k].extend(tmp[k])
            if has_core(c):
                cores.append((c, b))
        if not cores:
            return []
        out = []
        for c, b in cores:
            out.append(_item(c, b, "work", info, aliases, outside=rest, evidence=["bracket"]))
        return out
    if not (has_core(rest) and len(re.sub(r"\s", "", rest)) >= MIN_NAME_CHARS):
        return []
    # ポジティブ条件: 種別語 / 日付・会場 / 人名＋キーワード のどれかが同じ項目内にある
    evidence = []
    if info["types"]:
        evidence.append("type")
    if info["dates"] or info["venues"]:
        evidence.append("date")
    if info["person_kw"] and _looks_like_person(rest):
        evidence.append("person")
    kind = "person" if ("person" in evidence and not info["types"]) else "work"
    return [_item(rest, raw, kind, info, aliases, evidence=evidence)]


def _looks_like_person(core: str) -> bool:
    c = core.replace(" ", "")
    # 人名・グループ名らしい短い固有名詞（漢字/カタカナ/英字主体で 2〜12 字）
    if not (2 <= len(c) <= 12):
        return False
    return len(NAME_CHAR_RE.findall(c)) >= max(2, int(len(c) * 0.7))


def _item(core, raw, kind, info, aliases, outside="", evidence=None):
    return {
        "core": core,
        "raw": raw.strip(),
        "kind": kind,
        "aliases": list(aliases),
        "guides": sorted(set(info["guides"])),
        "deadlines": list(dict.fromkeys(info["deadlines"])),
        "dates": list(dict.fromkeys(info["dates"])),
        "venues": list(dict.fromkeys(info["venues"])),
        "types": list(dict.fromkeys(info["types"])),
        "person_kw": list(dict.fromkeys(info["person_kw"])),
        "conds": list(dict.fromkeys(info["conds"])),
        "outside": outside,
        "evidence": list(evidence or []),
    }


def parse_amounts(yuzu: str):
    """【譲】から金額を「申込時」「当選時」「提示」ごとに取り出す（表記のまま）。"""
    s = nfkc(yuzu)
    s = re.sub(r"\d{1,2}\s*/\s*\d{1,2}", " ", s)  # 日付
    s = re.sub(r"\d+\s*(?:列目?|名義|枚|名|人|端末|回線|件|作品|公演|日|時|分|月|年|部|回|歳|代|垢|番|位|席|ブロ)", " ", s)
    s = re.sub(r"[A-Za-z_]+\d+", " ", s)  # ID 等
    s = re.sub(r"[uU]\d{2}", " ", s)
    out = {"apply": [], "win": [], "plain": []}
    label = None
    pos = 0
    tokens = []
    for m in LABEL_RE.finditer(s):
        tokens.append((m.start(), "label", m.group(0)))
    for m in AMOUNT_RE.finditer(s):
        tokens.append((m.start(), "amt", m))
    tokens.sort(key=lambda x: x[0])
    for _, kind, v in tokens:
        if kind == "label":
            label = "apply" if v.startswith(APPLY_LABELS) else "win"
            continue
        num, unit = v.group(1), v.group(2) or ""
        val = _amount_value(num, unit)
        if val is None:
            continue
        txt = num + ("万" if unit.startswith("万") else ("円" if unit == "円" else ""))
        out[label or "plain"].append({"text": txt, "value": val})
    return out


def _amount_value(num: str, unit: str):
    """並べ替え用の値（万円単位）。表示は元の表記を使う。"""
    try:
        v = float(num.replace(",", ""))
    except ValueError:
        return None
    if unit.startswith("万"):
        return v
    if unit == "円":
        return v / 10000.0
    if "." not in num and v >= 1000 and not (1900 <= v <= 2100) and not num.startswith("0"):
        return v / 10000.0
    if "." in num:
        return v if v <= 30 else None
    # 小数点のない整数は、円・万の単位が無ければ 1000 以上（例: 3000, 10,000）だけを金額とみなす。
    # 「1〜50番」「~100:」のような番号の範囲、「2027」のような年は金額ではない。
    return None


_CONT_START_RE = re.compile(
    r"^\s*(?:" + DATE_RE.pattern + r"|" + "|".join(p for p, _ in PLAYGUIDES) + r"|各種|一般|先行|抽選|先着|申込|申し込み|当選|[(（※])",
    re.I,
)


def _join_continuations(lines):
    """日付・申込先・条件で始まる行は前の行の続き（例: 「ユニ春!ライブ2027」「2/7 Aぇ! group」）。"""
    out = []
    for ln in lines:
        if out and _CONT_START_RE.match(ln):
            out[-1] = out[-1] + " " + ln
        else:
            out.append(ln)
    return out


def parse_post(text: str):
    """ポスト本文 → (items, amounts)。協力してほしい側でなければ items は空。"""
    t = nfkc(text.replace("\n", "  "))
    qiu, yuzu, head = split_sections(t)
    if qiu is None:
        return [], None
    # 「協力できます」側：見出しに協力の申し出があり、依頼の言い回しがない
    whole_head = head + " " + t[:80]
    if SIDE_OFFER_RE.search(whole_head) and not SIDE_ASK_RE.search(whole_head):
        return [], None
    raw_qiu = qiu
    # 番号の分割は NFKC 前の丸数字で行う必要があるので元テキストからも探す
    orig_q = QIU_RE.search(text.replace("\n", "  "))
    if orig_q:
        oy = YUZU_RE.search(text.replace("\n", "  "), orig_q.end())
        raw_qiu = text.replace("\n", "  ")[orig_q.end(): oy.start() if oy else None].split("#")[0]
    sec = cut_prose(raw_qiu)
    ctx_types = []
    items = []
    for part in split_numbered(sec):
        part = unobfuscate(nfkc(part))
        part = re.sub(r"\s{2,}", "  ", part)
        segs = [x for x in SEGMENT_SPLIT_RE.split(part) if x and x.strip()]
        # 区切り記号で分けた断片のうち核を持たない断片（属性だけ）は直前の項目の属性として扱う
        pending_attrs = []
        for seg in segs:
            for sub in _join_continuations(re.split(r"\s{2,}", seg)):
                res = analyze_segment(sub, ctx_types)
                if res:
                    items.extend(res)
                elif items:
                    # 属性だけの断片（例: 「ぴあ/ローチケ」）を直前の項目に付与
                    info = {"guides": [], "deadlines": [], "venues": [], "dates": [], "types": [], "person_kw": [], "conds": []}
                    strip_attrs(sub, info)
                    last = items[-1]
                    for k in ("guides", "deadlines", "dates", "venues", "types", "conds"):
                        for v in info[k]:
                            if v not in last[k]:
                                last[k].append(v)
                    last["guides"] = sorted(set(last["guides"]))
                else:
                    pending_attrs.append(sub)
        if pending_attrs and items:
            pass
    amounts = parse_amounts(yuzu or "")
    return items, amounts
