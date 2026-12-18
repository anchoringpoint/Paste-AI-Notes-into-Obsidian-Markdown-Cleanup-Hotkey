#NoEnv
#SingleInstance Force
#MaxThreadsPerHotkey 1
#InstallKeybdHook
SendMode Input
SetBatchLines, -1
SetWorkingDir %A_ScriptDir%

^!m::
    TraceCleanup("hotkey")
    window := WinExist("A")
    for _, key in ["m", "Alt", "Ctrl"] {
        KeyWait, %key%, T1
        if ErrorLevel {
            ShowCleanupStatus("请松开快捷键后再试。")
            TraceCleanup("release_timeout " key)
            return
        }
    }
    if !WinActive("ahk_id " window) {
        ShowCleanupStatus("窗口已切换，本次清理已取消。")
        TraceCleanup("focus_changed")
        return
    }
    SetTimer, ShowCleanupProgress, -220
    status := CleanSelectionOrClipboard(window)
    SetTimer, ShowCleanupProgress, Off
    ShowCleanupStatus(status)
    TraceCleanup("finished " status)
return

ShowCleanupProgress:
    ToolTip, 正在清理 Markdown…
return

ClearCleanupStatus:
    ToolTip
return

ShowCleanupStatus(message) {
    ToolTip, %message%
    SetTimer, ClearCleanupStatus, -1800
}

TraceCleanup(stage) {
    if FileExist(A_ScriptDir "\clean_markdown.trace")
        FileAppend, % A_Now " " DllCall("GetTickCount64", "UInt64") " " stage Chr(10), %A_Temp%\paste-ai-notes-timing.log, UTF-8
}

CleanSelectionOrClipboard(window) {
    WinGet, app, ProcessName, ahk_id %window%
    WinGet, appPid, PID, ahk_id %window%
    TraceCleanup("focus " app)
    copiesCurrentLine := RegExMatch(app, "i)^(Obsidian|Code|Code - Insiders|Cursor|Windsurf|VSCodium)\.exe$")
    browser := RegExMatch(app, "i)^(chrome|msedge|firefox|brave|vivaldi|opera)\.exe$")
    selection := (copiesCurrentLine || browser) ? TextSelectionState() : -1
    TraceCleanup("selection " selection)
    replaceSelection := false
    sequence := ClipboardSequence()
    ownsText := ClipboardOwnedBy(appPid) && DllCall("IsClipboardFormatAvailable", "UInt", 13)
    if (selection = 1 || (selection = -1 && !copiesCurrentLine && !ownsText)) {
        if !WinActive("ahk_id " window)
            return "窗口已切换，本次清理已取消。"
        Send ^c
        copyTimeout := selection = 1 ? 500 : 180
        replaceSelection := WaitForClipboardCopy(sequence, copyTimeout)
        TraceCleanup("copy_changed " replaceSelection)
        if (replaceSelection && !ClipboardOwnedBy(appPid))
            return "剪贴板已更新，本次清理已取消。"
        if (selection = 1 && !replaceSelection)
            return "未能读取选区，请再按一次。"
    }
    inputStamp := LastInputStamp()
    if !DllCall("IsClipboardFormatAvailable", "UInt", 13)
        return "选区和剪贴板均无可清理的文本。"
    owner := DllCall("GetClipboardOwner", "Ptr")
    TraceCleanup("cleaner_start")
    if !RunClipboardCleaner(sequence, owner, !replaceSelection, cleaned, snapshot, errorMessage)
        return errorMessage
    TraceCleanup("cleaner_done")
    if (cleaned = "")
        return "清理结果为空，已保留原文。"
    if !WriteCleanedClipboard(cleaned, snapshot, errorMessage)
        return errorMessage
    if (replaceSelection && LastInputStamp() = inputStamp && WinActive("ahk_id " window)
            && DllCall("GetClipboardOwner", "Ptr") = A_ScriptHwnd) {
        Send ^v
        return "Markdown 选区已清理。"
    }
    return "Markdown 已清理，可粘贴。"
}

ClipboardSequence() {
    return DllCall("GetClipboardSequenceNumber", "UInt")
}

LastInputStamp() {
    VarSetCapacity(info, 8, 0)
    NumPut(8, info, "UInt")
    return DllCall("GetLastInputInfo", "Ptr", &info) ? NumGet(info, 4, "UInt") : 0
}

WaitForClipboardCopy(ByRef sequence, timeout) {
    deadline := DllCall("GetTickCount64", "UInt64") + timeout
    Loop {
        current := ClipboardSequence()
        if (current != sequence) {
            sequence := current
            return true
        }
        if (DllCall("GetTickCount64", "UInt64") >= deadline)
            return false
        Sleep, 10
    }
}

ClipboardOwnedBy(pid) {
    owner := DllCall("GetClipboardOwner", "Ptr")
    if !owner
        return false
    DllCall("GetWindowThreadProcessId", "Ptr", owner, "UInt*", ownerPid)
    return ownerPid = pid
}

WriteCleanedClipboard(text, expectedSequence, ByRef message) {
    text := StrReplace(StrReplace(text, "`r`n", "`n"), "`n", "`r`n")
    length := StrPut(text, "UTF-16")
    data := DllCall("GlobalAlloc", "UInt", 0x42, "UPtr", length * 2, "Ptr")
    message := "未能写入剪贴板，请再按一次。"
    if !data
        return false
    opened := false
    try {
        pointer := DllCall("GlobalLock", "Ptr", data, "Ptr")
        if !pointer
            return false
        StrPut(text, pointer, length, "UTF-16")
        DllCall("GlobalUnlock", "Ptr", data)
        deadline := DllCall("GetTickCount64", "UInt64") + 250
        while !(opened := DllCall("OpenClipboard", "Ptr", A_ScriptHwnd)) {
            if (DllCall("GetTickCount64", "UInt64") >= deadline) {
                message := "剪贴板暂时被占用，请再按一次。"
                return false
            }
            Sleep, 10
        }
        if (ClipboardSequence() != expectedSequence) {
            message := "剪贴板已更新，本次清理已取消。"
            return false
        }
        if (!DllCall("EmptyClipboard") || !DllCall("SetClipboardData", "UInt", 13, "Ptr", data, "Ptr"))
            return false
        data := 0
        return true
    } finally {
        if opened
            DllCall("CloseClipboard")
        if data
            DllCall("GlobalFree", "Ptr", data, "Ptr")
    }
}

RunClipboardCleaner(sequence, owner, preserveLayout, ByRef cleaned, ByRef snapshot, ByRef errorMessage) {
    VarSetCapacity(tempName, 520, 0)
    errorMessage := "无法创建清理所需的临时文件。"
    if !DllCall("GetTempFileNameW", "WStr", A_Temp, "WStr", "mdc", "UInt", 0, "Ptr", &tempName)
        return false
    output := StrGet(&tempName, "UTF-16")
    try {
        python := ResolvePython()
        command := QuoteArg(python) " -I " QuoteArg(A_ScriptDir "\clean_md.py") " " QuoteArg(output)
            . " " QuoteArg(output) " --clipboard " sequence " " owner
        if preserveLayout
            command .= " --preserve-layout"
        if !RunCleanerProcess(command, errorMessage)
            return false
        FileRead, response, *P65001 %output%
        newline := InStr(response, "`n")
        if (ErrorLevel || !newline || !RegExMatch(SubStr(response, 1, newline - 1), "^\d+$")) {
            errorMessage := "无法读取清理结果。"
            return false
        }
        snapshot := SubStr(response, 1, newline - 1) + 0
        cleaned := SubStr(response, newline + 1)
        return true
    } finally {
        FileDelete, %output%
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
        if process {
            deadline := DllCall("GetTickCount64", "UInt64") + 3500
            while (DllCall("WaitForSingleObject", "Ptr", process, "UInt", 0, "UInt") = 258
                    && DllCall("GetTickCount64", "UInt64") < deadline)
                Sleep, 10
            timedOut := DllCall("WaitForSingleObject", "Ptr", process, "UInt", 0, "UInt") = 258
        } else {
            Process, WaitClose, %pid%, 3.5
            timedOut := ErrorLevel != 0
        }
        if timedOut {
            RunWait, %A_WinDir%\System32\taskkill.exe /PID %pid% /T /F, , Hide UseErrorLevel
            errorMessage := "Markdown 清理超时，请再按一次。"
            return false
        }
        if (process && DllCall("GetExitCodeProcess", "Ptr", process, "UInt*", exitCode) && exitCode != 0) {
            static failures := {10: "剪贴板已更新，本次清理已取消。", 11: "剪贴板没有可清理的文本。"
                , 12: "剪贴板暂时被占用，请再按一次。", 13: "无法读取剪贴板格式，请再复制一次。"}
            errorMessage := failures.HasKey(exitCode) ? failures[exitCode] : "Markdown 清理失败（Python 退出状态 " exitCode "）。"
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

TextSelectionState() {
    ; UI Automation 的 TextPattern 区分真实选区和长度为零的光标范围。
    static automation := CreateSelectionAutomation(350)
    element := pattern := ranges := 0
    try {
        if (!automation || DllCall(UiaMethod(automation, 8), "Ptr", automation, "Ptr*", element) != 0 || !element) ; GetFocusedElement
            return -1
        VarSetCapacity(textPatternIid, 16, 0)
        DllCall("ole32\CLSIDFromString", "WStr", "{32EBA289-3583-42C9-9C59-3B6D9A1E9B6A}", "Ptr", &textPatternIid)
        if (DllCall(UiaMethod(element, 14), "Ptr", element, "Int", 10014, "Ptr", &textPatternIid, "Ptr*", pattern) != 0 || !pattern) ; GetCurrentPatternAs
            return -1
        if (DllCall(UiaMethod(pattern, 5), "Ptr", pattern, "Ptr*", ranges) != 0 || !ranges) ; GetSelection
            return -1
        if (DllCall(UiaMethod(ranges, 3), "Ptr", ranges, "Int*", count) != 0) ; Length
            return -1
        Loop, %count% {
            range := 0
            if (DllCall(UiaMethod(ranges, 4), "Ptr", ranges, "Int", A_Index - 1, "Ptr*", range) != 0 || !range) ; GetElement
                continue
            result := DllCall(UiaMethod(range, 5), "Ptr", range, "Int", 0, "Ptr", range, "Int", 1, "Int*", distance) ; CompareEndpoints
            ObjRelease(range)
            if (result = 0 && distance != 0)
                return 1
        }
        return 0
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
