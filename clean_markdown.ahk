#NoEnv
#SingleInstance Force
#MaxThreadsPerHotkey 1
#InstallKeybdHook
SendMode Input
SetWorkingDir %A_ScriptDir%
OnExit("CloseCleaner")
SetTimer, WarmMarkdownCleaner, -50

^!m::
    window := WinExist("A")
    if WinActive("ahk_id " window)
        CleanSelectionOrClipboard(window)
    KeyWait, m
return

WarmMarkdownCleaner:
    GetCleanerWorker(ResolvePython(), false)
return

CleanSelectionOrClipboard(window) {
    WinGet, app, ProcessName, ahk_id %window%
    clipboardText := ReadClipboardText()
    htmlSize := clipboardText != "" ? ReadClipboardHtml(clipboardHtml) : 0
    selection := ""
    ; 这些编辑器在没有选区时也可能用 Ctrl+C 复制当前行。
    if (!RegExMatch(app, "i)^(Obsidian|Code|Code - Insiders|Cursor|Windsurf|VSCodium)\.exe$")
        || HasTextSelection()) {
        savedClipboard := ClipboardAll
        Clipboard := ""
        Send ^c
        ClipWait, 0.7
        if !ErrorLevel {
            selection := ReadClipboardText()
            if (selection != "")
                htmlSize := ReadClipboardHtml(clipboardHtml)
        }
        Clipboard := savedClipboard
    }

    replaceSelection := selection != ""
    source := replaceSelection ? selection : clipboardText
    if (source = "")
        return

    sequence := DllCall("GetClipboardSequenceNumber", "UInt")
    if !RunMarkdownCleaner(source, cleaned, errorMessage, !replaceSelection, clipboardHtml, htmlSize) {
        MsgBox, 16, Markdown 清理, %errorMessage%
        return
    }
    ; Python 为文档补末尾换行，替换行内选区时保留原选区的结尾。
    if (replaceSelection && !RegExMatch(selection, "[\r\n]$"))
        cleaned := RTrim(cleaned, "`r`n")
    if (cleaned = "" || DllCall("GetClipboardSequenceNumber", "UInt") != sequence)
        return
    Clipboard := cleaned
    if (replaceSelection && WinActive("ahk_id " window))
        Send ^v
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
    pending := input ".pending"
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
        if !RunWorkerRequest(python, input, output, preserveLayout, useHtml) {
            command := QuoteArg(python) " " QuoteArg(A_ScriptDir "\clean_md.py") " " QuoteArg(input) " " QuoteArg(output)
            if preserveLayout
                command .= " --preserve-layout"
            if useHtml
                command .= " --clipboard-html " QuoteArg(htmlFile)
            RunWait, %command%, %A_ScriptDir%, Hide UseErrorLevel
            exitCode := ErrorLevel
            if (exitCode != 0) {
                errorMessage := "无法运行 Markdown 清理。`nPython: " python "`n退出状态: " exitCode
                return false
            }
        }
        errorMessage := "无法读取清理结果。"
        FileRead, cleaned, *P65001 %output%
        return !ErrorLevel
    } finally {
        FileDelete, %input%
        FileDelete, %output%
        if FileExist(pending)
            FileDelete, %pending%
        if htmlSize
            FileDelete, %htmlFile%
    }
}

GetCleanerWorker(python, closing) {
    static worker := "", loadedVersion := ""
    if closing {
        if (IsObject(worker) && worker.Status = 0)
            worker.StdIn.Close()
        return ""
    }
    script := A_ScriptDir "\clean_md.py"
    FileGetTime, changed, %script%, M
    FileGetSize, size, %script%
    version := changed "|" size
    if (IsObject(worker) && worker.Status = 0) {
        if (version = loadedVersion)
            return worker
        worker.StdIn.Close()
    }

    SplitPath, python, executable, directory
    if (!directory || executable != "python.exe")
        return ""
    pythonw := directory "\pythonw.exe"
    if !FileExist(pythonw)
        return ""

    try {
        shell := ComObjCreate("WScript.Shell")
        worker := shell.Exec(QuoteArg(pythonw) " -I " QuoteArg(script) " --worker " QuoteArg(A_Temp))
        loadedVersion := version
        return worker
    } catch {
        return ""
    }
}

CloseCleaner(reason, code) {
    GetCleanerWorker("", true)
}

RunWorkerRequest(python, input, output, preserveLayout, useHtml) {
    worker := GetCleanerWorker(python, false)
    if !IsObject(worker)
        return false

    SplitPath, input, requestName
    try {
        worker.StdIn.WriteLine(requestName "|" (preserveLayout ? 1 : 0) "|" (useHtml ? 1 : 0))
        deadline := A_TickCount + 5000
        while (!FileExist(output) && worker.Status = 0 && A_TickCount < deadline)
            Sleep, 5
        if FileExist(output)
            return true
    } catch {
    }
    if (worker.Status = 0)
        worker.Terminate()
    return false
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
    static automation := ComObjCreate("{FF48DBA4-60EF-4201-AA87-54103EEF594E}", "{30CBE57D-D9D0-452A-AB13-7AC5AC4825EE}")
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

UiaMethod(pointer, method) {
    return NumGet(NumGet(pointer + 0, "Ptr"), method * A_PtrSize, "Ptr")
}
