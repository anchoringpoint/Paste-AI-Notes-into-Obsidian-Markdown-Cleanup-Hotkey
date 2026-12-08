# Paste AI Notes into Obsidian

[简体中文](README.zh-CN.md)

Copy an AI answer, press **Ctrl+Alt+M**, and paste clean Markdown into Obsidian. The hotkey fixes common formatting problems in copied notes, including bold that runs into surrounding Chinese text, escaped list markers, and tables stuck inside blockquotes. Cleanup runs locally on Windows.

## Quick start

1. Install [Python 3](https://www.python.org/downloads/) and make sure `python --version` works in PowerShell. Install the Unicode build of [AutoHotkey v1.1](https://www.autohotkey.com/download/1.1/).
2. [Download this repository](https://github.com/anchoringpoint/Paste-AI-Notes-into-Obsidian-Markdown-Cleanup-Hotkey/archive/refs/heads/main.zip) and extract it. Keep `clean_markdown.ahk` and `clean_md.py` in the same folder, then run `clean_markdown.ahk` with AutoHotkey v1.1.
3. Copy the answer from your AI chat. With no text selected in the active window, press **Ctrl+Alt+M** and then **Ctrl+V** in Obsidian.

If the text is already in an editable note, select it and press **Ctrl+Alt+M** to clean and replace the selection. In Obsidian and several other editors that can copy a whole line without a selection, the hotkey uses Windows accessibility to verify the selection. If it cannot confirm one, it cleans the existing clipboard and leaves the result there for you to paste.

## Example

Before

```markdown
由**高 8 位（粗区间）**和**低 8 位（细分值）**组成。
```

After

```markdown
由**高 8 位（粗区间）** 和**低 8 位（细分值）** 组成。
```

Each phrase renders as its own bold span. The surrounding text retains its normal weight.

The cleaner also restores escaped Markdown in copied lists, preserves code fences and YAML front matter, and puts a blank line around tables. Outside protected blocks and tables, it removes blank lines, so notes with intentional paragraph spacing may become more compact.

## Clean a file

The Python script uses only the standard library and can also run without AutoHotkey.

```powershell
python clean_md.py input.md output.md --output-encoding utf-8
python clean_md.py --help
```

Input encoding is detected automatically for common UTF-8 and legacy Windows files. Output defaults to UTF-8 with a BOM. Use `--repair-mojibake` only when the input already contains garbled Chinese text.
