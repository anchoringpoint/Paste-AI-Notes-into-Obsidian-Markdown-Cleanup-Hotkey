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


def clean_clipboard(text: str, fragment: str | None, *, preserve_layout: bool = True) -> str:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        source = root / "plain.md"
        result = root / "result.md"
        source.write_bytes(text.encode("utf-8"))
        command = [sys.executable, str(CLEANER), str(source), str(result)]
        if preserve_layout:
            command.append("--preserve-layout")
        if fragment is not None:
            rich = root / "clipboard.html"
            rich.write_bytes(clipboard_html(fragment))
            command.extend(["--clipboard-html", str(rich)])
        subprocess.run(
            command,
            check=True,
            capture_output=True,
        )
        return result.read_text(encoding="utf-8-sig")


class ClipboardListsTest(unittest.TestCase):
    def test_removes_only_the_outer_fence_of_a_mermaid_diagram(self):
        diagram = "```mermaid\nflowchart TD\n    A[合并去重] --> B[提取候选权重子矩阵]\n    style B fill:#c8e6c9\n```"
        source = f"反向传播。\n\n````\n{diagram}\n````\n\n矩阵运算。\n"
        expected = f"反向传播。\n\n{diagram}\n\n矩阵运算。\n"
        self.assertEqual(clean_clipboard(source, None), expected)
        self.assertEqual(clean_clipboard(expected, None), expected)
        self.assertEqual(clean_clipboard(source, None, preserve_layout=False), expected.replace("\n\n", "\n"))

    def test_preserves_literal_code_examples_and_incomplete_fences(self):
        diagram = "```mermaid\nflowchart TD\n    A --> B\n```"
        for source in (
            f"````markdown\n{diagram}\n````\n",
            f"````\n示例\n{diagram}\n````\n",
            f"````\n{diagram}\n{diagram}\n````\n",
            f"````\n{diagram}\n",
            "````\n```python\nprint(1)\n```\n````\n",
            "````\nprint(1)\n````\n",
        ):
            with self.subTest(source=source):
                self.assertEqual(clean_clipboard(source, None), source)

    def test_keeps_quote_boundaries_when_compacting_selection(self):
        source = "作者依赖一个假设。\n\n\n> 引用的第一段。\n>\n> 引用的第二段。\n续行。\n\n\n普通正文。\n"
        expected = "作者依赖一个假设。\n\n> 引用的第一段。\n>\n> 引用的第二段。\n续行。\n\n普通正文。\n"
        self.assertEqual(clean_clipboard(source, None, preserve_layout=False), expected)
        self.assertEqual(clean_clipboard(expected, None, preserve_layout=False), expected)
        self.assertEqual(clean_clipboard(source, None), source)

    def test_separates_compact_tables_from_surrounding_paragraphs(self):
        table = "|并发|EAGLE-3 Tree|DSpark|VisHead-Spec|\n|---|--:|--:|--:|\n|1|2.34×|2.26×|2.24×|"
        source = f"目前最直接的实验依据来自 VisHead-Spec。\n{table}\n后续需要核对。\n"
        expected = f"目前最直接的实验依据来自 VisHead-Spec。\n\n{table}\n\n后续需要核对。\n"
        self.assertEqual(clean_clipboard(source, None), expected)
        self.assertEqual(clean_clipboard(expected, None), expected)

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

    def test_repairs_plain_text_groups_between_explicit_series_labels(self):
        source = (
            "### 计算流程\n正文介绍。\n"
            "* **模块 A（准备）**\n* **输入**：整理数据。\n* 检查字段。\n"
            "* **模块 B（计算）**\n* 计算结果。\n"
            "* **模块 C（验证）**\n* 检查结果。\n"
            "* **模块 D（保存）**\n* 输出结果。\n"
            "### 下一节\n* **小结**：正文。\n"
        )
        result = clean_clipboard(source, None)
        for child in ("* **输入**", "* 检查字段", "* 计算结果", "* 检查结果", "* 输出结果"):
            self.assertIn("\n    " + child, result)
        for parent in ("A", "B", "C", "D"):
            self.assertIn(f"\n* **模块 {parent}", result)
        self.assertEqual(clean_clipboard(result, None), result)

    def test_repairs_plain_question_children_and_nested_numbering(self):
        source = (
            "1. **为什么需要校验？**\n这是一段解释。\n"
            "2. **怎么比较？**\n* **数据**：测试数据。\n* **步骤**：如下：\n"
            "1. 检查先决条件\n2. 测量\n3. 核对\n"
            "* **怎么做（A/B 对照）**：\n* **基线模型**：只测精度。\n* **完整模型**：加上时延。\n"
            "* **结论**：保留 $p < 0.05$。\n"
        )
        result = clean_clipboard(source, None)
        for nested in ("1. 检查先决条件", "2. 测量", "3. 核对", "* **基线模型**", "* **完整模型**"):
            self.assertIn("\n        " + nested, result)
        self.assertIn("\n   这是一段解释。", result)
        self.assertIn("\n    * **结论**：保留 $p < 0.05$。\n", result)
        self.assertEqual(clean_clipboard(result, None), result)

    def test_keeps_unrelated_flat_and_already_nested_lists(self):
        source = (
            "* **标题**：详情。\n* **说明**：详情。\n\n"
            "1. 独立项目\n2. 独立项目\n\n* 无序清单\n* 无序清单项目\n\n"
            "* **模块 A**\n    * 已有子项\n* **模块 B**\n    * 已有子项\n* **模块 C**\n    * 已有子项\n"
        )
        self.assertEqual(clean_clipboard(source, None), source)

    def test_repairs_serialized_lists_with_escaped_markers_and_blank_lines(self):
        lines = [
            "# 测试文档",
            "",
            r"\## 项目分组",
            r"\* \*\*模块 A（准备）\*\*",
            r"\* 输入描述。",
            "",
            "",
            r"\* \*\*模块 B（验证）\*\*",
            r"\* 对照数据。",
            "",
            r"\* \*\*模块 C（结束）\*\*",
            r"\* 输出描述。",
            "",
            "",
            r"\## 测试问答",
            r"1\. \*\*为什么需要校验？\*\*",
            r"2\. \*\*怎么比较？\*\*",
            r"\* \*\*步骤\*\*：如下：",
            r"1\. 检查条件",
            r"2\. 测量",
            r"3\. 核对",
            "",
            "",
            r"\* \*\*结论\*\*：保留 $p < 0.05$。",
        ]
        serialized = "\r\n".join(line + "\\" for line in lines)
        result = clean_clipboard(serialized, None)
        self.assertIn("## 项目分组\n* **模块 A（准备）**\n    * 输入描述。\n\n\n* **模块 B", result)
        self.assertIn("\n    * **步骤**：如下：\n        1. 检查条件\n        2. 测量\n        3. 核对\n", result)
        self.assertIn("\n    * **结论**：保留 $p < 0.05$。\n", result)
        self.assertEqual(clean_clipboard(result, None), result)
