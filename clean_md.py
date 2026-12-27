# -*- coding: utf-8 -*-
"""清理 Markdown：仅保留表格前后的空行，并把引用块内的表格移出引用。

直接运行：python clean_md.py
默认读 C:/Users/Public/md_input.txt，输出 C:/Users/Public/md_output.txt。
也可传入输入、输出路径：python clean_md.py input.md output.md

删除表格之外的多余空行；表格前后各补一个空行（若前后有内容）。
含空白单元格的行（例如 |  | 或 |  |  |）必须逐字保留，避免空表头消失。
不使用 HTML 注释作为分隔符；保留可选的乱码修复参数 --repair-mojibake。
自动修复 Obsidian 中粗体与中文标点紧贴时出现的错配，并还原转义列表中的格式。
"""

from __future__ import annotations

import argparse
import codecs
import html
import re
import string
import unicodedata
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

DEFAULT_INPUT = Path("C:/Users/Public/md_input.txt")
DEFAULT_OUTPUT = Path("C:/Users/Public/md_output.txt")

FENCE_OPEN = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})(.*)$")
THEMATIC_DASH = re.compile(r"^[ \t]{0,3}-{3,}[ \t]*$")
SPACER_ENTITY = re.compile(r"^[ \t]*(?:&#x20;|&#32;|&nbsp;)[ \t]*$", re.I)
LIST_MARKER = re.compile(r"^[ \t]*(?:[-+*]|[0-9]{1,9}[.)])[ \t]+")
EXPORTED_LIST = re.compile(r"^(?P<indent>(?:[ \t]|&#x20;|&#32;)*)\\\*(?=[ \t])", re.I)
SPACE_ENTITY = re.compile(r"&#(?:x20|32);", re.I)
INLINE_LITERAL = re.compile(
    r"(?<![\\`])(?P<ticks>`+)(?!`).*?(?<!`)(?P=ticks)(?!`)"
    r"|(?P<export_code>(?<![\\`])\\`[^`]+?(?<!\\)\\`(?!`))"
    r"|(?P<arrow_range>(?<![A-Za-z0-9_.$-])(?P<arrow_start>-?[0-9]+(?:\.[0-9]+)?)"
    r"\$(?P<arrow>\\(?:to|(?:long)?(?:right|left|leftright)arrow))\$"
    r"(?P<arrow_end>-?[0-9]+(?:\.[0-9]+)?)(?![A-Za-z0-9_$]|\.[0-9]))"
    r"|(?P<math>(?<![\\$])(?P<dollars>\${1,2})(?!\$)(?:\\.|[^$\\])+?(?<!\$)(?P=dollars)(?!\$))"
    r"|\[\[[^\]\n]*\]\]|\]\((?:\\.|[^()\\]|\([^()]*\))*\)"
    r"|%%.*?%%|<!--.*?-->|<[^<>\n]*>"
)
BOLD_MARKER = re.compile(r"(?<![\\*])\*\*(?!\*)")
EXPORTED_BOLD_MARKER = re.compile(r"(?<![\\*])(?:\\\*){2}(?!\*|\\\*)")
EXPORTED_LABEL = re.compile(
    r"(?P<indent>[ \t]*)\*\*"
    r"(?:(?:&#x20;|&#32;)\*\*|(?P<prefix>[^*\\：:]+?)\\\*\\\*\*\*(?=&#))"
    r"(?P<label>[^*\\`：:]+?)(?:\*\*|\\\*\\\*)"
    r"(?P<suffix>（[^*：]*）)?(?P<colon>[:：])(?P<description>.*)",
    re.IGNORECASE,
)
ESCAPED_LABEL_PART = re.compile(r"\\\*\\\*([^*\\]+?)\\\*\\\*")
ESCAPED_LABEL = re.compile(
    rf"(?P<indent>[ \t]*)(?P<label>(?:{ESCAPED_LABEL_PART.pattern})+)"
    r"(?P<suffix>（[^*：]*）)?(?P<colon>[:：])(?P<description>.*)"
)
ADJACENT_LABEL = re.compile(
    r"(?P<indent>[ \t]*)\*\*(?P<label>[^*]+(?:\*\*\*\*[^*]+)+)\*\*"
    r"(?P<suffix>（[^*：]*）)?(?P<colon>[:：])(?P<description>.*)"
)
LETTER_ENTITY = re.compile(r"&#(?:x[0-9a-f]{1,6}|[0-9]{1,7});", re.IGNORECASE)
CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\U00020000-\U000323af]")


def decode_letter_entity(match: re.Match[str]) -> str:
    char = html.unescape(match[0])
    return char if char.isalpha() else match[0]


def repair_exported_label(body: str) -> str:
    escaped = ESCAPED_LABEL.fullmatch(body)
    adjacent = ADJACENT_LABEL.fullmatch(body)
    if escaped:
        parts = ESCAPED_LABEL_PART.findall(escaped["label"])
    elif adjacent:
        parts = adjacent["label"].split("****")
    else:
        parts = []
    label_match = escaped or adjacent
    if label_match and all(part.strip() for part in parts):
        label = " ".join(part.strip() for part in parts)
        label = LETTER_ENTITY.sub(decode_letter_entity, label) + (label_match["suffix"] or "")
        return f'{label_match["indent"]}**{label}**{label_match["colon"]}{label_match["description"]}'

    match = EXPORTED_LABEL.fullmatch(body)
    if not match:
        return body

    label = LETTER_ENTITY.sub(decode_letter_entity, match["label"]).strip()
    if match["prefix"]:
        label = f'{match["prefix"].rstrip()} {label}'
    label += match["suffix"] or ""
    description = match["description"]
    trailing = re.search(r"\*\*(?=\\?$)", description)
    if trailing:
        # 导出时多出的末尾粗体标记没有对应的起始标记。
        prose = INLINE_LITERAL.sub("", description)
        if len(BOLD_MARKER.findall(prose)) % 2:
            description = description[:trailing.start()] + description[trailing.end():]
    return f'{match["indent"]}**{label}**{match["colon"]}{description}'


def is_punctuation(char: str) -> bool:
    return bool(char) and (
        char in string.punctuation or unicodedata.category(char)[0] in "PS"
    )


def normalize_obsidian_inline(body: str, exported: bool) -> str:
    """修复粗体及数字箭头公式，保留行内代码和链接目标。"""
    literals = list(INLINE_LITERAL.finditer(body))
    masked = list(body)
    edits: list[tuple[int, int, str]] = []
    for literal in literals:
        start, end = literal.span()
        masked[start:end] = "x" * (end - start)
        if exported and literal.lastgroup == "export_code":
            edits.append((start, end, "`" + literal[0][2:-2] + "`"))
        if literal.lastgroup == "arrow_range":
            formula = f'${literal["arrow_start"]}{literal["arrow"]} {literal["arrow_end"]}$'
            edits.append((start, end, formula))
        if exported and literal.lastgroup == "math":
            # 导出内容把 LaTeX 的百分号转义重复了一层。
            formula = re.sub(r"(?<!\\)\\\\(?=%)", lambda _: "\\", literal[0])
            if formula != literal[0]:
                edits.append((start, end, formula))

    marker_pattern = EXPORTED_BOLD_MARKER if exported else BOLD_MARKER
    markers = list(marker_pattern.finditer("".join(masked)))
    for opening, closing in zip(markers[::2], markers[1::2]):
        start, inner_start = opening.span()
        inner_end, end = closing.span()
        content = body[inner_start:inner_end]
        stripped = content.strip()
        if not stripped or stripped.strip("* ") == "":
            continue
        # 单行有多组原生标记时，避免吞掉合法的相邻或嵌套粗体边界。
        if not exported and len(markers) > 2 and stripped != content:
            continue

        before = body[start - 1:start] if start else ""
        after = body[end:end + 1]
        open_end = inner_start + len(content) - len(content.lstrip())
        close_start = inner_start + len(content.rstrip())
        leading = body[inner_start:open_end] if before and not before.isspace() else ""
        trailing = body[close_start:inner_end] if after and not after.isspace() else ""
        # 标记内侧是标点、外侧紧贴文字时，CommonMark 可能把开闭标记配错。
        if CJK.search(before + stripped + after):
            if is_punctuation(stripped[0]) and before and not (before.isspace() or is_punctuation(before)):
                leading = leading or " "
            if is_punctuation(stripped[-1]) and after and not (after.isspace() or is_punctuation(after)):
                trailing = trailing or " "

        open_replacement = leading + "**"
        close_replacement = "**" + trailing
        if body[start:open_end] != open_replacement:
            edits.append((start, open_end, open_replacement))
        if body[close_start:end] != close_replacement:
            edits.append((close_start, end, close_replacement))

    for start, end, replacement in sorted(edits, reverse=True):
        body = body[:start] + replacement + body[end:]
    return body


def quote_parts(line: str) -> tuple[int, str]:
    """返回引用层数和去掉引用标记后的内容；不修改原始行。"""
    depth = 0
    rest = line
    while True:
        match = re.match(r"^[ ]{0,3}>[ \t]?", rest)
        if not match:
            return depth, rest
        depth += 1
        rest = rest[match.end():]


def is_empty_cell_row(line: str) -> bool:
    """识别只有空白单元格的表格行：|  |、|  |  |、> |  |。

    这种行绝不是空行；空格属于 Markdown 单元格原文，不能删除或 trim。
    """
    _, body = quote_parts(line)
    return bool(re.fullmatch(r"[ \t]*\|(?:[ \t]*\|)+[ \t]*", body))


def is_blank(line: str) -> bool:
    _, body = quote_parts(line)
    return not body.strip() and not is_empty_cell_row(line)


def is_table_separator(line: str) -> bool:
    """兼容普通表格和 > 引用表格，例如 | :--- | ---: |。"""
    _, body = quote_parts(line)
    body = body.strip()
    if "|" not in body:
        return False
    columns = [item.strip() for item in body.strip("|").split("|")]
    return len(columns) >= 1 and all(
        re.fullmatch(r":?-{2,}:?", col) for col in columns
    )


def is_table_row(line: str) -> bool:
    _, body = quote_parts(line)
    return bool(re.search(r"(?<!\\)\|", body)) and body.strip() != ""


def wraps_mermaid(lines: list[str], start: int, end: int) -> bool:
    if not re.fullmatch(r" {0,3}`{4,}[ \t]*", lines[start]):
        return False
    inner = [line.rstrip() for line in lines[start + 1:end] if line.strip()]
    return (
        len(inner) >= 3
        and re.fullmatch(r" {0,3}```[ \t]*mermaid", inner[0], re.IGNORECASE) is not None
        and re.fullmatch(r" {0,3}```", inner[-1]) is not None
        and not any(line.lstrip().startswith("```") for line in inner[1:-1])
    )


def scan_blocks(lines: list[str]) -> tuple[list[bool], set[int]]:
    protected = [False] * len(lines)
    redundant_fences: set[int] = set()
    yaml_end = None
    if lines and lines[0].lstrip("\ufeff").strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() in ("---", "..."):
                yaml_end = i
                break
    if yaml_end is not None:
        for i in range(yaml_end + 1):
            protected[i] = True

    fence_char = None
    fence_start = 0
    fence_width = 0
    fence_depth = 0
    fence_in_list = False
    list_depth = None
    block_end = None
    for i, line in enumerate(lines):
        if protected[i]:
            continue
        depth, body = quote_parts(line)
        if fence_char is not None:
            protected[i] = True
            if fence_in_list:
                body = body.lstrip(" \t")
            if depth == fence_depth and re.fullmatch(
                rf"[ \t]{{0,3}}{re.escape(fence_char)}{{{fence_width},}}[ \t]*",
                body,
            ):
                if fence_width >= 4 and wraps_mermaid(lines, fence_start, i):
                    redundant_fences.update((fence_start, i))
                fence_char = None
            continue

        if block_end is not None:
            protected[i] = True
            if block_end in body:
                block_end = None
            continue

        block_marker = body.strip()
        if block_marker in ("$$", "%%", "<!--"):
            protected[i] = True
            block_end = "-->" if block_marker == "<!--" else block_marker
            continue

        # 列表内的代码围栏可能出现在列表标记后，或缩进四个以上空格。
        list_item = LIST_MARKER.match(body)
        indented = body.startswith((" ", "\t"))
        if list_item:
            list_depth = depth
        elif body.strip() and (not indented or depth != list_depth):
            list_depth = None
        fence_body = body[list_item.end():] if list_item else body
        if list_depth == depth:
            fence_body = fence_body.lstrip(" \t")

        match = FENCE_OPEN.match(fence_body)
        if match and (match.group(1)[0] == "~" or "`" not in match.group(2)):
            protected[i] = True
            fence_start = i
            fence_char = match.group(1)[0]
            fence_width = len(match.group(1))
            fence_depth = depth
            fence_in_list = list_depth == depth

    return protected, redundant_fences


OLD_BOUNDARY = "<!-- -->"  # 兼容清除旧版本自动插入的分隔注释


def normalize_lines(text: str, *, preserve_layout: bool = False) -> tuple[list[str], list[bool]]:
    """清理分隔符和行内格式，按需保留原有空行。"""
    original = text.splitlines()
    protected, redundant_fences = scan_blocks(original)
    lines: list[str] = []
    flags: list[bool] = []
    list_depth = None
    paragraph_has_quote = False

    for i, line in enumerate(original):
        if i in redundant_fences:
            continue
        depth, body = quote_parts(line)
        paragraph_has_quote = paragraph_has_quote or depth > 0
        if protected[i]:
            lines.append(line)
            flags.append(True)
            continue

        next_line = original[i + 1] if i + 1 < len(original) else ""
        next_depth, next_body = quote_parts(next_line)
        if is_blank(line):
            # 引用中的续行可以省略 >，要保留原有的引用边界。
            quote_boundary = lines and lines[-1].strip() and (paragraph_has_quote or next_depth > 0)
            if preserve_layout or depth or quote_boundary:
                lines.append(line if preserve_layout or depth else "")
                flags.append(False)
            if not depth:
                paragraph_has_quote = False
            continue
        if not is_empty_cell_row(line) and (
            SPACER_ENTITY.fullmatch(body) or line.strip() == OLD_BOUNDARY
        ):
            continue

        # 上一版会删除独立 --- 分割线，沿用这个行为，但不删 YAML/Setext 标题。
        if not preserve_layout and depth == 0 and THEMATIC_DASH.fullmatch(line):
            previous = original[i - 1] if i else ""
            _, previous_body = quote_parts(previous)
            is_setext_heading = (
                bool(previous_body.strip())
                and quote_parts(previous)[0] == 0
                and not previous_body.lstrip().startswith(("#", "-", "+", "*", "|", "`", "~"))
            )
            if not is_setext_heading:
                continue

        prefix = line[:len(line) - len(body)]
        escaped_bullet = EXPORTED_LIST.match(body)
        exported = bool(escaped_bullet and (
            SPACE_ENTITY.search(escaped_bullet["indent"])
            or len(EXPORTED_BOLD_MARKER.findall(body)) >= 2
        ))
        if exported and escaped_bullet:
            body = SPACE_ENTITY.sub(" ", escaped_bullet["indent"]) + "*" + body[escaped_bullet.end():]

        # 列表行末的反斜杠在下一个列表项或空白行之前没有内容可换行。
        followed_by_blank = not next_body.strip() or bool(SPACER_ENTITY.fullmatch(next_body))
        exported_list_break = exported and depth == next_depth and EXPORTED_LIST.match(next_body)
        list_item = LIST_MARKER.match(body)
        if (
            list_item
            and body.rstrip().endswith("\\")
            and not body.rstrip().endswith("\\\\")
            and (followed_by_blank or exported_list_break)
        ):
            body = body.rstrip()[:-1].rstrip()

        indented = body.startswith(("    ", "\t"))
        if exported or not indented or list_depth == depth:
            body = repair_exported_label(body)
            if "**" in body or "$" in body or exported:
                body = normalize_obsidian_inline(body, exported)
        if list_item and (exported or not indented or list_depth == depth):
            list_depth = depth
        elif not body.startswith((" ", "\t")) or depth != list_depth:
            list_depth = None

        lines.append(prefix + body)
        flags.append(False)

    return lines, flags


def find_tables(lines: list[str], protected: list[bool]) -> tuple[set[int], set[int], set[int]]:
    """找出每张表的表头、行范围及末行；不碰围栏代码块。"""
    starts: set[int] = set()
    indices: set[int] = set()
    ends: set[int] = set()
    i = 0
    while i + 1 < len(lines):
        depth, _ = quote_parts(lines[i])
        next_depth, _ = quote_parts(lines[i + 1])
        if (
            not protected[i]
            and not protected[i + 1]
            and depth == next_depth
            and is_table_row(lines[i])
            and is_table_separator(lines[i + 1])
        ):
            starts.add(i)
            j = i + 2
            while (
                j < len(lines)
                and not protected[j]
                and quote_parts(lines[j])[0] == depth
                and is_table_row(lines[j])
            ):
                # 归一化移除了两张相邻表格之间的旧空行；如果后面紧跟
                # “表头 + 分隔行”，应视为下一张表，而不是当前表的数据行。
                if (
                    j + 1 < len(lines)
                    and not protected[j + 1]
                    and quote_parts(lines[j + 1])[0] == depth
                    and is_table_separator(lines[j + 1])
                ):
                    break
                j += 1
            indices.update(range(i, j))
            ends.add(j - 1)
            i = j
        else:
            i += 1
    return starts, indices, ends



CLIPBOARD_LIST_LINE = re.compile(
    r"(?P<indent>[ \t\u00a0]*)(?:(?P<marker>[-*+•○▪]|\d{1,9}[.)])[ \t\u00a0]+)?(?P<body>.*)"
)
CLIPBOARD_MATH = re.compile(r"(?<!\\)\${1,2}[^$\n]+\${1,2}")


@dataclass
class ListFrame:
    tag: str
    next_number: int
    first: bool


@dataclass
class ItemFrame:
    indent: int
    marker: str
    starts_list: bool
    parts: list[str]
    emitted: bool


@dataclass
class ListLine:
    key: str
    depth: int
    indent: int
    marker: str
    starts_list: bool


def list_text_key(text: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKC", text) if char.isalnum())


class ClipboardListParser(HTMLParser):
    def __init__(self, in_fragment: bool) -> None:
        super().__init__()
        self.in_fragment = in_fragment
        self.lists: list[ListFrame] = []
        self.items: list[ItemFrame] = []
        self.lines: list[ListLine] = []
        self.ignored: list[str] = []
        self.unsupported = False

    def flush(self) -> None:
        if not self.items or not self.in_fragment:
            return
        item = self.items[-1]
        key = list_text_key("".join(item.parts))
        item.parts.clear()
        if not key:
            return
        marker = "" if item.emitted else item.marker
        indent = item.indent if marker else item.indent + len(item.marker) + 1
        self.lines.append(ListLine(key, len(self.items) - 1, indent, marker, item.starts_list and bool(marker)))
        item.emitted = True

    def handle_comment(self, data: str) -> None:
        if data == "StartFragment":
            self.in_fragment = True
        elif data == "EndFragment":
            self.flush()
            self.in_fragment = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.append(tag)
            return

        attributes = dict(attrs)
        classes = set((attributes.get("class") or "").split())
        if tag in {"math", "mjx-container", "script", "style", "pre", "svg"} or "katex" in classes:
            self.ignored.append(tag)
        elif tag in {"ol", "ul"}:
            self.flush()
            number = attributes.get("start") or "1"
            if tag == "ol" and ("reversed" in attributes or not re.fullmatch(r"[0-9]{1,9}", number)):
                self.unsupported = True
            self.lists.append(ListFrame(tag, int(number) if re.fullmatch(r"[0-9]{1,9}", number) else 1, True))
        elif tag == "li" and self.lists:
            parent = self.items[-1] if self.items else None
            indent = parent.indent + max(4, len(parent.marker) + 1) if parent else 0
            current = self.lists[-1]
            explicit = attributes.get("value")
            if current.tag == "ol" and explicit and explicit != str(current.next_number):
                self.unsupported = True
            marker = f"{current.next_number}." if current.tag == "ol" else "-"
            self.items.append(ItemFrame(indent, marker, current.first, [], False))
            current.next_number += 1
            current.first = False
        elif tag in {"p", "div", "br"}:
            self.flush()

    def handle_endtag(self, tag: str) -> None:
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
            return
        if tag == "li" and self.items:
            self.flush()
            self.items.pop()
        elif self.lists and tag == self.lists[-1].tag:
            self.lists.pop()
        elif tag in {"p", "div"}:
            self.flush()

    def handle_data(self, data: str) -> None:
        if self.in_fragment and self.items and not self.ignored:
            self.items[-1].parts.append(data)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)


def clipboard_list_lines(data: bytes) -> list[ListLine]:
    data = data.split(b"\0", 1)[0]
    header = data.split(b"<", 1)[0]
    offsets = {
        name: int(value)
        for name, value in re.findall(rb"(?m)^(StartHTML|EndHTML|StartFragment|EndFragment):[ \t]*(-?[0-9]{1,10})", header)
    }
    start_html = offsets.get(b"StartHTML", 0)
    end_html = offsets.get(b"EndHTML", len(data))
    if not 0 <= start_html < end_html <= len(data):
        start_html, end_html = 0, len(data)
    start = offsets.get(b"StartFragment", -1)
    end = offsets.get(b"EndFragment", -1)
    source = data[start_html:end_html]
    start_marker, end_marker = b"<!--StartFragment-->", b"<!--EndFragment-->"
    if start_marker not in source or end_marker not in source:
        if start_html <= start < end <= end_html:
            source = data[start_html:start] + start_marker + data[start:end] + end_marker + data[end:end_html]
    parser = ClipboardListParser(start_marker not in source)
    parser.feed(source.decode("utf-8"))
    parser.close()
    return [] if parser.unsupported else parser.lines


def restore_clipboard_lists(text: str, clipboard_html: bytes) -> str:
    try:
        outline = clipboard_list_lines(clipboard_html)
    except (UnicodeError, ValueError):
        return text
    if not outline:
        return text
    first = outline[0]
    if not first.marker or any(item.depth < first.depth for item in outline):
        return text
    if not any(item.depth > first.depth for item in outline):
        return text
    base_depth, base_indent = first.depth, first.indent
    for item in outline:
        item.depth -= base_depth
        item.indent -= base_indent

    lines = text.splitlines()
    protected, _ = scan_blocks(lines)
    _, table_rows, _ = find_tables(lines, protected)
    keys = {item.key for item in outline}
    candidates = []
    for i, line in enumerate(lines):
        if protected[i] or i in table_rows or line.lstrip().startswith((">", "#")):
            continue
        match = CLIPBOARD_LIST_LINE.fullmatch(line)
        if not match:
            continue
        content = html.unescape(match["body"])
        content = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", content)
        key = list_text_key(CLIPBOARD_MATH.sub("", content))
        if key in keys:
            candidates.append((i, key, match))
    if [key for _, key, _ in candidates] != [item.key for item in outline]:
        return text

    needs_repair = False
    previous_line = -1
    body_columns: dict[int, int] = {}
    previous_markers: dict[int, str] = {}
    gaps: dict[int, list[str]] = {}
    for (i, _, match), item in zip(candidates, outline):
        between = lines[previous_line + 1:i]
        has_prose = any(line.strip() for line in between)
        if (item.depth or not item.marker) and has_prose:
            return text
        previous_marker = previous_markers.get(item.depth, "")
        if item.starts_list and not has_prose and item.marker.endswith(".") and previous_marker.endswith("."):
            gaps[i] = ["", " " * item.indent + "<!-- list break -->", ""]
        if item.starts_list and item.depth == 0 and previous_line >= 0 and has_prose and between[0].strip():
            gaps[previous_line + 1] = [""]
        previous_line = i
        column = len(match["indent"].expandtabs(4))
        actual_marker = match["marker"] or ""
        if not item.marker:
            needs_repair |= column < body_columns.get(item.depth, 0)
            continue
        needs_repair |= bool(item.depth and column < body_columns.get(item.depth - 1, 0))
        if item.marker == "-":
            needs_repair |= actual_marker not in ("-", "+", "*")
        else:
            needs_repair |= actual_marker.rstrip(".)") != item.marker[:-1]
        body_columns[item.depth] = column + len(actual_marker) + 1
        previous_markers = {depth: marker for depth, marker in previous_markers.items() if depth <= item.depth}
        previous_markers[item.depth] = item.marker
        if item.starts_list and item.marker not in ("-", "1.") and i and lines[i - 1].strip():
            gaps.setdefault(i, [""])
    if not needs_repair and not gaps:
        return text

    for (i, _, match), item in zip(candidates, outline):
        marker = f"{item.marker} " if item.marker else ""
        lines[i] = " " * item.indent + marker + match["body"]
    for i, gap in sorted(gaps.items(), reverse=True):
        lines[i:i] = gap
    return "\n".join(lines) + ("\n" if text.endswith(("\n", "\r")) else "")



FLAT_BULLET = re.compile(r"[-*+][ \t]+(?P<body>.+)")
FLAT_NUMBER = re.compile(r"(?P<number>[0-9]{1,9})[.)][ \t]+(?P<body>.+)")
BOLD_LABEL = re.compile(r"\*\*(?P<label>.+?)\*\*[：:]?")
SERIES_LABEL = re.compile(r"(?P<name>.+?)\s*(?P<index>[A-Z]|[0-9]+)(?:[（(：:].*)?")
BULLET_LABEL = re.compile(r"\*\*(?P<label>.+?)\*\*[：:][ \t]*(?P<description>.+)")
COUNTED_LABEL = re.compile(r"([2-9]|[1-9][0-9])\s*(?:组|类|套|种|项|个|条|步)")
EXPORTED_HEADING = re.compile(r"(?m)^[ \t]*\\#(?:\\?#){0,5}[ \t]+")
EXPORTED_LIST_LINE = re.compile(r"(?m)^[ \t]*(?:\\[-*+]|[0-9]{1,9}\\[.)])[ \t]+")
EXPORTED_LINE_END = re.compile(r"(?<!\\)\\[ \t]*$")
MARKDOWN_ESCAPE = re.compile(r"\\([" + re.escape(string.punctuation) + r"])")


def unwrap_serialized_markdown(text: str) -> str:
    lines = text.splitlines()
    if (len(EXPORTED_HEADING.findall(text)) < 2 or len(EXPORTED_LIST_LINE.findall(text)) < 3
            or sum(bool(EXPORTED_LINE_END.search(line)) for line in lines) < 3):
        return text

    unwrapped = []
    for line in lines:
        body = EXPORTED_LINE_END.sub("", line)
        parts = []
        end = 0
        for literal in INLINE_LITERAL.finditer(body):
            if literal.lastgroup != "math":
                continue
            start = literal.start()
            parts.append(MARKDOWN_ESCAPE.sub(r"\1", body[end:start]))
            parts.append(re.sub(r"(?<!\\)\\\\(?=[%$#_{}&])", lambda _: "\\", literal[0]))
            end = literal.end()
        parts.append(MARKDOWN_ESCAPE.sub(r"\1", body[end:]))
        unwrapped.append("".join(parts))
    return "\n".join(unwrapped) + ("\n" if text.endswith(("\n", "\r")) else "")


def restore_flat_series(lines: list[str]) -> None:
    groups: list[tuple[int, str, int]] = []
    for i, line in enumerate(lines):
        bullet = FLAT_BULLET.fullmatch(line)
        label = BOLD_LABEL.fullmatch(bullet["body"]) if bullet else None
        series = SERIES_LABEL.fullmatch(label["label"]) if label else None
        if not series:
            continue
        index = series["index"]
        groups.append((i, series["name"].strip(), int(index) if index.isdigit() else ord(index)))

    for first, second, third in zip(groups, groups[1:], groups[2:]):
        if (
            first[1] == second[1] == third[1]
            and first[2] + 1 == second[2] == third[2] - 1
            and first[0] + 1 < second[0] and second[0] + 1 < third[0]
        ):
            for start in (first[0], second[0], third[0]):
                for i in range(start + 1, len(lines)):
                    bullet = FLAT_BULLET.fullmatch(lines[i])
                    if not bullet or BOLD_LABEL.fullmatch(bullet["body"]):
                        break
                    lines[i] = "    " + lines[i]


def question_title(line: str) -> re.Match[str] | None:
    match = FLAT_NUMBER.fullmatch(line)
    if match and BOLD_LABEL.fullmatch(match["body"]):
        return match
    return None


def described_bullet(line: str) -> re.Match[str] | None:
    bullet = FLAT_BULLET.fullmatch(line)
    return BULLET_LABEL.fullmatch(bullet["body"]) if bullet else None


def flat_sublist_end(lines: list[str], start: int, end: int, label: str) -> int:
    if not label.endswith((":", "：")):
        return start
    label_text = label.strip("*:： ")
    count = COUNTED_LABEL.match(label_text)
    if count:
        stop = start + int(count[1])
        if stop <= end and all(FLAT_BULLET.fullmatch(line) for line in lines[start:stop]):
            return stop
    if "A/B" in label_text or "对照" in label_text:
        matches = [described_bullet(line) for line in lines[start:start + 2]] if start + 2 <= end else []
        if len(matches) == 2 and all(matches):
            first, second = (match["label"] for match in matches)
            if len(first) > 2 and first != second and first[-2:] == second[-2:]:
                return start + 2
    stop = start
    while stop < end:
        bullet = FLAT_BULLET.fullmatch(lines[stop])
        if not bullet or bullet["body"].startswith("**"):
            break
        stop += 1
    if stop >= start + 2 and stop < end and described_bullet(lines[stop]):
        return stop
    return start


def restore_flat_questions(lines: list[str]) -> None:
    questions = [(i, int(title["number"])) for i, line in enumerate(lines) if (title := question_title(line))]
    if len(questions) < 2 or not all(number == index for index, (_, number) in enumerate(questions, 1)):
        return
    if not all(
        re.search(r"[?？][”’」』]?\*\*$", lines[i]) for i, _ in questions[:2]
    ):
        return

    boundaries = [i for i, _ in questions] + [len(lines)]
    for start, end in zip(boundaries, boundaries[1:]):
        children: dict[int, int] = {}
        current = start + 1
        while current < end:
            line = lines[current]
            bullet = FLAT_BULLET.fullmatch(line)
            if bullet:
                children[current] = 4
                series = current + 1
                while series < end:
                    step = FLAT_NUMBER.fullmatch(lines[series])
                    if not step or int(step["number"]) != series - current:
                        break
                    series += 1
                if series > current + 1:
                    if series == current + 2 or not bullet["body"].endswith((":", "：")):
                        break
                    children.update((i, 8) for i in range(current + 1, series))
                    current = series
                    continue
                stop = flat_sublist_end(lines, current + 1, end, bullet["body"])
                if stop > current + 1:
                    children.update((i, 8) for i in range(current + 1, stop))
                    current = stop
                    continue
            elif FLAT_NUMBER.fullmatch(line):
                break
            elif not children and current == start + 1:
                children[current] = len(FLAT_NUMBER.fullmatch(lines[start])[0].split(maxsplit=1)[0]) + 1
            else:
                break
            current += 1
        if current == end:
            for i, indent in children.items():
                lines[i] = " " * indent + lines[i]


def restore_plain_lists(text: str, *, bridge_exported_gaps: bool = False) -> str:
    lines = text.splitlines(keepends=True)
    bodies = [line.rstrip("\r\n") for line in lines]
    protected, _ = scan_blocks(bodies)
    _, table_rows, _ = find_tables(bodies, protected)
    start = 0
    for end, line in enumerate([*bodies, ""]):
        if bridge_exported_gaps and end < len(bodies) and not line.strip() and not protected[end]:
            continue
        if line.strip() and not line.startswith(("#", ">")) and end not in table_rows and not protected[end]:
            continue
        indices = [i for i in range(start, end) if bodies[i].strip()]
        block = [bodies[i] for i in indices]
        if block and not any(s.startswith((" ", "\t")) for s in block):
            bullet_start = len(block)
            while bullet_start and FLAT_BULLET.fullmatch(block[bullet_start - 1]):
                bullet_start -= 1
            suffix = block[bullet_start:]
            restore_flat_series(suffix)
            if suffix != block[bullet_start:]:
                block[bullet_start:] = suffix
            else:
                restore_flat_questions(block)
            for i, new in zip(indices, block):
                lines[i] = new + lines[i][len(bodies[i]):]
        start = end + 1
    return "".join(lines)


def clean_markdown(text: str, *, preserve_layout: bool = False) -> str:
    """清理 Markdown，并确保表格与前后内容分隔。"""
    if not text.strip():
        return ""

    lines, protected = normalize_lines(text, preserve_layout=preserve_layout)
    starts, table_lines, ends = find_tables(lines, protected)
    out: list[str] = []

    for i, line in enumerate(lines):
        if i in starts and out and out[-1].strip():
            # 表格前强制结束此前的引用块、列表或正文。
            out.append("")

        depth, body = quote_parts(line)
        if i in table_lines and depth > 0:
            # 只有表格移出引用块；表格之外的文字保留原有 >。
            line = body

        out.append(line)
        if i in ends and i + 1 < len(lines) and lines[i + 1].strip():
            # 表格后补空行，确保后面的引用、列表、正文不会粘进表格。
            out.append("")

    return "\n".join(out) + "\n" if out else ""


def read_source(path: Path, input_encoding: str) -> tuple[str, str]:
    """优先严格按 UTF-8 读取，也兼容旧版 Windows 保存的 GB18030/UTF-16。"""
    data = path.read_bytes()
    if input_encoding != "auto":
        return data.decode(input_encoding), input_encoding

    if data.startswith(codecs.BOM_UTF8):
        return data.decode("utf-8-sig"), "utf-8-sig"
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16"), "utf-16"

    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        # 旧版中文 Windows 下，“ANSI”文本常用 GBK/GB18030。
        # 这里仅在严格 UTF-8 解码失败时才回退，不会主动更改正常中文。
        try:
            return data.decode("gb18030"), "gb18030"
        except UnicodeDecodeError as exc:
            raise ValueError(
                "无法自动识别输入编码，请用 --input-encoding 明确指定（如 gbk）。"
            ) from exc


def repair_utf8_read_as_gbk(text: str) -> tuple[str, int]:
    """可选：尝试逆转“UTF-8 字节被误按 GBK 打开”造成的可逆乱码。

    仅在用户指定 --repair-mojibake 时运行。只转换能完整逆转，且恢复
    后高位字符数量明显减少的行；若已有 �（解码替换符），无法保证恢复。
    """
    markers = ("锛", "锟", "鏄", "鐨", "鍙", "涓", "鑳", "鎴", "鍚", "澶")
    result = []
    repairs = 0

    for line in text.splitlines(keepends=True):
        restored = None
        old_high_chars = sum(ord(ch) > 127 for ch in line)
        if old_high_chars < 3:
            result.append(line)
            continue

        for legacy_encoding in ("gbk", "gb18030"):
            try:
                candidate = line.encode(legacy_encoding).decode("utf-8")
            except UnicodeError:
                continue
            candidate_high_chars = sum(ord(ch) > 127 for ch in candidate)
            before = sum(line.count(mark) for mark in markers)
            after = sum(candidate.count(mark) for mark in markers)
            # 错误解码的中文通常占用约 1.5 倍的汉字字符数。
            # 需同时满足严格回译和明显的异常减少，不处理含 � 的行。
            if ("�" not in line and "�" not in candidate
                    and candidate_high_chars > 0
                    and (candidate_high_chars * 5 <= old_high_chars * 4)
                    and after <= before):
                restored = candidate
                break
        result.append(restored if restored is not None else line)
        repairs += restored is not None

    return "".join(result), repairs


def clean_source(source: str, clipboard_html: bytes | None, preserve_layout: bool) -> str:
    unwrapped = unwrap_serialized_markdown(source)
    restored = (restore_clipboard_lists(unwrapped, clipboard_html)
                if clipboard_html is not None
                else restore_plain_lists(unwrapped, bridge_exported_gaps=unwrapped != source))
    return clean_markdown(restored, preserve_layout=preserve_layout or restored != source)


def read_windows_clipboard(expected_sequence: int, expected_owner: int | None) -> tuple[int, str, bytes | None]:
    import ctypes as ct
    import time

    user = ct.WinDLL("user32", use_last_error=True)
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    handle = ct.c_void_p
    user.OpenClipboard.argtypes = [handle]
    user.GetClipboardData.argtypes = [ct.c_uint]
    user.GetClipboardData.restype = handle
    user.GetClipboardSequenceNumber.restype = ct.c_uint32
    user.GetClipboardOwner.restype = handle
    user.IsClipboardFormatAvailable.argtypes = [ct.c_uint]
    user.RegisterClipboardFormatW.argtypes = [ct.c_wchar_p]
    kernel.GlobalSize.argtypes = [handle]
    kernel.GlobalSize.restype = ct.c_size_t
    kernel.GlobalLock.argtypes = [handle]
    kernel.GlobalLock.restype = handle
    kernel.GlobalUnlock.argtypes = [handle]

    def read_format(format_id: int) -> bytes | None:
        if not format_id or not user.IsClipboardFormatAvailable(format_id):
            return None
        data = user.GetClipboardData(format_id)
        if not data:
            raise OSError("无法读取剪贴板格式")
        length = kernel.GlobalSize(data)
        if not length or length > 16 * 1024 * 1024:
            raise OSError("剪贴板格式大小超限")
        pointer = kernel.GlobalLock(data)
        if not pointer:
            raise OSError("无法访问剪贴板数据")
        try:
            return ct.string_at(pointer, length)
        finally:
            kernel.GlobalUnlock(data)

    deadline = time.monotonic() + 0.25
    while not user.OpenClipboard(None):
        if time.monotonic() >= deadline:
            raise TimeoutError("剪贴板被占用")
        time.sleep(0.01)
    try:
        owner = user.GetClipboardOwner() or 0
        if expected_owner is not None and (
            owner != expected_owner or (not owner and user.GetClipboardSequenceNumber() != expected_sequence)
        ):
            raise InterruptedError("剪贴板已更新")
        plain = read_format(13)
        if not plain:
            raise LookupError("剪贴板没有文本")
        source = plain[:len(plain) & ~1].decode("utf-16-le", errors="surrogatepass").partition("\0")[0]
        if not source:
            raise LookupError("剪贴板没有文本")
        rich = read_format(user.RegisterClipboardFormatW("HTML Format"))
        return user.GetClipboardSequenceNumber(), source, rich
    finally:
        user.CloseClipboard()


def clean_windows_clipboard(sequence: int, owner: int, output: Path, preserve_layout: bool) -> int:
    from ctypes import windll

    try:
        sequence, source, rich = read_windows_clipboard(sequence, owner)
        result = clean_source(source, rich, preserve_layout)
        if (windll.user32.GetClipboardSequenceNumber() & 0xFFFFFFFF) != sequence:
            sequence, current, current_rich = read_windows_clipboard(sequence, None)
            if source.replace("\r\n", "\n") != current.replace("\r\n", "\n") or current_rich not in (None, rich):
                return 10
    except InterruptedError:
        return 10
    except LookupError:
        return 11
    except TimeoutError:
        return 12
    except OSError:
        return 13
    if not preserve_layout and not source.endswith(("\r", "\n")):
        result = result.rstrip("\r\n")
    output.write_bytes(f"{sequence}\n{result}".encode("utf-8-sig"))
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="清理 Markdown 表格和空行，并修复 Obsidian 粗体格式")
    parser.add_argument("input", nargs="?", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("output", nargs="?", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--input-encoding",
        default="auto",
        help="输入编码，默认 auto（UTF-8/BOM/GB18030）；可指定 gbk、utf-8-sig 等",
    )
    parser.add_argument(
        "--output-encoding",
        default="utf-8-sig",
        help="输出编码，默认 utf-8-sig（带 BOM）；也可指定 utf-8 或 gb18030",
    )
    parser.add_argument(
        "--repair-mojibake",
        action="store_true",
        help="仅在输入内容已经乱码时，尝试修复 UTF-8 被误按 GBK 读取导致的乱码",
    )
    parser.add_argument(
        "--preserve-layout",
        action="store_true",
        help="保留原有空行和分割线，适合清理剪贴板里的文稿",
    )
    parser.add_argument("--clipboard-html", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--clipboard", type=int, nargs=2, metavar=("SEQUENCE", "OWNER"), help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.clipboard is not None:
        sequence, owner = args.clipboard
        raise SystemExit(clean_windows_clipboard(sequence, owner, args.output, args.preserve_layout))

    if not args.input.is_file():
        parser.error(f"输入文件不存在：{args.input}")

    try:
        source, detected_encoding = read_source(args.input, args.input_encoding)
        if args.repair_mojibake:
            source, num_repaired = repair_utf8_read_as_gbk(source)
            print(f"可逆乱码修复行数：{num_repaired}")
        clipboard_html = args.clipboard_html.read_bytes() if args.clipboard_html else None
        cleaned = clean_source(source, clipboard_html, args.preserve_layout)
        # 禁止静默吞掉不能编码的字符。任何编码问题都直接报错。
        args.output.write_bytes(cleaned.encode(args.output_encoding))
    except (UnicodeError, LookupError, ValueError) as exc:
        parser.exit(1, f"编码处理失败：{exc}\n")

    print(f"清理完成：{args.output}")
    print(f"   输入编码：{detected_encoding}；输出编码：{args.output_encoding}")


if __name__ == "__main__":
    main()
