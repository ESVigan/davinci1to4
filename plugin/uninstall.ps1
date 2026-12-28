param(
    [switch]$Quiet,
    [string]$Destination = ''
)

$ErrorActionPreference = 'Stop'
$pluginName = '达芬奇片段上色'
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
    $mainFile = Join-Path $root ($pluginName + '.py')
    $supportDir = Join-Path $root 'ResolveColorToolSupport'
    if (Test-Path -LiteralPath $mainFile) { Remove-Item -LiteralPath $mainFile -Force }
    if (Test-Path -LiteralPath $supportDir) { Remove-Item -LiteralPath $supportDir -Recurse -Force }

    if (-not $Quiet) {
        Write-Host ''
        Write-Host '卸载完成。已保留已有导出文件和用户设置。' -ForegroundColor Green
        Write-Host '请重启 DaVinci Resolve Studio。'
        $running = Get-Process -Name Resolve -ErrorAction SilentlyContinue
        if ($running) {
            Write-Host '检测到达芬奇正在运行，请完全退出后重新启动。' -ForegroundColor Yellow
        }
        Write-Host ''
        Read-Host '按回车键退出'
    }
} catch {
    Write-Host ''
    Write-Host ('卸载失败：' + $_.Exception.Message) -ForegroundColor Red
    if (-not $Quiet) { Read-Host '按回车键退出' }
    exit 1
}
