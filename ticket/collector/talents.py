"""ジャニーズ（STARTO ENTERTAINMENT）のグループ名・メンバー名の辞書。

「ジャニーズ」欄の判定に使う。グループ名・フルネームで照合する（norm_key で空白・記号・髙/高の違いをならす）。
所属の変更があったときはここを直す。
"""
from __future__ import annotations

GROUPS = {
    "嵐": ["大野智", "櫻井翔", "相葉雅紀", "二宮和也", "松本潤"],
    "DOMOTO": ["堂本光一", "堂本剛"],
    "NEWS": ["小山慶一郎", "加藤シゲアキ", "増田貴久"],
    "SUPER EIGHT": ["横山裕", "村上信五", "丸山隆平", "安田章大", "大倉忠義"],
    "Hey! Say! JUMP": ["山田涼介", "知念侑李", "中島裕翔", "有岡大貴", "高木雄也", "伊野尾慧", "八乙女光", "薮宏太"],
    "Kis-My-Ft2": ["藤ヶ谷太輔", "玉森裕太", "宮田俊哉", "横尾渉", "二階堂高嗣", "千賀健永"],
    "A.B.C-Z": ["戸塚祥太", "塚田僚一", "橋本良亮", "五関晃一"],
    "timelesz": ["菊池風磨", "佐藤勝利", "松島聡", "寺西拓人", "原嘉孝", "橋本将生", "猪俣周杜", "篠塚大輝"],
    "WEST.": ["重岡大毅", "桐山照史", "中間淳太", "神山智洋", "藤井流星", "濵田崇裕", "小瀧望"],
    "King & Prince": ["永瀬廉", "髙橋海人"],
    "SixTONES": ["ジェシー", "京本大我", "松村北斗", "髙地優吾", "森本慎太郎", "田中樹"],
    "Snow Man": ["岩本照", "深澤辰哉", "ラウール", "渡辺翔太", "向井康二", "阿部亮平", "目黒蓮", "宮舘涼太", "佐久間大介"],
    "なにわ男子": ["西畑大吾", "大西流星", "道枝駿佑", "高橋恭平", "長尾謙杜", "藤原丈一郎", "大橋和也"],
    "Travis Japan": ["宮近海斗", "中村海人", "七五三掛龍也", "川島如恵留", "吉澤閑也", "松田元太", "松倉海斗"],
    "Aぇ! group": ["正門良規", "末澤誠也", "草間リチャード敬太", "小島健", "佐野晶哉"],
    "ACEes": ["作間龍斗", "浮所飛貴", "那須雄登", "佐藤龍我", "深田竜生"],
    "KEY TO LIT": ["井上瑞稀", "猪狩蒼弥", "中村嶺亜", "岩崎大昇", "佐々木大光"],
    "KAT-TUN": ["亀梨和也", "中丸雄一", "上田竜也"],
    "": ["生田斗真", "風間俊介", "嶋崎斗亜", "西村拓哉", "大西風雅"],
}

# グループ名の別表記（短すぎて誤一致しやすいもの〈嵐・スノ・スト等〉は入れない）
GROUP_ALIASES = {
    "SUPER EIGHT": ["関ジャニ", "関ジャニ∞"],
    "Hey! Say! JUMP": ["HeySayJUMP"],
    "Kis-My-Ft2": ["キスマイ"],
    "timelesz": ["タイムレス"],
    "WEST.": ["ジャニーズWEST", "ジャニスト"],
    "King & Prince": ["キンプリ", "King&Prince"],
    "SixTONES": ["ストーンズ"],
    "Snow Man": ["SnowMan", "スノーマン"],
    "なにわ男子": [],
    "Travis Japan": ["トラジャ", "TravisJapan"],
    "Aぇ! group": ["Aぇgroup"],
    "ACEes": [],
    "KEY TO LIT": ["KEYTOLIT"],
    "DOMOTO": ["KinKiKids", "キンキキッズ"],
}
# 愛称（フルネーム以外でよく書かれるもの）
NICKNAMES = {"佐久間くん": "佐久間大介", "さっくん": "佐久間大介", "めめ": "目黒蓮", "ラウ": "ラウール"}
GENERIC = ["ジャニーズ", "STARTO", "ジャニーズJr", "ジュニア"]


def _build():
    from .group import norm_key
    table = []  # (key, 表示名)
    for g, members in GROUPS.items():
        if g and g not in ("嵐", "NEWS"):
            table.append((norm_key(g), g))
        for a in GROUP_ALIASES.get(g, []):
            table.append((norm_key(a), g))
        for m in members:
            table.append((norm_key(m), m))
    for a, m in NICKNAMES.items():
        if len(a) >= 3:
            table.append((norm_key(a), m))
    for w in GENERIC:
        table.append((norm_key(w), "ジャニーズ"))
    table.sort(key=lambda x: -len(x[0]))
    return table


_TABLE = None


def find_talents(text: str) -> list[str]:
    """テキスト中のタレント・グループ名（表示名）を返す。"""
    global _TABLE
    from .group import norm_key
    if _TABLE is None:
        _TABLE = _build()
    t = norm_key(text)
    out = []
    for k, name in _TABLE:
        if k and k in t and name not in out:
            out.append(name)
            t = t.replace(k, " ")
    return out
