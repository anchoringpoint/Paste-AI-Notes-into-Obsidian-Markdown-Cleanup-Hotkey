#NoEnv
#SingleInstance Force
#MaxThreadsPerHotkey 1
#InstallKeybdHook
#ClipboardTimeout 250
SendMode Input
SetWorkingDir %A_ScriptDir%

^!m::
    window := WinExist("A")
    for _, key in ["m", "Alt", "Ctrl"] {
        KeyWait, %key%, T1
        if ErrorLevel
            return
    }
    if WinActive("ahk_id " window)
        ShowCleanupStatus(CleanSelectionOrClipboard(window))
return

ClearCleanupStatus:
    ToolTip
return

ShowCleanupStatus(message) {
    ToolTip, %message%
    SetTimer, ClearCleanupStatus, -1800
}

CleanSelectionOrClipboard(window) {
    WinGet, app, ProcessName, ahk_id %window%
    selection := ""
    ; 这些编辑器在没有选区时也可能用 Ctrl+C 复制当前行。
    copiesCurrentLine := RegExMatch(app, "i)^(Obsidian|Code|Code - Insiders|Cursor|Windsurf|VSCodium)\.exe$")
    if (!copiesCurrentLine || HasTextSelection()) {
        savedClipboard := ClipboardAll
        if !WinActive("ahk_id " window)
            return "窗口已切换，本次清理已取消。"
        Clipboard := ""
        if (DllCall("CountClipboardFormats", "Int") != 0)
            return "剪贴板暂时被占用，请再按一次。"
        Send ^c
        ClipWait, 0.5
        if !ErrorLevel {
            selection := ReadClipboardText()
            if (selection != "")
                htmlSize := ReadClipboardHtml(clipboardHtml)
        }
        Clipboard := savedClipboard
        if (copiesCurrentLine && selection = "")
            return "未能读取选区，请再按一次。"
    }

    replaceSelection := selection != ""
    source := replaceSelection ? selection : ReadClipboardText()
    if (source = "")
        return "选区和剪贴板均无可清理的文本。"
    if !replaceSelection
        htmlSize := ReadClipboardHtml(clipboardHtml)

    sequence := DllCall("GetClipboardSequenceNumber", "UInt")
    if !RunMarkdownCleaner(source, cleaned, errorMessage, !replaceSelection, clipboardHtml, htmlSize)
        return errorMessage
    ; Python 为文档补末尾换行，替换行内选区时保留原选区的结尾。
    if (replaceSelection && !RegExMatch(selection, "[\r\n]$"))
        cleaned := RTrim(cleaned, "`r`n")
    if (cleaned = "")
        return "清理结果为空，已保留原文。"
    if (DllCall("GetClipboardSequenceNumber", "UInt") != sequence)
        return "剪贴板已更新，本次清理已取消。"
    Clipboard := cleaned
    if (StrReplace(ReadClipboardText(), "`r`n", "`n") != StrReplace(cleaned, "`r`n", "`n"))
        return "未能写入剪贴板，请再按一次。"
    if (replaceSelection && WinActive("ahk_id " window)) {
        Send ^v
        return ""
    }
    return "Markdown 已清理，可粘贴。"
}

ReadClipboardText() {
    ; CF_UNICODETEXT。剪贴板只有图片或文件时保留原数据。
    return DllCall("IsClipboardFormatAvailable", "UInt", 13) ? Clipboard : ""
}

ReadClipboardHtml(ByRef data) {
    static htmlFormat := DllCall("RegisterClipboardFormatW", "WStr", "HTML Format", "UInt")
    if (!htmlFormat || !DllCall("IsClipboardFormatAvailable", "UInt", htmlFormat))
        return 0
    Loop, 4 {
        if (opened := DllCall("OpenClipboard", "Ptr", 0))
            break
        Sleep, 10
    }
    if !opened
        return 0
    handle := pointer := 0
    try {
        handle := DllCall("GetClipboardData", "UInt", htmlFormat, "Ptr")
        if !handle
            return 0
        size := DllCall("GlobalSize", "Ptr", handle, "UPtr")
        if (!size || size > 16 * 1024 * 1024)
            return 0
        pointer := DllCall("GlobalLock", "Ptr", handle, "Ptr")
        if !pointer
            return 0
        VarSetCapacity(data, size, 0)
        DllCall("RtlMoveMemory", "Ptr", &data, "Ptr", pointer, "UPtr", size)
        return size
    } finally {
        if pointer
            DllCall("GlobalUnlock", "Ptr", handle)
        DllCall("CloseClipboard")
    }
}

RunMarkdownCleaner(text, ByRef cleaned, ByRef errorMessage := "", preserveLayout := false, ByRef clipboardHtml := "", htmlSize := 0) {
    VarSetCapacity(tempName, 520, 0)
    errorMessage := "无法创建清理所需的临时文件。"
    if !DllCall("GetTempFileNameW", "WStr", A_Temp, "WStr", "mdc", "UInt", 0, "Ptr", &tempName)
        return false
    input := StrGet(&tempName, "UTF-16")
    output := input ".md"
    htmlFile := input ".html"
    try {
        file := FileOpen(input, "w", "UTF-8")
        if !IsObject(file)
            return false
        file.Write(text)
        file.Close()

        python := ResolvePython()
        useHtml := false
        if htmlSize {
            file := FileOpen(htmlFile, "w")
            if IsObject(file) {
                bytesWritten := file.RawWrite(&clipboardHtml, htmlSize)
                file.Close()
                useHtml := bytesWritten = htmlSize
            }
        }
        command := QuoteArg(python) " " QuoteArg(A_ScriptDir "\clean_md.py") " " QuoteArg(input) " " QuoteArg(output)
        if preserveLayout
            command .= " --preserve-layout"
        if useHtml
            command .= " --clipboard-html " QuoteArg(htmlFile)
        if !RunCleanerProcess(command, errorMessage)
            return false
        errorMessage := "无法读取清理结果。"
        FileRead, cleaned, *P65001 %output%
        return !ErrorLevel
    } finally {
        FileDelete, %input%
        FileDelete, %output%
        if htmlSize
            FileDelete, %htmlFile%
    }
}

RunCleanerProcess(command, ByRef errorMessage) {
    Run, %command%, %A_ScriptDir%, Hide UseErrorLevel, pid
    if (ErrorLevel = "ERROR" || !pid) {
        errorMessage := "无法启动 Python。"
        return false
    }
    process := DllCall("OpenProcess", "UInt", 0x101000, "Int", 0, "UInt", pid, "Ptr")
    try {
        Process, WaitClose, %pid%, 4
        if ErrorLevel {
            RunWait, %A_WinDir%\System32\taskkill.exe /PID %pid% /T /F, , Hide UseErrorLevel
            errorMessage := "Markdown 清理超时，请再按一次。"
            return false
        }
        if (process && DllCall("GetExitCodeProcess", "Ptr", process, "UInt*", exitCode) && exitCode != 0) {
            errorMessage := "Markdown 清理失败（Python 退出状态 " exitCode "）。"
            return false
        }
        return true
    } finally {
        if process
            DllCall("CloseHandle", "Ptr", process)
    }
}

ResolvePython() {
    if A_Args.Length()
        return A_Args[1]

    EnvGet, searchPath, PATH
    EnvGet, localAppData, LOCALAPPDATA
    windowsApps := localAppData "\Microsoft\WindowsApps\"
    ; PATH 中的 Microsoft Store 应用别名可能排在可用的 Python 前面。
    for _, entry in StrSplit(searchPath, ";") {
        directory := Trim(entry, " `t" Chr(34))
        if (directory = "")
            continue
        candidate := RTrim(directory, "\/") "\python.exe"
        attributes := FileExist(candidate)
        if (InStr(candidate, windowsApps) != 1 && attributes && !InStr(attributes, "D"))
            return candidate
    }
    return "python.exe"
}

QuoteArg(path) {
    return Chr(34) path Chr(34)
}

HasTextSelection() {
    ; UI Automation 的 TextPattern 区分真实选区和长度为零的光标范围。
    static automation := CreateSelectionAutomation(350)
    element := pattern := ranges := 0
    try {
        if (!automation || DllCall(UiaMethod(automation, 8), "Ptr", automation, "Ptr*", element) != 0 || !element) ; GetFocusedElement
            return false
        VarSetCapacity(textPatternIid, 16, 0)
        DllCall("ole32\CLSIDFromString", "WStr", "{32EBA289-3583-42C9-9C59-3B6D9A1E9B6A}", "Ptr", &textPatternIid)
        if (DllCall(UiaMethod(element, 14), "Ptr", element, "Int", 10014, "Ptr", &textPatternIid, "Ptr*", pattern) != 0 || !pattern) ; GetCurrentPatternAs
            return false
        if (DllCall(UiaMethod(pattern, 5), "Ptr", pattern, "Ptr*", ranges) != 0 || !ranges) ; GetSelection
            return false
        if (DllCall(UiaMethod(ranges, 3), "Ptr", ranges, "Int*", count) != 0) ; Length
            return false
        Loop, %count% {
            range := 0
            if (DllCall(UiaMethod(ranges, 4), "Ptr", ranges, "Int", A_Index - 1, "Ptr*", range) != 0 || !range) ; GetElement
                continue
            result := DllCall(UiaMethod(range, 5), "Ptr", range, "Int", 0, "Ptr", range, "Int", 1, "Int*", distance) ; CompareEndpoints
            ObjRelease(range)
            if (result = 0 && distance != 0)
                return true
        }
        return false
    } finally {
        for _, pointer in [ranges, pattern, element]
            if pointer
                ObjRelease(pointer)
    }
}

CreateSelectionAutomation(timeout) {
    try {
        automation := ComObjCreate("{E22AD333-B25F-460C-83D0-0581107395C9}", "{34723AFF-0C9D-49D0-9896-7AB52DF8CD8A}")
        DllCall(UiaMethod(automation, 61), "Ptr", automation, "UInt", timeout) ; put_ConnectionTimeout
        DllCall(UiaMethod(automation, 63), "Ptr", automation, "UInt", timeout) ; put_TransactionTimeout
        return automation
    } catch {
        return 0
    }
}

UiaMethod(pointer, method) {
    return NumGet(NumGet(pointer + 0, "Ptr"), method * A_PtrSize, "Ptr")
}
