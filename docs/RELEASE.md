# Release & Reproducible Build Process (VW-006)

## Preconditions
1. Build from a **clean checkout** of the exact release commit (`git status --porcelain` must be empty).
2. All CI checks (`content-guard`, `backend` on Ubuntu and Windows, `frontend`) must be green on the release commit.
3. No manufacturer documentation, SQLite databases, model weights, or evaluation outputs may exist in tracked files or bundle inputs.

## Reproducible Windows Build
```powershell
git clone https://github.com/SilentStray/voltwrench.git
cd voltwrench
git checkout <exact-release-commit>
.\scripts\build_windows.ps1
```

`build_windows.ps1` performs:
1. `npm ci` + `npm run build` in `frontend/`.
2. Clean Python 3.12 virtualenv setup and editable install with `[desktop,build]` extras.
3. Repository hygiene check (`python scripts/check_release.py --repo`).
4. Bundle input scan (rejecting `GUID-*`, `.gz`, `.sqlite*`, `.db`, `.gguf`, `.safetensors`).
5. PyInstaller packaging (`packaging/voltwrench.spec`) into `dist\VoltWrench\` and `dist\VoltWrench-<version>-windows-x64.zip`.
6. Post-build artifact scan and SHA-256 checksum generation (`python scripts/check_release.py --artifact <zip> --sha256 <zip>`).

## Verifying a Release Archive
```powershell
Get-FileHash .\VoltWrench-<version>-windows-x64.zip -Algorithm SHA256
# Compare with VoltWrench-<version>-windows-x64.zip.sha256
```

## Known Limitations
- Windows standalone packaging is tested on Windows 11 x64; **clean-machine Windows install verification is pending owner sign-off**.
- Local LLM inference requires Ollama (or an OpenAI-compatible local server) installed separately by the user.
- VoltWrench does not bundle any manufacturer manuals; users must supply their own local documentation.
- Minimum GPU VRAM figures in `models/configurations/recommended.yaml` are **estimated** from single-machine measurements.
