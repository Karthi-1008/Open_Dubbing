<#
.SYNOPSIS
    Downloads an LGPL build of FFmpeg for 64-bit Windows into vendor\ffmpeg (ffmpeg.exe, ffprobe.exe
    and their DLLs). OpenDubbing.exe bundles whatever is in that folder.

.DESCRIPTION
    By default the newest stable release branch is taken from BtbN/FFmpeg-Builds
    (file name like ffmpeg-n7.1-latest-win64-lgpl-shared-7.1.zip) and its SHA-256 is checked
    against the release's checksums.sha256.

    Set FFMPEG_URL (and optionally FFMPEG_SHA256) to use a specific zip instead, for example a
    pinned build. Set GITHUB_TOKEN to avoid GitHub API rate limits (GitHub Actions does this).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\get_ffmpeg.ps1
    powershell -ExecutionPolicy Bypass -File scripts\get_ffmpeg.ps1 -Force
#>
[CmdletBinding()]
param(
    [string]$Url = $env:FFMPEG_URL,
    [string]$Sha256 = $env:FFMPEG_SHA256,
    [string]$Dest = (Join-Path (Split-Path -Parent $PSScriptRoot) "vendor\ffmpeg"),
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"      # the progress bar makes Invoke-WebRequest very slow
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Dest = [IO.Path]::GetFullPath($Dest)
if (-not $Force -and (Test-Path (Join-Path $Dest "ffmpeg.exe")) -and (Test-Path (Join-Path $Dest "ffprobe.exe"))) {
    Write-Host "FFmpeg is already in $Dest (use -Force to download it again)."
    exit 0
}

$headers = @{ "User-Agent" = "open-dubbing-build" }
if ($env:GITHUB_TOKEN) { $headers["Authorization"] = "Bearer $($env:GITHUB_TOKEN)" }

$work = Join-Path ([IO.Path]::GetTempPath()) ("open-dubbing-ffmpeg-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $work | Out-Null

try {
    if (-not $Url) {
        Write-Host "Looking up the latest LGPL build on github.com/BtbN/FFmpeg-Builds ..."
        $release = Invoke-RestMethod -Uri "https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/tags/latest" `
                                     -Headers $headers -UseBasicParsing
        $pattern = '^ffmpeg-n(\d+)\.(\d+)(\.\d+)?-latest-win64-lgpl-shared-[\d.]+\.zip$'
        $stable = @($release.assets | Where-Object { $_.name -match $pattern } | Sort-Object -Descending -Property `
            @{ Expression = { [int]([regex]::Match($_.name, $pattern).Groups[1].Value) } },
            @{ Expression = { [int]([regex]::Match($_.name, $pattern).Groups[2].Value) } })
        $asset = $stable | Select-Object -First 1
        if (-not $asset) {
            Write-Warning "No stable release-branch build found; falling back to any win64 LGPL shared build."
            $asset = $release.assets | Where-Object { $_.name -like "*win64-lgpl-shared*.zip" } | Select-Object -First 1
        }
        if (-not $asset) { throw "Could not find a win64 LGPL shared build in BtbN/FFmpeg-Builds. Set FFMPEG_URL." }
        $Url = $asset.browser_download_url

        $sumAsset = $release.assets | Where-Object { $_.name -eq "checksums.sha256" } | Select-Object -First 1
        if ($sumAsset -and -not $Sha256) {
            $sumFile = Join-Path $work "checksums.sha256"
            Invoke-WebRequest -Uri $sumAsset.browser_download_url -Headers $headers -OutFile $sumFile -UseBasicParsing
            foreach ($line in Get-Content $sumFile) {
                $parts = $line.Trim() -split '\s+'
                if ($parts.Count -ge 2 -and $parts[1].TrimStart('*') -eq $asset.name) { $Sha256 = $parts[0] }
            }
        }
    }

    $zipName = [IO.Path]::GetFileName(([Uri]$Url).AbsolutePath)
    $zip = Join-Path $work $zipName
    Write-Host "Downloading $zipName ..."
    Invoke-WebRequest -Uri $Url -OutFile $zip -UseBasicParsing

    $actual = (Get-FileHash -Algorithm SHA256 -Path $zip).Hash.ToLowerInvariant()
    if ($Sha256) {
        if ($actual -ne $Sha256.ToLowerInvariant()) {
            throw "Checksum mismatch for $zipName`n  expected $Sha256`n  got      $actual"
        }
        Write-Host "Checksum OK ($actual)"
    } else {
        Write-Warning "No checksum available to verify $zipName (sha256 $actual)."
    }

    Write-Host "Extracting ..."
    $unz = Join-Path $work "x"
    Expand-Archive -Path $zip -DestinationPath $unz -Force
    $exe = Get-ChildItem -Path $unz -Recurse -Filter "ffmpeg.exe" | Select-Object -First 1
    if (-not $exe) { throw "ffmpeg.exe was not found inside $zipName" }
    $bin = $exe.Directory.FullName
    $top = $exe.Directory.Parent.FullName

    if (Test-Path $Dest) { Remove-Item -Recurse -Force $Dest }
    New-Item -ItemType Directory -Path $Dest | Out-Null
    Copy-Item (Join-Path $bin "ffmpeg.exe"), (Join-Path $bin "ffprobe.exe") -Destination $Dest
    Get-ChildItem -Path $bin -Filter "*.dll" | Copy-Item -Destination $Dest
    $license = Get-ChildItem -Path $top -File | Where-Object { $_.Name -like "LICENSE*" } | Select-Object -First 1
    if ($license) { Copy-Item $license.FullName (Join-Path $Dest "LICENSE.txt") }

    $versionLine = (& (Join-Path $Dest "ffmpeg.exe") -hide_banner -version | Select-Object -First 1)
    @(
        "FFmpeg bundled with Open Dubbing",
        "",
        "Version : $versionLine",
        "Build   : $zipName",
        "From    : $Url",
        "SHA-256 : $actual",
        "",
        "FFmpeg is licensed under the GNU LGPL v2.1 or later (this is an LGPL build).",
        "Build scripts: https://github.com/BtbN/FFmpeg-Builds",
        "Source code  : https://ffmpeg.org/download.html#get-sources"
    ) | Set-Content -Path (Join-Path $Dest "FFMPEG_SOURCE.txt") -Encoding UTF8

    Write-Host ""
    Write-Host "FFmpeg ready in $Dest"
    Write-Host "  $versionLine"
}
finally {
    Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
}

# `ffmpeg -version | Select-Object -First 1` stops the process early, which leaves a non-zero
# $LASTEXITCODE behind even though the download worked. Report success explicitly.
exit 0
