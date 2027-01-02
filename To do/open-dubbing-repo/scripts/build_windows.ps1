<#
.SYNOPSIS
    Builds Open Dubbing for Windows: runs the tests, bundles FFmpeg and produces
      dist\release\OpenDubbing-<version>-win64.exe            (single file, double-click)
      dist\release\OpenDubbing-<version>-win64-portable.zip   (same app as a folder, starts faster)
      dist\release\SHA256SUMS.txt
      dist\release\RELEASE_NOTES.md

.DESCRIPTION
    Needs 64-bit Python 3.10+ (3.12 recommended) and an internet connection (pip + FFmpeg download).
    Nothing is installed system-wide: a virtual environment is created in .venv-build.

    Run from the repository root:
        powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
    or just double-click build.bat.

.PARAMETER Python       Python to use (default: "python"; try "py -3.12" style by passing the full path).
.PARAMETER NoVenv       Use the current Python environment instead of creating .venv-build (CI does this).
.PARAMETER Full         Also run the slow end-to-end tests (encodes small test films; ~2 minutes).
.PARAMETER SkipTests    Skip pytest.
.PARAMETER SkipSelfTest Skip running the built exe's own self-test (not recommended).
#>
[CmdletBinding()]
param(
    [string]$Python = "python",
    [switch]$NoVenv,
    [switch]$Full,
    [switch]$SkipTests,
    [switch]$SkipSelfTest
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Step($text) { Write-Host ""; Write-Host "==> $text" -ForegroundColor Cyan }
function Run {
    # Run a native command and stop if it fails (PowerShell does not do this on its own).
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed ($LASTEXITCODE): $Exe $($Arguments -join ' ')" }
}

# ----------------------------------------------------------------------------- Python
Step "Checking Python"
$py = $Python
if (-not $NoVenv) {
    $venv = Join-Path $Root ".venv-build"
    $venvPy = Join-Path $venv "Scripts\python.exe"
    if (-not (Test-Path $venvPy)) {
        Run $Python @("-m", "venv", $venv)
    }
    $py = $venvPy
}
Run $py @("-c", "import struct, sys; sys.exit(0 if struct.calcsize('P') == 8 and sys.version_info >= (3, 10) else 1)")
Run $py @("-c", "import sys; print('Python', sys.version.split()[0])")

Step "Installing build requirements"
Run $py @("-m", "pip", "install", "--disable-pip-version-check", "--upgrade", "pip")
Run $py @("-m", "pip", "install", "--disable-pip-version-check", "-r", "requirements-build.txt")

# ----------------------------------------------------------------------------- FFmpeg
Step "Getting FFmpeg (LGPL build)"
& (Join-Path $PSScriptRoot "get_ffmpeg.ps1")
if ($LASTEXITCODE -ne 0) { throw "get_ffmpeg.ps1 failed" }

# ----------------------------------------------------------------------------- tests
if (-not $SkipTests) {
    Step "Running tests"
    $env:QT_QPA_PLATFORM = "offscreen"
    if ($Full) { Run $py @("-m", "pytest", "-q") }
    else { Run $py @("-m", "pytest", "-q", "-m", "not slow") }
    Remove-Item Env:\QT_QPA_PLATFORM -ErrorAction SilentlyContinue
}

# ----------------------------------------------------------------------------- build
$version = (& $py -c "import sys; sys.path.insert(0, 'src'); import open_dubbing; print(open_dubbing.__version__)").Trim()
if ($LASTEXITCODE -ne 0 -or -not $version) { throw "Could not read the version from src\open_dubbing\__init__.py" }
Write-Host "Open Dubbing $version"

Step "Writing version info"
Run $py @("packaging\make_version_info.py")

if (Test-Path "dist") { Remove-Item -Recurse -Force "dist" }

Step "Building the single-file exe (this takes a few minutes)"
Remove-Item Env:\OPEN_DUBBING_ONEDIR -ErrorAction SilentlyContinue
Run $py @("-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
          "--workpath", "build\onefile", "--distpath", "dist", "packaging\open_dubbing.spec")

Step "Building the portable folder"
$env:OPEN_DUBBING_ONEDIR = "1"
Run $py @("-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
          "--workpath", "build\onedir", "--distpath", "dist", "packaging\open_dubbing.spec")
Remove-Item Env:\OPEN_DUBBING_ONEDIR -ErrorAction SilentlyContinue

$single = Join-Path $Root "dist\OpenDubbing.exe"
$folder = Join-Path $Root "dist\OpenDubbing"
if (-not (Test-Path $single)) { throw "dist\OpenDubbing.exe was not produced" }
if (-not (Test-Path (Join-Path $folder "OpenDubbing.exe"))) { throw "dist\OpenDubbing\OpenDubbing.exe was not produced" }

# ----------------------------------------------------------------------------- self-test
$out = Join-Path $Root "dist\release"
New-Item -ItemType Directory -Force -Path $out | Out-Null

function Invoke-SelfTest {
    param([string]$Exe, [string]$Label, [switch]$Quick)
    $report = Join-Path $out "selftest-$Label.txt"
    $argList = @("--self-test", "--self-test-report", ('"' + $report + '"'))
    if ($Quick) { $argList += "--quick" }
    Write-Host "Self-test ($Label) ..."
    $p = Start-Process -FilePath $Exe -ArgumentList $argList -Wait -PassThru -WindowStyle Hidden
    if (Test-Path $report) { Get-Content $report | Select-Object -Last 6 | ForEach-Object { Write-Host "   $_" } }
    if ($p.ExitCode -ne 0) { throw "Self-test of $Label FAILED (exit code $($p.ExitCode)). See $report" }
}

if (-not $SkipSelfTest) {
    Step "Self-testing the built app (runs a complete job on a generated film)"
    Invoke-SelfTest -Exe $single -Label "single-file"
    Invoke-SelfTest -Exe (Join-Path $folder "OpenDubbing.exe") -Label "portable" -Quick
}

# ----------------------------------------------------------------------------- package
Step "Packaging"
$exeName = "OpenDubbing-$version-win64.exe"
$zipName = "OpenDubbing-$version-win64-portable.zip"
Copy-Item $single (Join-Path $out $exeName)

foreach ($f in "LICENSE", "THIRD_PARTY_NOTICES.md", "README.md") {
    if (Test-Path $f) { Copy-Item $f $folder }
}
$zipPath = Join-Path $out $zipName
if (Test-Path $zipPath) { Remove-Item $zipPath }
Compress-Archive -Path $folder -DestinationPath $zipPath -CompressionLevel Optimal

$sums = foreach ($n in $exeName, $zipName) {
    $h = (Get-FileHash -Algorithm SHA256 -Path (Join-Path $out $n)).Hash.ToLowerInvariant()
    "$h  $n"
}
[IO.File]::WriteAllText((Join-Path $out "SHA256SUMS.txt"), (($sums -join "`n") + "`n"), (New-Object Text.UTF8Encoding($false)))

# release notes = the CHANGELOG section of this version
$notes = "Open Dubbing $version"
if (Test-Path "CHANGELOG.md") {
    $cl = Get-Content "CHANGELOG.md" -Raw
    $m = [regex]::Match($cl, "(?ms)^## \[" + [regex]::Escape($version) + "\][^\r\n]*\r?\n(.*?)(?=^## \[|\z)")
    if ($m.Success) { $notes = $m.Groups[1].Value.Trim() }
}
$notes += @"


---
**Which file?**
- ``$exeName`` - one file, double-click to run.
- ``$zipName`` - the same app as a folder: unzip, run ``OpenDubbing.exe``. Starts a little faster.

SHA-256 checksums are in ``SHA256SUMS.txt``. Windows may show a SmartScreen warning because the app is not code-signed: choose *More info* then *Run anyway*.
"@
[IO.File]::WriteAllText((Join-Path $out "RELEASE_NOTES.md"), $notes, (New-Object Text.UTF8Encoding($false)))

Write-Host ""
Write-Host "Done. Files in dist\release:" -ForegroundColor Green
Get-ChildItem $out | ForEach-Object { "{0,10:N1} MB  {1}" -f ($_.Length / 1MB), $_.Name } | Write-Host
