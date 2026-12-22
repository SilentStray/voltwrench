# ADR-0001: One Python package with sub-packages instead of a multi-package monorepo

Status: accepted (2026-12-22)

**Context.** The brief suggested `packages/vehicle-identification`, `packages/retrieval`, etc.
**Decision.** Implement them as sub-packages of `backend/voltwrench` (`vehicles`, `retrieval`, `ingestion`, `inference`,
`citations`, `safety`, `diagnostics`, `sources`, `recalls`).
**Why.** Same module boundaries, but one install, one version, one PyInstaller bundle, no cross-package release
choreography. Splitting later is mechanical if a second consumer appears.
