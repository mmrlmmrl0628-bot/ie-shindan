# チケット協力アプリ

X の「#チケット協力」の依頼ポスト（協力してほしい側）を Yahoo!リアルタイム検索から機械的に集め、同じ公演・作品ごとにまとめて表示する静的ページです。

## 構成
- `index.html` … 表示ページ（新着 / 人気 / 応募済）。`data/groups.json` を読み込みます。応募済はブラウザの localStorage に保存されます。
- `collector/` … 収集・解析・集約・申込先検索（Python 標準ライブラリのみ）
- `data/` … posts.json（1週間分）/ groups.json / meta.json / event_info.json（AI調査情報）/ lookup_cache.json / seen.json
- `../.github/workflows/ticket-collect.yml` … 毎日 9:00・18:00（JST）に収集してデータをコミット

## 使い方
```
cd ticket
python3 -m collector.collect               # 収集＋集約＋申込先検索
python3 -m collector.collect --no-fetch    # 収集せず再集約
python3 -m collector.set_event_info --list # グループキー一覧
python3 -m collector.set_event_info --name "ENJU" --link "ぴあ=https://..." \
    --official https://... --period "1/10(土)〜1/15(木)" --announce "1/18(日)"
python3 -m collector.set_event_info --key <key> --delete
python3 -m unittest discover -s tests
```
