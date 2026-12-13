import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


CLEANER = Path(__file__).resolve().parents[1] / "clean_md.py"
FRAGMENT = """<ol><li>第一问<p>第一问的说明</p></li>
<li>第二问<ul><li>子项<ol><li><code>Slop</code> 孙项</li></ol></li>
<li>新子项<ul><li>中文孙项</li></ul></li>
<li>阈值 <span class="katex">p &lt; 0.05</span> 有效</li></ul></li></ol>
<p>中间的正文。</p><ol start="4"><li>第四问<ul><li>下级说明</li></ul></li></ol>"""
FLAT = (
    "1. 第一问\n第一问的说明\n2. 第二问\n* 子项\n1. CODE孙项\n"
    "* 新子项\n* 中文孙项\n* 阈值 $p < 0.05$ 有效\n中间的正文。\n4. 第四问\n* 下级说明\n"
).replace("CODE", chr(96) + "Slop" + chr(96) + " ")
EXPECTED = (
    "1. 第一问\n   第一问的说明\n2. 第二问\n    - 子项\n        1. CODE孙项\n"
    "    - 新子项\n        - 中文孙项\n    - 阈值 $p < 0.05$ 有效\n\n中间的正文。\n\n4. 第四问\n    - 下级说明\n"
).replace("CODE", chr(96) + "Slop" + chr(96) + " ")


def clipboard_html(fragment: str) -> bytes:
    header = "Version:1.0\r\nStartHTML:{:010}\r\nEndHTML:{:010}\r\nStartFragment:{:010}\r\nEndFragment:{:010}\r\n"
    prefix = "<html><body>片段外<!--StartFragment-->".encode()
    suffix = b"<!--EndFragment--></body></html>"
    html = fragment.encode()
    start_html = len(header.format(0, 0, 0, 0))
    start_fragment = start_html + len(prefix)
    end_fragment = start_fragment + len(html)
    return header.format(start_html, end_fragment + len(suffix), start_fragment, end_fragment).encode() + prefix + html + suffix + b"\0"


def clean_clipboard(text: str, fragment: str) -> str:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        source = root / "plain.md"
        result = root / "result.md"
        rich = root / "clipboard.html"
        source.write_text(text, encoding="utf-8")
        rich.write_bytes(clipboard_html(fragment))
        subprocess.run(
            [sys.executable, str(CLEANER), str(source), str(result), "--clipboard-html", str(rich), "--preserve-layout"],
            check=True,
            capture_output=True,
        )
        return result.read_text(encoding="utf-8-sig")


class ClipboardListsTest(unittest.TestCase):
    def test_restores_three_levels_numbers_and_continuation(self):
        self.assertEqual(clean_clipboard(FLAT, FRAGMENT), EXPECTED)
        self.assertEqual(clean_clipboard(EXPECTED, FRAGMENT), EXPECTED)

    def test_preserves_original_when_formats_disagree(self):
        mismatched = FLAT.replace("新子项", "其他内容")
        self.assertEqual(clean_clipboard(mismatched, FRAGMENT), mismatched)

    def test_recovers_browser_text_without_list_markers(self):
        fragment = "<ol start='4'><li>第四问<ul><li>下级说明<ol><li>孙项内容</li></ol></li></ul></li></ol>"
        result = clean_clipboard("第四问\n下级说明\n孙项内容\n", fragment)
        self.assertEqual(result, "4. 第四问\n    - 下级说明\n        1. 孙项内容\n")

    def test_keeps_distinct_numbered_lists_separate(self):
        fragment = "<ol><li>第一组<ul><li>下级说明</li></ul></li></ol><ol start='4'><li>第二组</li></ol>"
        result = clean_clipboard("1. 第一组\n* 下级说明\n4. 第二组\n", fragment)
        self.assertEqual(result, "1. 第一组\n    - 下级说明\n\n<!-- list break -->\n\n4. 第二组\n")
