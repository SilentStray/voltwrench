# Documentation Acquisition Authorization (VW-008)

> **Status: Owner decision recorded (2026-12-31, Issue #9).** VoltWrench keeps **all acquisition options** available to the user (manual local file import, the user-initiated rate-limited/robots-compliant downloader with explicit legal notice, and support for authorized publisher sources). Authorization for automated download and local processing of manufacturer service manuals remains **not established** by this project; each user is responsible for verifying their own legal rights before fetching any source.

## Findings
1. **Terms of Use restriction:** Tesla's published terms include a restriction against automated scraping or harvesting of "Tesla Technology" (which applies "to the extent allowed by applicable law").
2. **No redistribution grant:** Manufacturer service documentation is copyrighted and carries no grant permitting redistribution, bundling, or public hosting. VoltWrench never bundles, commits, or redistributes manual content.
3. **Public accessibility is not permission:** The fact that certain service manual pages are publicly viewable on the web without a login does not by itself establish legal authorization for automated bulk downloading or local indexing.

## Existing Technical Guardrails
VoltWrench's downloader (`backend/voltwrench/sources/downloader.py`) enforces:
- User-initiated only, after explicit terms acknowledgement.
- Minimum 0.5 s delay between requests (default 1.0 s).
- `robots.txt` compliance.
- Immediate stop on HTTP 401/403/407, repeated 429, or CAPTCHA/login pages.
- No circumvention of access controls.

## Owner Decision Required
Before publishing a release or recommending automated acquisition, the repository owner must decide how to handle acquisition:
- **Option A (Manual local import only):** Remove or disable automated downloading for manufacturer hosts and support only user-supplied local files (HTML/PDF/Markdown) imported by the user.
- **Option B (Keep user-initiated downloader with explicit legal notice):** Retain the rate-limited, robots-compliant downloader as a user-initiated local tool with prominent notice that the user is responsible for verifying their own legal rights (e.g., right-to-repair / local law / terms of use) before fetching any source.
- **Option C (Obtain written permission / official API access):** Seek explicit authorization from the publisher before enabling automated fetching for that source.
