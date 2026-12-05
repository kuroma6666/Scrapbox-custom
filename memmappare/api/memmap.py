"""Cosense の表かコードブロックの YAML を、LinkerScope でメモリマップの SVG にして返す。

GET /api/memmap?page=<ページ名>&file=<コードブロックの名前>
GET /api/memmap?page=<ページ名>&table=<表の名前>[&file=<コードブロックの名前>]
YAML は LinkerScope の map（map:）と設定（areas: など）を 1 つにまとめたもの。
table を指定すると、map: は表から作り、YAML からは設定だけを使う。
"""
import csv
import html
import http.client
import io
import os
import re
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request, urlopen

import yaml

PROJECT = os.environ.get("COSENSE_PROJECT", "kuroma6666")  # 読むプロジェクトは固定する
TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "linkerscope", "linkerscope.py")
MAX_BYTES = 64 * 1024
TIMEOUT_SEC = 8
COLUMNS = {  # 表の見出しと、その列の意味。ここに無い見出しの列は読まない
    "アドレス": "address", "開始": "address", "address": "address", "start": "address",
    "終了": "end", "end": "end",
    "サイズ": "size", "size": "size",
    "名前": "name", "領域": "name", "name": "name",
    "フラグ": "flags", "flags": "flags",
}
FLAGS = {"break", "hidden", "grows-up", "grows-down"}
UNITS = {"": 1, "K": 1 << 10, "M": 1 << 20, "G": 1 << 30}


def fetch(kind, page, name):
    """kind は Cosense の API の種類（code か table）。"""
    url = "https://scrapbox.io/api/%s/%s/%s/%s" % (
        kind, PROJECT, quote(page.replace(" ", "_"), safe=""), quote(name, safe=""))
    with urlopen(Request(url, headers={"User-Agent": "cosense-memmap/1.0"}), timeout=TIMEOUT_SEC) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("%s が大きすぎます（上限 64 KiB）" % ("表" if kind == "table" else "YAML"))
    return data


def split_row(row):
    """タブが空白に変わった行を、2 つ以上続く空白で列に分ける。空白 1 つは名前の一部として残す。"""
    return re.split(r"\s{2,}", row[0].strip()) if row and not any(row[1:]) else row


def strip_markup(cell):
    """セル全体を囲むリンクとコードの記法を外す。UART[0] のような括弧は残す。"""
    return re.sub(r"^(?:`([^`]*)`|\[\[([^\[\]]*)\]\]|\[([^\[\]]*)\])$", r"\1\2\3", cell.strip())


def parse_address(text):
    if not re.fullmatch(r"0[xX][0-9a-fA-F_]+|0", text):  # 0x の無い 8000 は 10 進か 16 進か決められない
        raise ValueError("アドレスは 0x で始めてください: %s" % text)
    return int(text, 16)


def parse_size(text):
    m = re.fullmatch(r"(0x[0-9a-fA-F_]+|[0-9][0-9_,]*)\s*(?:([KMG])i?)?B?", text, re.IGNORECASE | re.ASCII)
    if not m:
        raise ValueError("サイズを読めません: %s" % text)
    number = int(m[1], 16) if m[1][:2].lower() == "0x" else int(m[1].replace(",", "").replace("_", ""))
    return number * UNITS[(m[2] or "").upper()]


def table_to_map(data):
    """Cosense の表の CSV を、LinkerScope の map: のリストにする。"""
    try:
        rows = [[strip_markup(c) for c in split_row(row)] for row in csv.reader(io.StringIO(data.decode("utf-8-sig")))]
    except csv.Error as e:  # 引用符の外に改行文字の \r だけがあるときなど。do_GET が捕まえる ValueError にする
        raise ValueError("表を読めません: %s" % e)
    if rows and len(rows[0]) == 1:
        raise ValueError("表のセルを、タブか 2 つ以上の空白で区切ってください")
    keys = [COLUMNS.get(h.lower()) for h in rows[0]] if rows else []
    if "address" not in keys or "name" not in keys or not {"end", "size"} & set(keys):
        raise ValueError("表の見出しに「アドレス」「名前」と、「サイズ」か「終了」が要ります")
    sections = []
    for row in rows[1:]:
        cell = {k: v for k, v in zip(keys, row) if k and v}
        if not cell:
            continue
        if "address" not in cell or not {"end", "size"} & set(cell):
            raise ValueError("アドレスかサイズの無い行があります: %s" % " ".join(row))
        address = parse_address(cell["address"])
        size = parse_size(cell["size"]) if "size" in cell else parse_address(cell["end"]) - address + 1
        if size <= 0:
            raise ValueError("サイズが 0 以下の行があります: %s" % " ".join(row))
        name = cell.get("name", hex(address))
        sections.append({"address": address, "size": size, "id": name, "name": name,
                         "flags": " ".join(w for w in cell.get("flags", "").split() if w in FLAGS)})
    if not sections:
        raise ValueError("表に領域の行がありません")
    return sorted(sections, key=lambda s: s["address"])  # LinkerScope の break はアドレス順を前提にする


def load(page, table, name):
    """LinkerScope に渡す YAML を作る。"""
    if not table:
        return fetch("code", page, name)
    sections = table_to_map(fetch("table", page, table + ".csv"))
    try:
        conf = yaml.safe_load(fetch("code", page, name)) if name else {}
    except yaml.YAMLError as e:
        raise ValueError("YAML を読めません: %s" % " ".join(str(e).split()))
    if not isinstance(conf or {}, dict):
        raise ValueError("YAML の最上位は「キー: 値」の形で書いてください")
    conf = {"areas": [{"area": {"title": table}}], **(conf or {}), "map": sections}
    return yaml.safe_dump(conf, allow_unicode=True).encode("utf-8")


def render(data):
    with tempfile.TemporaryDirectory() as d:
        src, out = os.path.join(d, "map.yaml"), os.path.join(d, "map.svg")
        with open(src, "wb") as f:
            f.write(data)
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if p), PYTHONUTF8="1")
        r = subprocess.run([sys.executable, TOOL, src, "-c", src, "-o", out], cwd=d, env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_SEC)
        if not os.path.exists(out):
            lines = (r.stderr or r.stdout).strip().splitlines()
            raise ValueError(lines[-1].replace(d, "") if lines else "SVG を作れませんでした")
        with open(out, "rb") as f:
            return f.read()


def error_svg(message):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="900" height="60">'
            '<rect width="100%%" height="100%%" fill="#fff3f3"/>'
            '<text x="12" y="36" font-size="15" fill="#a00">%s</text></svg>' % html.escape(message[:160])).encode("utf-8")


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        q = parse_qs(urlsplit(self.path).query)
        try:
            page, table, name = (q.get(k, [""])[0] for k in ("page", "table", "file"))
            if page and (table or name):
                body = render(load(page, table, name))
            else:
                body = error_svg("page と、file か table を指定してください")
        except subprocess.TimeoutExpired:
            body = error_svg("時間内に描画できませんでした")
        except (OSError, ValueError, http.client.HTTPException) as e:  # URLError とタイムアウトは OSError の一種
            body = error_svg("エラー: %s" % e)
        # 画像は 200 で返さないと、エラーの文が表示されない
        self.send_response(200)
        self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
        self.send_header("Cache-Control", "public, max-age=60")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
