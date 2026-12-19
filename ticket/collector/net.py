"""HTTP 取得（標準ライブラリのみ）。"""
from __future__ import annotations

import gzip
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
MAX_BYTES = 3_000_000


def fetch(url: str, timeout: float = 20, retries: int = 2) -> tuple[str, str]:
    """(最終URL, 本文) を返す。失敗時は例外。"""
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept-Language": "ja,en;q=0.8",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Encoding": "gzip, deflate",
            })
            with urllib.request.urlopen(req, timeout=timeout) as r:
                ctype = r.headers.get("Content-Type", "")
                if ctype and not re.search(r"html|xml|text", ctype):
                    raise ValueError("not html: " + ctype)
                raw = r.read(MAX_BYTES)
                enc = r.headers.get("Content-Encoding", "")
                if enc == "gzip":
                    raw = gzip.decompress(raw)
                elif enc == "deflate":
                    raw = zlib.decompress(raw)
                return r.geturl(), decode(raw, ctype)
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError, OSError) as e:
            last = e
            if isinstance(e, urllib.error.HTTPError) and e.code in (403, 404, 410):
                break
            time.sleep(1.5 * (i + 1))
    raise last  # type: ignore[misc]


def decode(raw: bytes, ctype: str = "") -> str:
    m = re.search(r"charset=([\w\-]+)", ctype or "", re.I)
    cands = []
    if m:
        cands.append(m.group(1))
    head = raw[:4000].decode("ascii", "ignore")
    m = re.search(r"<meta[^>]+charset=[\"']?([\w\-]+)", head, re.I)
    if m:
        cands.append(m.group(1))
    cands += ["utf-8", "cp932", "euc-jp"]
    for c in cands:
        try:
            return raw.decode(c.replace("shift_jis", "cp932").replace("Shift_JIS", "cp932"))
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", "replace")


def qs(url: str, **params) -> str:
    return url + "?" + urllib.parse.urlencode(params)
