# Paste AI Notes into Obsidian

[简体中文](README.md)

Copy an AI answer, press **Ctrl+Alt+M**, and paste clean Markdown into Obsidian. The hotkey fixes common formatting problems in copied notes, including bold that runs into surrounding Chinese text, escaped list markers, and tables stuck inside blockquotes. Cleanup runs locally on Windows.

## Quick start

1. [Download the Windows installer ZIP](https://github.com/anchoringpoint/Paste-AI-Notes-into-Obsidian-Markdown-Cleanup-Hotkey/releases/latest/download/Paste-AI-Notes-into-Obsidian-Windows.zip) and extract it.
2. Double-click `install.cmd`. It fetches the official portable Python and AutoHotkey runtimes, verifies their checksums, installs under `%LOCALAPPDATA%\PasteAINotes`, and starts the hotkey now and whenever you sign in to Windows. The first run needs an internet connection and uses your Windows account without administrator rights.
3. Copy the answer from your AI chat. With no text selected in the active window, press **Ctrl+Alt+M** and then **Ctrl+V** in Obsidian.

If the text is already in an editable note, select it and press **Ctrl+Alt+M** to clean and replace the selection. In Obsidian and several other editors that can copy a whole line without a selection, the hotkey uses Windows accessibility to verify the selection. If it cannot confirm one, it cleans the existing clipboard and leaves the result there for you to paste.

To update, download a fresh ZIP and run `install.cmd` again. If you previously ran a manual copy, exit it from the system tray and remove its old startup shortcut before installing. To disable startup, open `shell:startup` and delete `Paste AI Notes.lnk`. To uninstall, also exit the hotkey from the tray and delete `%LOCALAPPDATA%\PasteAINotes`.

For a manual setup, keep `clean_markdown.ahk` and `clean_md.py` together. Run the AHK script with [AutoHotkey v1.1 Unicode](https://www.autohotkey.com/download/1.1/) and make sure `python --version` works in PowerShell.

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

The cleaner also restores escaped Markdown in copied lists, preserves code fences and YAML front matter, and puts a blank line around tables. When cleaning the clipboard without a selection, it preserves existing list indentation and blank lines. Selection replacement and the command line compact blank lines by default. Use `--preserve-layout` to retain spacing when cleaning a file.

## Clean a file

The Python script uses only the standard library and can also run without AutoHotkey.

```powershell
python clean_md.py input.md output.md --output-encoding utf-8
python clean_md.py --help
```

Input encoding is detected automatically for common UTF-8 and legacy Windows files. Output defaults to UTF-8 with a BOM. Use `--repair-mojibake` only when the input already contains garbled Chinese text.

## Related AI tools

The four tools also work together. Send video subtitles to an AI chat, assemble your prompt, check your Gemini quota, and save the answer in Obsidian.

| Step | Tool | What it does | Install |
| --- | --- | --- | --- |
| 1 · Extract subtitles | [VideoCaptioner-Links](https://github.com/anchoringpoint/VideoCaptioner-Links) | Copy or export subtitles from Bilibili and YouTube | [Release ZIP](https://github.com/anchoringpoint/VideoCaptioner-Links/releases/latest) |
| 2 · Build a prompt | [ai-prompt-atom-combiner](https://github.com/anchoringpoint/ai-prompt-atom-combiner) | Combine reusable prompt rules in AI chat pages | [Greasy Fork](https://greasyfork.org/en/scripts/609589) |
| 3 · Check usage | [gemini-quota-monitor](https://github.com/anchoringpoint/gemini-quota-monitor) | See quotas and reset countdowns in Gemini | [Release ZIP](https://github.com/anchoringpoint/gemini-quota-monitor/releases/latest) |
| 4 · Save notes | [Paste AI Notes into Obsidian](https://github.com/anchoringpoint/Paste-AI-Notes-into-Obsidian-Markdown-Cleanup-Hotkey) | Clean copied AI answers with a Windows hotkey and paste them into Obsidian | [Installer ZIP](https://github.com/anchoringpoint/Paste-AI-Notes-into-Obsidian-Markdown-Cleanup-Hotkey/archive/refs/heads/main.zip) |
