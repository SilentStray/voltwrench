# ADR-0008: Desktop program = PyInstaller bundle + native webview

Status: accepted

**Decision.** `voltwrench.desktop` starts the API on a random loopback port and opens it in a pywebview window
(WebView2 on Windows). PyInstaller builds a one-folder bundle; data lives next to the exe (portable) or in the
per-user app-data folder.
**Why.** Reuses the tested web UI and API unchanged; no Electron/Node runtime; small. Alternatives (Tauri, Electron)
add a second toolchain.
