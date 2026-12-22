# ADR-0006: Manuals are downloaded by each user; never redistributed

Status: accepted (decided with the project owner, 2026-12-22)

**Context.** All Tesla service manuals checked on 2026-12-22 are publicly reachable without login. They are
copyrighted; no licence grants redistribution. Tesla's Payment Terms prohibit, "to the extent allowed by applicable
law", scraping or extracting data from "Tesla Technology"; it is not stated whether public documentation is covered.
**Decision.** Ship no manufacturer content. Provide an in-app downloader that runs only when the user clicks Download
after reading the source's terms summary and link; rate-limited (≥0.5 s, default 1 s), resumable, conditional
requests, robots.txt checked, stops on 401/403/407/429-twice/CAPTCHA/login pages; never authenticates or evades.
Registry value `automated_retrieval: user_initiated` distinguishes this from unattended acquisition
(`permitted`), which remains reserved for sources that allow it (NHTSA).
**Consequence.** Each user decides whether downloading is appropriate where they live. The repository, releases,
CI artifacts and evaluation results must never contain manual content (enforced by `.gitignore`, CI and the build script).
