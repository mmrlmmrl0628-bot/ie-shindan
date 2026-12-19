"""掲載判定・分割・金額・集約のルールテスト（python -m unittest discover -s tests）。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collector.group import build_groups, latin_kana_aliases  # noqa: E402
from collector.parse import parse_post  # noqa: E402


def post(qiu, yuzu="当選時0.5"):
    return f"申込協力していただける方を探しております。  【求】{qiu}  【譲】{yuzu}  DMまでお願いします。 #チケット協力"


def groups_of(texts):
    entries = []
    for i, t in enumerate(texts):
        items, am = parse_post(t)
        for it in items:
            entries.append({"post": {"id": str(i), "text": t, "createdAt": i, "url": ""}, "item": it, "amounts": am})
    return build_groups(entries)


class DropExamples(unittest.TestCase):
    """仕様の「落ちる例」はカードにならない（どの項目もイベント名として成立しない）。"""

    DROPS = [
        "電話番号登録", "楽曲再生", "ポストへのいいね", "詳細はDMにて", "無限に求めてます", "LINE整理券",
        "ライブポケット コンビニ決済", "エムアイカード会員", "来年2月開催 生誕祭 12/21〆",
    ]

    def test_drops(self):
        for q in self.DROPS:
            with self.subTest(q=q):
                gs = groups_of([post(q)] * 5)
                self.assertEqual([], gs, q)


class KeepExamples(unittest.TestCase):
    KEEPS = {
        "映画「人生を変えたコント」": "人生を変えたコント",
        "舞台挨拶 VIVANT": "VIVANT",
        "ミュージカル 刀剣乱舞": "刀剣乱舞",
        "九条の大罪 1/8": "九条の大罪",
        "重岡大毅次回作": "重岡大毅",
        "ユニ春 2/7 Aぇ! group": "ユニ春",
    }

    def test_keeps(self):
        for q, name in self.KEEPS.items():
            with self.subTest(q=q):
                gs = groups_of([post(q)])
                self.assertEqual(1, len(gs), q)


class Split(unittest.TestCase):
    def test_numbered(self):
        items, _ = parse_post(post("①映画「ENJU エンジュ」 ②舞台「千と千尋の神隠し」"))
        self.assertEqual(["ENJU エンジュ", "千と千尋の神隠し"], [i["core"] for i in items])

    def test_numbered_plain_digits(self):
        items, _ = parse_post(post("1九条の大罪 2まだ見ぬ君へ 3松村北斗次回作"))
        self.assertEqual(3, len(items))


class Amounts(unittest.TestCase):
    def test_labels(self):
        _, am = parse_post(post("映画「X作品」", "申込時0.01/ 当選時0.3/(3列以内+1.0)"))
        self.assertEqual(["0.01"], [a["text"] for a in am["apply"]])
        self.assertEqual(["0.3", "1.0"], [a["text"] for a in am["win"]])

    def test_plain(self):
        _, am = parse_post(post("映画「X作品」", "0.05"))
        self.assertEqual(["0.05"], [a["text"] for a in am["plain"]])


class Merge(unittest.TestCase):
    def test_prism(self):
        gs = groups_of([post("PRISM プリズム 3/5公開"), post("映画「プリズム」"), post("映画『PRISM』髙橋海人 3/5公開"),
                        post("P.R.ISM プ.リズ.ム 3.5公開")])
        self.assertEqual(1, len(gs))
        self.assertEqual(4, len(gs[0]["entries"]))

    def test_fujiwara(self):
        gs = groups_of([post("藤原丈一郎長期or作品通し"), post("藤原丈一郎次回作 藤原丈一郎長期"), post("藤原丈一郎 作品通し")])
        self.assertEqual(1, len(gs))

    def test_touken(self):
        gs = groups_of([post("ミュージカル刀剣乱舞 2027年 4~6月新作本公演 ローチケ一般名義"),
                        post("ミュージカル刀剣乱舞(ローチケ) 2027年末 最後の大型ライブ"),
                        post("単発 刀ミュ(ミュージカル刀剣乱舞) 2027年4〜6月ミュージカル本公演"),
                        post("ミュージカル刀剣乱舞 2027年大型公演")])
        self.assertEqual(1, len(gs))

    def test_bone_song(self):
        gs = groups_of([post("12/18〜12/23 〆切 e+ 舞台 bone song 抽選申し込み"),
                        post("申し込み期間12/18〜12/23 〆切 舞台 bone song e+での抽選申し込み")])
        self.assertEqual(1, len(gs))

    def test_alias(self):
        self.assertTrue(latin_kana_aliases("ENJU エンジュ"))
        self.assertTrue(latin_kana_aliases("PRISM プリズム"))


class Side(unittest.TestCase):
    def test_offer_side_dropped(self):
        t = "チケット申し込み協力致します。  【譲】ぴあ、ローチケ  【求】PayPay (一般0.03~)  #チケット協力"
        self.assertEqual([], parse_post(t)[0])


if __name__ == "__main__":
    unittest.main()
