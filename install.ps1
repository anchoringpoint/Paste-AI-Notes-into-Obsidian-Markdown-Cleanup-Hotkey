param(
    [string]$InstallDirectory = (Join-Path $env:LOCALAPPDATA 'PasteAINotes'),
    [string]$StartupDirectory = [Environment]::GetFolderPath('Startup')
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

function Install-Runtime {
    param(
        [string]$Name,
        [string]$Url,
        [string]$Sha256,
        [string]$Executable
    )

    $destination = Join-Path $InstallDirectory $Name
    $runtime = Join-Path $destination $Executable
    $receipt = Join-Path $destination '.sha256'
    if ((Test-Path -LiteralPath $runtime -PathType Leaf) -and
        (Test-Path -LiteralPath $receipt -PathType Leaf) -and
        [IO.File]::ReadAllText($receipt) -eq $Sha256) {
        return $runtime
    }

    $stage = Join-Path $InstallDirectory ('.download-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $stage | Out-Null
    try {
        $archive = Join-Path $stage 'runtime.zip'
        $extracted = Join-Path $stage 'runtime'
        Write-Host "正在下载 $Name..."
        Invoke-WebRequest -Uri $Url -UseBasicParsing -OutFile $archive -TimeoutSec 120
        $hashAlgorithm = [Security.Cryptography.SHA256]::Create()
        $stream = [IO.File]::OpenRead($archive)
        try {
            $hash = [BitConverter]::ToString($hashAlgorithm.ComputeHash($stream)).Replace('-', '')
        } finally {
            $stream.Dispose()
            $hashAlgorithm.Dispose()
        }
        if ($hash -ne $Sha256) {
            throw "$Name 下载校验失败。"
        }
        [IO.Compression.ZipFile]::ExtractToDirectory($archive, $extracted)
        if (!(Test-Path -LiteralPath (Join-Path $extracted $Executable) -PathType Leaf)) {
            throw "$Name 压缩包缺少 $Executable。"
        }
        [IO.Directory]::CreateDirectory($destination) | Out-Null
        foreach ($entry in Get-ChildItem -LiteralPath $extracted -Force) {
            Copy-Item -LiteralPath $entry.FullName -Destination $destination -Recurse -Force
        }
        [IO.File]::WriteAllText($receipt, $Sha256)
        return $runtime
    } finally {
        $resolved = Get-Item -LiteralPath $stage -Force
        if ($resolved.Parent.FullName -eq $InstallDirectory -and
            $resolved.Name -match '^\.download-[0-9a-f]{32}$' -and
            !($resolved.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            Remove-Item -LiteralPath $resolved.FullName -Recurse -Force
        }
    }
}

try {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $architecture = $env:PROCESSOR_ARCHITEW6432
    if (!$architecture) { $architecture = $env:PROCESSOR_ARCHITECTURE }

    $pythonVersion = '3.14.11'
    $pythonBuilds = @{
        AMD64 = @('amd64', '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964', 'AutoHotkeyU64.exe')
        ARM64 = @('arm64', 'e3468b4af2bec7dd6390a271f347213b1a18658b0bf33a9d2b73554a2fba536e', 'AutoHotkeyU32.exe')
        x86   = @('win32', 'f1543601436a99754e06c366269424551fe78fd204a17d08b159ff6e64ac0128', 'AutoHotkeyU32.exe')
    }
    if (!$pythonBuilds.ContainsKey($architecture)) {
        throw "不支持的处理器架构 $architecture。"
    }
    $pythonArch, $pythonHash, $ahkExecutable = $pythonBuilds[$architecture]

    $InstallDirectory = [IO.Directory]::CreateDirectory($InstallDirectory).FullName
    if (!$StartupDirectory) { throw '找不到当前用户的启动文件夹。' }
    $StartupDirectory = [IO.Directory]::CreateDirectory($StartupDirectory).FullName
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $python = Install-Runtime -Name "Python-$pythonVersion-$pythonArch" `
        -Url "https://www.python.org/ftp/python/$pythonVersion/python-$pythonVersion-embed-$pythonArch.zip" `
        -Sha256 $pythonHash -Executable 'python.exe'
    $ahk = Install-Runtime -Name 'AutoHotkey-1.1.37.02' `
        -Url 'https://github.com/AutoHotkey/AutoHotkey/releases/download/v1.1.37.02/AutoHotkey_1.1.37.02.zip' `
        -Sha256 '6F3663F7CDD25063C8C8728F5D9B07813CED8780522FD1F124BA539E2854215F' -Executable $ahkExecutable

    foreach ($name in 'clean_md.py', 'clean_markdown.ahk') {
        $source = Join-Path $PSScriptRoot $name
        $target = Join-Path $InstallDirectory $name
        if ($source -ne $target) {
            Copy-Item -LiteralPath $source -Destination $target -Force
        }
    }
    $scriptPath = Join-Path $InstallDirectory 'clean_markdown.ahk'
    $arguments = '/restart "{0}" "{1}"' -f $scriptPath, $python
    $process = Start-Process -FilePath $ahk -ArgumentList $arguments -WorkingDirectory $InstallDirectory -WindowStyle Hidden -PassThru
    if ($process.WaitForExit(500)) {
        throw "热键进程启动失败，退出码 $($process.ExitCode)。"
    }

    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut((Join-Path $StartupDirectory 'Paste AI Notes.lnk'))
    $shortcut.TargetPath = $ahk
    $shortcut.Arguments = $arguments
    $shortcut.WorkingDirectory = $InstallDirectory
    $shortcut.Description = 'Paste AI Notes into Obsidian (Ctrl+Alt+M)'
    $shortcut.Save()

    Write-Host '安装完成。热键 Ctrl+Alt+M 已启动，下次登录 Windows 时会自动运行。'
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
