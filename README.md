# 复制 AI 笔记到 Obsidian

[English](README.en.md)

从 AI 对话中复制答案，按 **Ctrl+Alt+M** 清理 Markdown，再粘贴到 Obsidian。脚本会处理复制内容中常见的中文粗体串位、列表标记转义和引用块内的表格。清理在 Windows 本机完成。

## 安装与使用

1. [下载 Windows 安装 ZIP](https://github.com/anchoringpoint/Paste-AI-Notes-into-Obsidian-Markdown-Cleanup-Hotkey/releases/latest/download/Paste-AI-Notes-into-Obsidian-Windows.zip) 并解压。
2. 双击 `install.cmd`。首次运行需要联网，脚本会下载并校验官方便携版 Python 和 AutoHotkey，安装到 `%LOCALAPPDATA%\PasteAINotes`。安装后立即启动，下次登录 Windows 时也会自动运行。整个过程使用当前账户，无需管理员权限。
3. 复制 AI 答案。在当前窗口没有选中文字时按 **Ctrl+Alt+M**，然后到 Obsidian 按 **Ctrl+V**。这种方式会保留剪贴板文本已有的列表缩进和空行。

内容已经粘贴到笔记里时，可以选中那段文字，再按 **Ctrl+Alt+M** 原位替换。Obsidian 等编辑器有时会在空选区时复制整行，热键会通过 Windows 辅助功能确认选区。如果系统无法确认选区，热键会清理当前剪贴板并把结果留在剪贴板中。

更新时解压新版 ZIP，再运行一次 `install.cmd`。如果之前手动装过，请先从托盘退出旧脚本，并移除旧的启动快捷方式，避免两个热键同时运行。

关闭自启时，用 `Win+R` 打开 `shell:startup`，删除 `Paste AI Notes.lnk`。如需卸载，再从托盘退出热键并删除 `%LOCALAPPDATA%\PasteAINotes`。

手动运行也可以。把 `clean_markdown.ahk` 和 `clean_md.py` 放在同一目录，用 [AutoHotkey v1.1 Unicode](https://www.autohotkey.com/download/1.1/) 运行热键脚本，并确认 PowerShell 能运行 `python --version`。

## 粗体示例

清理前

```markdown
由**高 8 位（粗区间）**和**低 8 位（细分值）**组成。
```

清理后

```markdown
由**高 8 位（粗区间）** 和**低 8 位（细分值）** 组成。
```

两处说明会分别显示为粗体，连接词和后文保持普通字重。脚本也会还原复制时被转义的列表格式，保留围栏代码和 YAML，在表格前后补空行。原位替换和命令行默认会压缩空行。命令行可加 `--preserve-layout` 保留原有空行和分割线。

## 清理 Markdown 文件

Python 脚本仅使用标准库，可以直接在终端运行。

```powershell
python clean_md.py input.md output.md --output-encoding utf-8
python clean_md.py --help
```

输入编码默认自动识别，输出默认是带 BOM 的 UTF-8。只有在输入已经出现乱码时，才使用 `--repair-mojibake` 尝试修复。

## 相关 AI 工具

四款工具可独立使用，也可以搭配使用。把视频字幕送给 AI，按需组合提示词、查看 Gemini 额度，最后把 AI 输出整理成 Obsidian 笔记。

| 阶段 | 工具 | 用途 | 安装 |
| --- | --- | --- | --- |
| 1 · 提取字幕 | [VideoCaptioner-Links](https://github.com/anchoringpoint/VideoCaptioner-Links) | 将 B 站或 YouTube 视频变成可复制、可导出的字幕 | [GitHub 发行 ZIP](https://github.com/anchoringpoint/VideoCaptioner-Links/releases/latest) |
| 2 · 组装提示词 | [ai-prompt-atom-combiner](https://github.com/anchoringpoint/ai-prompt-atom-combiner) | 在 AI 网页里组合归纳、语言与输出格式规则 | [Greasy Fork](https://greasyfork.org/zh-CN/scripts/609589) |
| 3 · 查看额度 | [gemini-quota-monitor](https://github.com/anchoringpoint/gemini-quota-monitor) | 在 Gemini 对话页查看额度和重置倒计时 | [GitHub 发行 ZIP](https://github.com/anchoringpoint/gemini-quota-monitor/releases/latest) |
| 4 · 整理笔记 | [Paste AI Notes into Obsidian](https://github.com/anchoringpoint/Paste-AI-Notes-into-Obsidian-Markdown-Cleanup-Hotkey) | 用 Windows 热键清理复制的 AI 答案，再粘贴到 Obsidian | [一键安装 ZIP](https://github.com/anchoringpoint/Paste-AI-Notes-into-Obsidian-Markdown-Cleanup-Hotkey/archive/refs/heads/main.zip) |
