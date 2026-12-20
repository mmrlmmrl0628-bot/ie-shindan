"""data/ 以下の JSON 保存。"""
from __future__ import annotations

import json
import os
import tempfile

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")

POSTS = "posts.json"            # 投稿（1週間分）
GROUPS = "groups.json"          # 表示用グループ一覧（ページが読む）
META = "meta.json"              # 最終更新時刻など
EVENT_INFO = "event_info.json"  # AI調査済み受付情報（setEventInfo で書き込み、約90日保持）
LOOKUP = "lookup_cache.json"    # 機械検索の結果キャッシュ
SEEN = "seen.json"              # グループの初登場時刻
REACHED = "reached.json"        # グループが表示件数（4件）に初めて届いた時刻


def path(name: str) -> str:
    return os.path.join(DATA_DIR, name)


def load(name: str, default):
    try:
        with open(path(name), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(name: str, obj, compact: bool = False):
    os.makedirs(DATA_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path(name))
