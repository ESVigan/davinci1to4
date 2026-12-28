param(
    [switch]$Quiet,
    [string]$Destination = ''
)

$ErrorActionPreference = 'Stop'
$pluginName = '达芬奇片段上色'
$sourceDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$isCustom = -not [string]::IsNullOrWhiteSpace($Destination)
$root = if ($isCustom) { $Destination } else { Join-Path $env:ProgramData 'Blackmagic Design\DaVinci Resolve\Support\Workflow Integration Plugins' }

function Test-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not $isCustom -and -not (Test-Admin)) {
    try {
        $arguments = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"' + $PSCommandPath + '"'))
        Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList $arguments
    } catch {
        Write-Host ('无法请求管理员权限：' + $_.Exception.Message) -ForegroundColor Red
        if (-not $Quiet) { Read-Host '按回车键退出' }
        exit 1
    }
    exit 0
}

try {
    $mainSource = Join-Path $sourceDir ($pluginName + '.py')
    $helperSource = Join-Path $sourceDir 'ResolveColorToolSupport\export_batch.py'
    $subtitleSource = Join-Path $sourceDir 'ResolveColorToolSupport\subtitle_worker.py'
    $checkSource = Join-Path $sourceDir 'ResolveColorToolSupport\check.png'
    $updateSource = Join-Path $sourceDir 'ResolveColorToolSupport\update.ps1'
    foreach ($file in @($mainSource, $helperSource, $checkSource, $subtitleSource, $updateSource)) {
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
            throw ('安装包不完整，缺少文件：' + $file)
        }
    }

    $supportDest = Join-Path $root 'ResolveColorToolSupport'
    New-Item -ItemType Directory -Force -Path $supportDest | Out-Null

    $changes = @()
    try {
        foreach ($file in @($updateSource, $helperSource, $checkSource, $subtitleSource, $mainSource)) {
            $dir = if ($file -eq $mainSource) { $root } else { $supportDest }
            $dest = Join-Path $dir (Split-Path $file -Leaf)
            $prior = $null
            if (Test-Path -LiteralPath $dest -PathType Leaf) { $prior = [IO.File]::ReadAllBytes($dest) }
            $changes += @{ Path = $dest; Prior = $prior }
            [IO.File]::WriteAllBytes($dest, [IO.File]::ReadAllBytes($file))
            if ((Get-FileHash -LiteralPath $dest).Hash -ne (Get-FileHash -LiteralPath $file).Hash) { throw '文件校验失败' }
        }
    } catch {
        $failure = $_
        foreach ($change in $changes) {
            try {
                if ($null -ne $change.Prior) { [IO.File]::WriteAllBytes($change.Path, $change.Prior) }
                elseif ([IO.File]::Exists($change.Path)) { [IO.File]::Delete($change.Path) }
            } catch { Write-Warning ('无法还原：' + $change.Path) }
        }
        throw $failure
    }

    try {
        Get-Item -LiteralPath (Join-Path $root ($pluginName + '.py')) | Unblock-File -ErrorAction SilentlyContinue
        Get-ChildItem -LiteralPath $supportDest -File | Unblock-File -ErrorAction SilentlyContinue
    } catch { }

    if (-not $Quiet) {
        Write-Host ''
        Write-Host '安装完成：' $pluginName -ForegroundColor Green
        Write-Host ('安装位置：' + $root)
        Write-Host '请重启 DaVinci Resolve Studio，然后打开：工作区 → 流程整合 → 达芬奇片段上色'
        $running = Get-Process -Name Resolve -ErrorAction SilentlyContinue
        if ($running) {
            Write-Host '检测到达芬奇正在运行，请完全退出后重新启动。' -ForegroundColor Yellow
        }
        Write-Host ''
        Read-Host '按回车键退出'
    }
} catch {
    Write-Host ''
    Write-Host ('安装失败：' + $_.Exception.Message) -ForegroundColor Red
    if (-not $Quiet) { Read-Host '按回车键退出' }
    exit 1
}
