# Builds the standalone Windows program into dist\VoltWrench\ and a portable zip.
# Requirements: Python 3.11+ with uv, Node.js 20+.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "== Frontend"
Push-Location frontend
npm ci --no-audit --no-fund
npm run build
Pop-Location

Write-Host "== Backend environment"
Push-Location backend
if (-not (Test-Path .venv)) { uv venv --python 3.12 .venv }
uv pip install --python .venv\Scripts\python.exe -e ".[desktop,build]"
Pop-Location

Write-Host "== Guard: no manufacturer content in the bundle inputs"
$bad = Get-ChildItem -Recurse -File frontend\dist, sources, models -ErrorAction SilentlyContinue |
  Where-Object { $_.Name -match '^GUID-' -or $_.Extension -in '.gz', '.sqlite3', '.gguf' }
if ($bad) { throw "Refusing to build: proprietary or data files found in bundle inputs:`n$($bad.FullName -join "`n")" }

Write-Host "== PyInstaller"
& backend\.venv\Scripts\pyinstaller.exe --noconfirm --clean --distpath dist --workpath build packaging\voltwrench.spec

$version = (& backend\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0,'backend'); import voltwrench; print(voltwrench.__version__)").Trim()
$zip = "dist\VoltWrench-$version-windows-x64.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path "dist\VoltWrench" -DestinationPath $zip
Write-Host "Built: dist\VoltWrench\VoltWrench.exe"
Write-Host "Zip:   $zip"
