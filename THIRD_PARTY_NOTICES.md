# Third-Party Notices

VoltWrench is licensed under the Apache License, Version 2.0 (see `LICENSE`).

This project incorporates or relies on open-source software components from the Python and JavaScript ecosystems.
Key direct dependencies include:

## Backend (Python)
- **FastAPI** — MIT License
- **Uvicorn** — BSD-3-Clause License
- **Pydantic** — MIT License
- **HTTPX** — BSD-3-Clause License
- **BeautifulSoup4** — MIT License
- **PyYAML** — MIT License
- **NumPy** — BSD-3-Clause License
- **pywebview** (desktop packaging) — BSD-3-Clause License
- **PyInstaller** (build tool) — GPL-2.0-or-later with Bootloader Exception

## Frontend (JavaScript / TypeScript)
- **React / React DOM** — MIT License
- **Vite** — MIT License
- **TypeScript** — Apache-2.0 License

## Local Inference (User-Installed, Not Bundled)
- **Ollama** — MIT License (installed separately by the user)
- **Qwen3 models** (`qwen3:14b`, `qwen3:8b`, `qwen3:4b`) — Apache-2.0 License (downloaded by the user via Ollama)
- **nomic-embed-text** — Apache-2.0 License (downloaded by the user via Ollama)

VoltWrench does **not** bundle manufacturer documentation, model weights, or databases.
For the complete transitive dependency list and exact pinned versions, inspect `backend/pyproject.toml` and `frontend/package-lock.json`.
