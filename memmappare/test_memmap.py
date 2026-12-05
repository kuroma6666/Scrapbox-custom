"""実行: python -m unittest（svgwrite と PyYAML が要る）"""
import http.client
import io
import os
import sys
import unittest
from unittest import mock
from urllib.error import URLError

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "api"))
import memmap


def to_map(text):
    return memmap.table_to_map(("\ufeff" + text).encode("utf-8"))


class TableTest(unittest.TestCase):
    def test_size_column(self):
        self.assertEqual(
            to_map("アドレス,サイズ,名前,備考\n0x0000,16KB,ROM,読み出し専用\n`0x4000`,0x8000,[RAM],\n"),
            [{"address": 0, "size": 0x4000, "id": "ROM", "name": "ROM", "flags": ""},
             {"address": 0x4000, "size": 0x8000, "id": "RAM", "name": "RAM", "flags": ""}])

    def test_strip_markup(self):
        for text, plain in (("UART[0]", "UART[0]"), ("`UART[0]`", "UART[0]"), ("[[RAM]]", "RAM"), ("[A] と [B]", "[A] と [B]")):
            self.assertEqual(memmap.strip_markup(text), plain)

    def test_end_column_is_inclusive(self):
        self.assertEqual(to_map("開始,終了,領域\n0x0000,0x3FFF,ROM\n")[0]["size"], 0x4000)

    def test_sizes(self):
        for text, size in (("4096", 4096), ("1,024", 1024), ("64 KiB", 65536), ("2M", 2 << 20), ("0x10", 16)):
            self.assertEqual(memmap.parse_size(text), size, text)

    def test_rows_are_sorted_by_address(self):
        names = [s["name"] for s in to_map("アドレス,サイズ,名前\n0x2000,1K,IO\n0x1000,1K,RAM\n0x0,1K,ROM\n")]
        self.assertEqual(names, ["ROM", "RAM", "IO"])

    def test_space_separated_table(self):
        # 空のセルは詰まるので、備考がフラグの列に入る。フラグの語でなければ無視する
        sections = to_map("アドレス       サイズ  名前    フラグ  備考\n0x0     64KB    Boot ROM             起動コード\n"
                          "0x10000     0xFFE8000       空き    break\n")
        self.assertEqual([(s["size"], s["name"], s["flags"]) for s in sections],
                         [(0x10000, "Boot ROM", ""), (0xFFE8000, "空き", "break")])
        # タブの行と空白の行が混ざった表
        sections = to_map("アドレス       サイズ  名前    フラグ  備考\n0x0,64KB,ROM,起動コード\n0x10000     32KB    RAM     grows-up,,,\n")
        self.assertEqual([(s["name"], s["flags"]) for s in sections], [("ROM", ""), ("RAM", "grows-up")])
        with self.assertRaisesRegex(ValueError, "2 つ以上の空白"):
            to_map("アドレス サイズ 名前\n0x0 1K ROM\n")

    def test_errors(self):
        for text in ("項目,内容\na,b\n", "アドレス,サイズ,名前\n8000,1K,ROM\n", "アドレス,サイズ,名前\n0x0,大,ROM\n",
                     "アドレス,サイズ,名前\n,1K,ROM\n", "アドレス,サイズ,名前\n", "開始,終了,名前\n0x10,0x0,ROM\n", ""):
            with self.assertRaises(ValueError, msg=text):
                to_map(text)

    def test_render_with_and_without_settings(self):
        table = "アドレス,サイズ,名前,フラグ\n0x0,4K,ROM,\n0x1000,1M,空き,break\n0x101000,4K,RAM,grows-up\n".encode("utf-8")
        yaml = "size: [500, 600]\nmap: [{address: 0, size: 1, id: old}]\n".encode("utf-8")
        with mock.patch.object(memmap, "fetch", side_effect=lambda kind, page, name: table if kind == "table" else yaml):
            for name, width in (("", "400"), ("memmap.yaml", "500")):
                svg = memmap.render(memmap.load("p", "地図", name)).decode("utf-8")
                self.assertIn('width="%s"' % width, svg)
                self.assertIn(">地図<", svg)
                self.assertIn(">RAM<", svg)
                self.assertNotIn(">old<", svg)


def get(path):
    """do_GET をソケット無しで呼び、応答のバイト列を返す。"""
    h = memmap.handler.__new__(memmap.handler)
    h.path, h.command, h.requestline, h.request_version = path, "GET", "GET %s HTTP/1.1" % path, "HTTP/1.1"
    h.client_address, h.wfile = ("127.0.0.1", 0), io.BytesIO()
    with mock.patch.object(h, "log_message"):
        h.do_GET()
    return h.wfile.getvalue()


class HandlerTest(unittest.TestCase):
    def test_fetch_errors_become_error_svg(self):
        for exc in (TimeoutError("timed out"), ConnectionResetError("reset"), http.client.IncompleteRead(b"x", 3),
                    URLError("down"), ValueError("bad")):
            with self.subTest(exc=type(exc).__name__), mock.patch.object(memmap, "fetch", side_effect=exc):
                head, _, body = get("/svg?page=p&table=t").partition(b"\r\n\r\n")
                self.assertEqual(head.split(b"\r\n")[0].split()[1], b"200", head)
                self.assertIn(b"Content-Type: image/svg+xml; charset=utf-8", head)
                self.assertTrue(body.startswith(b"<svg"), body)
                self.assertIn("エラー: ".encode("utf-8"), body)

    def test_unreadable_csv_becomes_error_svg(self):
        # 引用符の外に \r だけがあると、csv.reader は csv.Error（ValueError の子ではない）を出す
        with mock.patch.object(memmap, "fetch", return_value=b"a\rb\tc\n"):
            head, _, body = get("/svg?page=p&table=t").partition(b"\r\n\r\n")
        self.assertEqual(head.split(b"\r\n")[0].split()[1], b"200", head)
        self.assertTrue(body.startswith(b"<svg"), body)
        self.assertIn("エラー: 表を読めません".encode("utf-8"), body)


if __name__ == "__main__":
    unittest.main()
