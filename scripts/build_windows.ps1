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

Write-Host "== Guard: repository and bundle input hygiene (VW-006)"
& backend\.venv\Scripts\python.exe scripts\check_release.py --repo
if ($LASTEXITCODE -ne 0) { throw "Repository hygiene check failed." }
$bad = Get-ChildItem -Recurse -File frontend\dist, sources, models -ErrorAction SilentlyContinue |
  Where-Object { $_.Name -match '^GUID-' -or $_.Extension -in '.gz', '.sqlite3', '.sqlite', '.db', '.gguf', '.safetensors' }
if ($bad) { throw "Refusing to build: proprietary or data files found in bundle inputs:`n$($bad.FullName -join "`n")" }

Write-Host "== PyInstaller"
& backend\.venv\Scripts\pyinstaller.exe --noconfirm --clean --distpath dist --workpath build packaging\voltwrench.spec

$version = (& backend\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0,'backend'); import voltwrench; print(voltwrench.__version__)").Trim()
$exe = "dist\VoltWrench.exe"
$zip = "dist\VoltWrench-$version-windows-x64.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path $exe -DestinationPath $zip

Write-Host "== Guard: scan built artifact and generate SHA-256 (VW-006)"
& backend\.venv\Scripts\python.exe scripts\check_release.py --artifact $zip --sha256 $exe
if ($LASTEXITCODE -ne 0) { throw "Artifact hygiene check failed." }
& backend\.venv\Scripts\python.exe scripts\check_release.py --sha256 $zip
if ($LASTEXITCODE -ne 0) { throw "SHA-256 generation failed." }
Write-Host "Built: $exe"
Write-Host "Zip:   $zip"
Write-Host "Hash:  $exe.sha256 / $zip.sha256"
