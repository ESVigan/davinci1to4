#requires -Version 5.1
<#
.SYNOPSIS
    达芬奇片段上色（原生版）更新检查 / 下载脚本（Windows PowerShell 5.1，UTF-8 带 BOM）

.DESCRIPTION
    从 GitHub 发布页检查最新正式版，可选下载指定版本。
    - 数据源：https://api.github.com/repos/ESVigan/davinci1to4/releases/latest
    - 仅当「目标版本 比 当前版本 新」且「目标版本 等于 最新正式版」时才下载，
      防止降级或下载非最新版本。
    - 固定资产：davinci1to4-v<版本>.zip
    - 下载后用 GitHub 提供的 sha256 digest 校验，校验通过才保留。
    - 保存到用户「下载」目录下的独立目录，并用资源管理器打开该目录。
    - 只下载、不解压、不运行下载内容。

.PARAMETER CurrentVersion
    当前已安装版本号，默认 1.2.1。

.PARAMETER ResultPath
    结果 JSON 的写入路径（原子写入，UTF-8 无 BOM）。
    格式：{"state":"...","version":"...","message":"...","path":"..."}
    state 取值：available（有新版未下载）/ current（已最新）/ failed（失败）/ downloaded（已下载）。

.PARAMETER DownloadVersion
    要下载的版本号。省略则只检查不下载；填写时需满足上面的守卫条件。

.EXAMPLE
    .\update.ps1 -CurrentVersion 1.2.1 -ResultPath .\update-result.json
    只检查是否有新版本。

.EXAMPLE
    .\update.ps1 -CurrentVersion 1.2.1 -ResultPath .\update-result.json -DownloadVersion 1.2.1
    若 1.2.1 是最新正式版则下载并校验。

.NOTES
    退出码：0 = current / available / downloaded；1 = failed。
#>
[CmdletBinding()]
param(
    [Parameter()]
    [string]$CurrentVersion = '1.2.1',

    [Parameter(Mandatory = $true)]
    [string]$ResultPath,

    [Parameter()]
    [string]$DownloadVersion = ''
)

$ErrorActionPreference = 'Stop'

# PowerShell 5.1 默认仅启用 TLS 1.0/1.1，需显式启用 TLS 1.2 才能访问 GitHub
[Net.ServicePointManager]::SecurityProtocol =
    [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$ApiUrl = 'https://api.github.com/repos/ESVigan/davinci1to4/releases/latest'

# 请求 releases/latest 元数据：需要 Accept 才能拿到资产 digest（sha256）
$ApiHeaders = @{
    'User-Agent' = 'davinci1to4-updater'
    'Accept'     = 'application/vnd.github+json'
}

# 下载资产（zip / 边车校验文件）时只带 User-Agent，避免把 Accept 带给重定向后的对象存储
$DownloadHeaders = @{
    'User-Agent' = 'davinci1to4-updater'
}

function Get-VersionString([string]$Version) {
    if ([string]::IsNullOrWhiteSpace($Version)) { return '' }
    $v = $Version.Trim()
    if ($v -match '^[vV]') { $v = $v.Substring(1) }
    $m = [regex]::Match($v, '^[0-9]+(\.[0-9]+){2}$')
    if (-not $m.Success) { return '' }
    return $m.Value
}

function ConvertTo-Version([string]$Version) {
    if ([string]::IsNullOrWhiteSpace($Version)) { return $null }
    $v = $Version.Trim()
    if ($v -match '^[vV]') { $v = $v.Substring(1) }
    $m = [regex]::Match($v, '^[0-9]+(\.[0-9]+)*')
    if (-not $m.Success) { return $null }
    $segs = @($m.Value -split '\.')
    if ($segs.Count -lt 2) { return $null }
    while ($segs.Count -lt 3) { $segs += '0' }
    if ($segs.Count -gt 4) { $segs = $segs[0..3] }
    try { return [version]($segs -join '.') } catch { return $null }
}

function Compare-Version([string]$Left, [string]$Right) {
    # 返回 1（左>右）、-1（左<右）、0（相等）
    $l = ConvertTo-Version $Left
    $r = ConvertTo-Version $Right
    if ($null -eq $l -or $null -eq $r) {
        return [string]::Compare($Left, $Right, $true)
    }
    if ($l -gt $r) { return 1 }
    if ($l -lt $r) { return -1 }
    return 0
}

function Normalize-Digest([string]$Digest) {
    if ([string]::IsNullOrWhiteSpace($Digest)) { return $null }
    $d = ($Digest.Trim() -split '\s+')[0]
    $d = $d -replace '^sha256[:\s]*', ''
    $d = $d.ToLowerInvariant()
    if ($d -match '^[0-9a-f]{64}$') { return $d }
    return $null
}

function Write-ResultJson([string]$State, [string]$Version, [string]$Message, [string]$Path) {
    $obj = [ordered]@{
        state   = $State
        version = $Version
        message = $Message
        path    = $Path
    }
    $json = ConvertTo-Json -InputObject $obj -Compress

    # 原子写入：先写同目录临时文件，再重命名覆盖
    $dir = Split-Path -Parent $ResultPath
    if ($dir -and -not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
    $tmp = Join-Path $dir ('.' + [System.IO.Path]::GetFileName($ResultPath) + '.' +
        [guid]::NewGuid().ToString('N') + '.tmp')
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($tmp, $json, $utf8)
    Move-Item -LiteralPath $tmp -Destination $ResultPath -Force
}

function Complete-Result([string]$State, [string]$Version, [string]$Message, [string]$Path, [int]$Code = 0) {
    Write-ResultJson $State $Version $Message $Path
    exit $Code
}

function Get-Release([string]$Url) {
    try {
        return Invoke-RestMethod -Uri $Url -Headers $ApiHeaders -Method Get -UseBasicParsing -TimeoutSec 15
    } catch {
        # Shared networks often exhaust the anonymous API quota. The official
        # release page also exposes the tag and GitHub-generated asset digest.
        $base = 'https://github.com/ESVigan/davinci1to4/releases'
        $page = Invoke-WebRequest -UseBasicParsing -Uri "$base/latest" -TimeoutSec 25
        $uri = $page.BaseResponse.ResponseUri
        if (!$uri) { $uri = $page.BaseResponse.RequestMessage.RequestUri }
        if ($uri.AbsoluteUri -cnotmatch ('^' + [regex]::Escape($base) + '/tag/(v[0-9]+\.[0-9]+\.[0-9]+)$')) { throw '发布地址异常' }
        $tag = $Matches[1]
        $name = "davinci1to4-$tag.zip"
        $link = "$base/download/$tag/$name"
        $assets = @()
        if ($DownloadVersion) {
            $html = (Invoke-WebRequest -UseBasicParsing -Uri "$base/expanded_assets/$tag" -TimeoutSec 25).Content
            foreach ($row in ($html -split '</li>')) {
                if ($row.Contains('href="' + ([uri]$link).AbsolutePath + '"') -and $row -match 'sha256:[a-f0-9]{64}') {
                    $assets = @(@{name=$name; browser_download_url=$link; digest=$Matches[0]})
                    break
                }
            }
        }
        return @{tag_name=$tag; assets=$assets; draft=$false; prerelease=$false}
    }
}

function Download-File([string]$Url, [string]$OutFile) {
    Invoke-WebRequest -Uri $Url -Headers $DownloadHeaders -OutFile $OutFile -UseBasicParsing -TimeoutSec 300
}

# ---------- 主流程 ----------
$latestStr  = ''
$targetStr  = ''
$currentStr = Get-VersionString $CurrentVersion
if ($currentStr -eq '') {
    Complete-Result 'failed' '' "无法解析当前版本号：$CurrentVersion" '' 1
}

try {
    $release = $null
    try {
        $release = Get-Release $ApiUrl
    } catch {
        throw "无法从 GitHub 获取最新发布：$($_.Exception.Message)"
    }

    $latestRaw = $release.tag_name
    if ($latestRaw -cnotmatch '^v[0-9]+\.[0-9]+\.[0-9]+$') { throw '非标准正式版标签' }
    $latestStr = Get-VersionString $latestRaw
    if ($latestStr -eq '') {
        throw "无法从发布信息解析最新版本号（tag_name/name：$latestRaw）"
    }
    if ($release.prerelease -or $release.draft) {
        throw '最新发布为预发布或草稿，不视为正式版，跳过。'
    }

    # 最新 <= 当前：已是最新
    if ((Compare-Version $latestStr $currentStr) -le 0) {
        Complete-Result 'current' $currentStr "已是最新版本（当前 $currentStr，官方最新 $latestStr）" '' 0
    }

    # 有更新，但未指定下载版本：仅报告
    if ([string]::IsNullOrWhiteSpace($DownloadVersion)) {
        Complete-Result 'available' $latestStr "发现新版本 $latestStr（当前 $currentStr）" '' 0
    }

    $targetStr = Get-VersionString $DownloadVersion
    if ($targetStr -eq '') {
        Complete-Result 'failed' $latestStr "无法解析目标版本号：$DownloadVersion" '' 1
    }

    # 守卫 1：目标必须比当前新（禁止降级）
    if ((Compare-Version $targetStr $currentStr) -le 0) {
        Complete-Result 'current' $currentStr "目标版本 $targetStr 不高于当前 $currentStr，跳过下载（官方最新 $latestStr）" '' 0
    }
    # 守卫 2：目标必须等于最新正式版（禁止下载非最新版本）
    if ((Compare-Version $targetStr $latestStr) -ne 0) {
        Complete-Result 'available' $latestStr "目标版本 $targetStr 不是最新正式版 $latestStr，仅报告不下载" '' 0
    }

    # 固定资产名
    $assetName = "davinci1to4-v$targetStr.zip"
    $asset = $null
    foreach ($a in @($release.assets)) {
        if ($a.name -eq $assetName) { $asset = $a; break }
    }
    if ($null -eq $asset) {
        throw "未在发布 $latestStr 中找到资产 $assetName"
    }
    if ([string]::IsNullOrWhiteSpace($asset.browser_download_url)) {
        throw "资产 $assetName 缺少下载地址"
    }

    if ($asset.browser_download_url -cne "https://github.com/ESVigan/davinci1to4/releases/download/v$targetStr/$assetName") { throw '下载地址不匹配' }
    if ($asset.digest -notmatch '^sha256:[0-9a-f]{64}$') { throw '缺少 GitHub SHA-256 摘要' }
    $digest = Normalize-Digest $asset.digest
    if ($null -eq $digest) {
        throw "无法获取官方 sha256（资产 $assetName），终止下载"
    }

    # 目标目录：用户「下载」目录下的独立目录
    $downloads = Join-Path ([Environment]::GetFolderPath('UserProfile')) 'Downloads'
    $destDir = Join-Path $downloads ("达芬奇片段上色-v$targetStr")
    if (-not (Test-Path -LiteralPath $destDir)) {
        New-Item -ItemType Directory -Path $destDir -Force | Out-Null
    }

    $finalZip = Join-Path $destDir $assetName
    $tmpZip = Join-Path $destDir ('.' + $assetName + '.' + [guid]::NewGuid().ToString('N') + '.part')

    try {
        Download-File $asset.browser_download_url $tmpZip
        $local = (Get-FileHash -Algorithm SHA256 -LiteralPath $tmpZip).Hash.ToLowerInvariant()
        if ($local -ne $digest) {
            throw "sha256 校验失败（期望 $digest，实际 $local）"
        }
        Move-Item -LiteralPath $tmpZip -Destination $finalZip -Force
    } catch {
        if (Test-Path -LiteralPath $tmpZip) {
            Remove-Item -LiteralPath $tmpZip -Force -ErrorAction SilentlyContinue
        }
        throw
    }

    # 打开资源管理器定位到下载目录（不自动运行下载内容；
    # 设置 DAVINCI1TO4_NO_EXPLORER=1 时跳过，供离线测试 / CI 使用）
    if ($env:DAVINCI1TO4_NO_EXPLORER -ne '1') {
        Start-Process explorer.exe -ArgumentList ('"{0}"' -f $destDir)
    }

    Complete-Result 'downloaded' $targetStr "已下载并校验通过 $assetName，未自动运行" $finalZip 0
}
catch {
    $errMsg = $_.Exception.Message
    $reportVer = $targetStr
    if (-not $reportVer) { $reportVer = $latestStr }
    if (-not $reportVer) { $reportVer = $currentStr }
    try { Write-ResultJson 'failed' $reportVer $errMsg '' } catch { }
    exit 1
}
