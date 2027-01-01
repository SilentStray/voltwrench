"""HTTP API and static frontend."""
from __future__ import annotations

import json
import re
import secrets
import threading
import uuid
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..assistant.pipeline import ask
from ..config import REPO_ROOT, get_settings
from ..db import get_conn, jloads, tx
from ..diagnostics import repairs as rp
from ..inference.backends import InferenceUnavailable, get_backend, resolve_model
from ..ingestion.pipeline import ImportRefused, import_path, resume_job
from ..netguard import ONLINE_ALLOWLIST, OutboundBlocked, is_loopback
from ..recalls import nhtsa
from ..retrieval.search import get_chunk, index_embeddings, search
from ..sources.registry import all_sources
from ..vehicles import profiles
from ..vehicles.catalog import PROFILE_ATTRIBUTES, applicability, attr_value, load_catalog
from ..vehicles.vin import decode_vin
from .printable import render_repair
from .. import appsettings
from ..inference import manager as ai
from ..sources import downloader

app = FastAPI(title="VoltWrench", version=__version__, docs_url="/api/docs", openapi_url="/api/openapi.json")
_jobs_lock = threading.Lock()
_bg: dict[str, dict] = {}


@app.middleware("http")
async def security(request: Request, call_next):
    s = get_settings()
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()
    lan = not is_loopback(s.host)
    if not lan and not is_loopback(host):
        return JSONResponse({"detail": "Host not allowed (DNS-rebinding protection)."}, status_code=421)
    if s.access_token and request.url.path.startswith("/api"):
        tok = request.headers.get("authorization", "").removeprefix("Bearer ").strip() or request.cookies.get("voltwrench_token", "")
        if not secrets.compare_digest(tok, s.access_token):
            return JSONResponse({"detail": "Access token required"}, status_code=401)
    resp: Response = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    return resp


def _err(e: Exception, code: int = 400):
    raise HTTPException(status_code=code, detail=str(e))


# ---------------------------------------------------------------- system
@app.get("/api/health")
def health():
    s = get_settings()
    c = get_conn()
    llm: dict = {"backend": s.llm_backend, "url": s.llm_base_url}
    try:
        models = get_backend().list_models()
        llm.update(reachable=True, models=len(models))
        try:
            llm["model"] = resolve_model()
        except InferenceUnavailable as e:
            llm["model_error"] = str(e)
    except InferenceUnavailable as e:
        llm.update(reachable=False, error=str(e))
    return {
        "version": __version__, "llm": llm, "embed_model": s.embed_model, "online_enabled": appsettings.online_enabled(),
        "online_hosts": ONLINE_ALLOWLIST if appsettings.online_enabled() else {},
        "documents": c.execute("SELECT count(*) FROM documents WHERE status='active'").fetchone()[0],
        "vehicles": c.execute("SELECT count(*) FROM vehicles").fetchone()[0],
        "repairs_open": c.execute("SELECT count(*) FROM repairs WHERE status!='closed'").fetchone()[0],
        "bind": s.host, "lan_exposed": not is_loopback(s.host),
    }


@app.get("/api/catalog")
def catalog():
    return {"catalog": load_catalog(), "attributes": PROFILE_ATTRIBUTES}


# ---------------------------------------------------------------- vehicles
@app.get("/api/vehicles")
def vehicles():
    return profiles.list_vehicles()


@app.post("/api/vehicles")
def vehicle_create(body: dict = Body(...)):
    try:
        return profiles.create_vehicle(body.get("label", ""), body.get("vin"), body.get("attributes"))
    except profiles.ProfileError as e:
        _err(e)


@app.get("/api/vehicles/{vid}")
def vehicle_get(vid: int):
    v = profiles.get_vehicle(vid)
    if not v:
        _err(KeyError("Vehicle not found"), 404)
    return v


@app.patch("/api/vehicles/{vid}")
def vehicle_update(vid: int, body: dict = Body(...)):
    try:
        return profiles.update_vehicle(vid, body.get("label"), body.get("attributes"))
    except profiles.ProfileError as e:
        _err(e)


@app.delete("/api/vehicles/{vid}")
def vehicle_delete(vid: int):
    profiles.delete_vehicle(vid)
    return {"ok": True}


@app.post("/api/vin/decode")
def vin_decode(body: dict = Body(...)):
    d = decode_vin(body.get("vin", ""))
    return {"vin": d.vin, "valid_format": d.valid_format, "check_digit_ok": d.check_digit_ok,
            "attributes": d.attributes, "warnings": d.warnings}


@app.post("/api/vin/vpic")
def vin_vpic(body: dict = Body(...)):
    d = decode_vin(body.get("vin", ""))
    if not d.valid_format:
        _err(ValueError("Invalid VIN"))
    try:
        return {"source": "NHTSA vPIC", "transmitted": {"vin": d.vin}, "result": nhtsa.vpic_decode(d.vin)}
    except OutboundBlocked as e:
        _err(e, 403)
    except Exception as e:  # network failure
        _err(e, 502)


# ---------------------------------------------------------------- knowledge base
@app.get("/api/sources")
def sources():
    return [s.model_dump() | {"automated_acquisition_enabled": s.automated_acquisition_enabled}
            for s in all_sources().values()]


DOC_TYPES = ["service_manual", "owners_manual", "electrical_reference", "release_notes", "recall", "bulletin",
             "parts_catalog", "community_note", "other"]


@app.get("/api/kb/stats")
def kb_stats():
    c = get_conn()
    by_source = [dict(r) for r in c.execute(
        "SELECT source_id, authority, count(*) n FROM documents WHERE status='active' GROUP BY source_id, authority")]
    chunks = c.execute("SELECT count(*) FROM chunks ch JOIN documents d ON d.id=ch.document_id WHERE d.status='active'").fetchone()[0]
    emb = c.execute("""SELECT count(*) FROM chunks ch JOIN documents d ON d.id=ch.document_id
                       WHERE d.status='active' AND ch.embedding IS NOT NULL""").fetchone()[0]
    specs = c.execute("SELECT count(*) FROM specs s JOIN documents d ON d.id=s.document_id WHERE d.status='active'").fetchone()[0]
    superseded = c.execute("SELECT count(*) FROM documents WHERE status='superseded'").fetchone()[0]
    failed = [dict(r) for r in c.execute(
        "SELECT job_id, path, detail, at FROM import_events WHERE outcome='failed' ORDER BY id DESC LIMIT 50")]
    docs = [{"models": jloads(r["models"], []), "generations": jloads(r["generations"], []), "doc_type": r["doc_type"]}
            for r in c.execute("SELECT models, generations, doc_type FROM documents WHERE status='active'")]
    matrix = []
    for mid, m in load_catalog()["models"].items():
        gens = m.get("generations") or [{"id": None, "label": m["name"]}]
        for g in gens:
            counts = {t: 0 for t in DOC_TYPES}
            for d in docs:
                if mid in d["models"] and (not d["generations"] or g["id"] in d["generations"]):
                    counts[d["doc_type"] if d["doc_type"] in counts else "other"] += 1
            matrix.append({"model": mid, "model_name": m["name"], "generation": g["id"], "label": g["label"],
                           "counts": counts, "total": sum(counts.values())})
    return {"documents": sum(x["n"] for x in by_source), "by_source": by_source, "chunks": chunks,
            "embedded_chunks": emb, "specs": specs, "superseded_revisions": superseded, "failed_imports": failed,
            "coverage": matrix, "doc_types": DOC_TYPES}


@app.get("/api/kb/jobs")
def kb_jobs():
    return [dict(r) for r in get_conn().execute("SELECT * FROM import_jobs ORDER BY id DESC LIMIT 50")]


@app.get("/api/kb/jobs/{jid}/events")
def kb_job_events(jid: int, outcome: str | None = None):
    q, a = "SELECT * FROM import_events WHERE job_id=?", [jid]
    if outcome:
        q += " AND outcome=?"
        a.append(outcome)
    return [dict(r) for r in get_conn().execute(q + " ORDER BY id DESC LIMIT 500", a)]


def _run_bg(kind: str, fn, *args, **kw) -> str:
    tid = uuid.uuid4().hex[:10]
    _bg[tid] = {"id": tid, "kind": kind, "status": "running", "result": None, "progress": None}

    def run():
        try:
            if kind == "embed":
                kw["progress"] = lambda n: _bg[tid].update(progress=n)
            _bg[tid].update(status="completed", result=fn(*args, **kw))
        except Exception as e:  # reported to the UI
            _bg[tid].update(status="failed", result=f"{type(e).__name__}: {e}")

    threading.Thread(target=run, daemon=True).start()
    return tid


@app.get("/api/tasks/{tid}")
def task(tid: str):
    if tid not in _bg:
        _err(KeyError("No such task"), 404)
    return _bg[tid]


@app.post("/api/kb/import")
def kb_import(body: dict = Body(...)):
    from ..sources.registry import get_source
    try:
        src = get_source(body.get("source_id", ""))
    except KeyError as e:
        _err(e)
    ok, why = src.manual_import_allowed(body.get("attestation"))
    if not ok:
        _err(ImportRefused(why), 403)
    p = Path(str(body.get("path", ""))).expanduser()
    if not p.exists():
        _err(FileNotFoundError(f"Path not found on this computer: {p}"))
    return {"task": _run_bg("import", import_path, p, src.id, body.get("attestation"), body.get("models") or None,
                            body.get("publisher") or None, body.get("doc_type") or None)}


_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


@app.post("/api/kb/upload")
async def kb_upload(source_id: str = Form(...), attestation: str = Form(""), models: str = Form(""),
                    publisher: str = Form(""), doc_type: str = Form(""), files: list[UploadFile] = File(...)):
    from ..ingestion.pipeline import ALLOWED_EXT
    from ..sources.registry import get_source
    s = get_settings()
    try:
        src = get_source(source_id)
    except KeyError as e:
        _err(e)
    ok, why = src.manual_import_allowed(attestation)
    if not ok:
        _err(ImportRefused(why), 403)
    dest = s.uploads_dir / uuid.uuid4().hex
    dest.mkdir(parents=True)
    saved = 0
    for f in files:
        name = _SAFE_NAME.sub("_", Path(f.filename or "file").name)[:150] or "file"
        if Path(name).suffix.lower() not in ALLOWED_EXT:
            continue
        target = (dest / name).resolve()
        if target.parent != dest.resolve():
            continue
        size = 0
        with open(target, "wb") as out:
            while chunk := await f.read(1 << 20):
                size += len(chunk)
                if size > s.max_upload_bytes:
                    out.close()
                    target.unlink(missing_ok=True)
                    _err(ValueError(f"{name} exceeds the upload size limit"), 413)
                out.write(chunk)
        saved += 1
    if not saved:
        _err(ValueError("No supported files (.html, .htm, .pdf, .txt, .md)"))
    model_list = [m for m in models.split(",") if m.strip()] or None
    return {"task": _run_bg("import", import_path, dest, src.id, attestation, model_list, publisher or None,
                            doc_type or None), "files": saved}


@app.post("/api/kb/jobs/{jid}/resume")
def kb_resume(jid: int):
    return {"task": _run_bg("import", resume_job, jid)}


@app.post("/api/kb/embed")
def kb_embed():
    return {"task": _run_bg("embed", index_embeddings)}


# ---------------------------------------------------------------- documents & search
@app.get("/api/documents")
def documents(q: str = "", source_id: str = "", model: str = "", limit: int = Query(200, le=1000)):
    sql = "SELECT id, title, source_id, authority, doc_type, procedure_id, section_path, models, generations, drive_side, revision, canonical_url FROM documents WHERE status='active'"
    a: list = []
    if q:
        sql += " AND (title LIKE ? OR procedure_id = ?)"
        a += [f"%{q}%", q]
    if source_id:
        sql += " AND source_id=?"
        a.append(source_id)
    if model:
        sql += " AND models LIKE ?"
        a.append(f'%"{model}"%')
    sql += " ORDER BY section_path, title LIMIT ?"
    a.append(limit)
    return [{**dict(r), "section_path": jloads(r["section_path"], []), "models": jloads(r["models"], []),
             "generations": jloads(r["generations"], [])} for r in get_conn().execute(sql, a)]


def _doc_full(c, doc_id: str) -> dict:
    d = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not d:
        _err(KeyError("Document not found"), 404)
    d = dict(d)
    for f in ("models", "generations", "section_path", "related", "config_labels"):
        d[f] = jloads(d.get(f), [])
    d["chunks"] = [{**dict(r), "warnings": jloads(r["warnings"], [])} for r in c.execute(
        "SELECT id, ordinal, heading, anchor, kind, text, warnings FROM chunks WHERE document_id=? ORDER BY ordinal", (doc_id,))]
    d["specs"] = [{**dict(r), "qualifiers": jloads(r["qualifiers"], [])} for r in c.execute(
        "SELECT id, chunk_id, kind, value_text, unit, qualifiers, context FROM specs WHERE document_id=?", (doc_id,))]
    d["revisions"] = [dict(r) for r in c.execute(
        "SELECT id, revision, content_hash, status, created_at FROM documents WHERE doc_key=? ORDER BY created_at", (d["doc_key"],))]
    # Resolve cross references to imported documents (same source).
    for rel in d["related"]:
        t = c.execute("SELECT id, title FROM documents WHERE doc_key=? AND status='active'",
                      (f"{d['source_id']}:{rel['target']}",)).fetchone()
        rel["document_id"], rel["title"] = (t["id"], t["title"]) if t else (None, None)
    return d


@app.get("/api/documents/{doc_id:path}/raw")
def document_raw(doc_id: str):
    c = get_conn()
    d = c.execute("SELECT local_path FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not d or not d["local_path"]:
        _err(KeyError("Not found"), 404)
    base = get_settings().data_dir.resolve()
    p = (base / d["local_path"]).resolve()
    if base not in p.parents or not p.exists():
        _err(KeyError("Not found"), 404)
    media = {".pdf": "application/pdf", ".html": "text/html", ".htm": "text/html"}.get(p.suffix.lower(), "text/plain")
    # Imported documents are untrusted: no scripts, no network, rendered in a sandbox.
    return FileResponse(p, media_type=media, headers={
        "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:",
        "Cache-Control": "no-store"})


@app.get("/api/documents/{doc_id:path}")
def document_get(doc_id: str, vehicle_id: int | None = None):
    c = get_conn()
    d = _doc_full(c, doc_id)
    v = profiles.get_vehicle(vehicle_id) if vehicle_id else None
    verdict, why = applicability(d, v)
    d["applicability"] = {"verdict": verdict, "explanation": why}
    return d


@app.get("/api/search")
def api_search(q: str, vehicle_id: int | None = None, include_na: bool = False, limit: int = Query(12, le=50)):
    v = profiles.get_vehicle(vehicle_id) if vehicle_id else None
    return search(q, v, limit=limit, include_not_applicable=include_na)


@app.get("/api/chunks/{cid}")
def api_chunk(cid: int):
    ch = get_chunk(cid)
    if not ch:
        _err(KeyError("Not found"), 404)
    return ch


@app.get("/api/specs")
def api_specs(q: str, vehicle_id: int | None = None, kind: str = ""):
    """Deterministic specification lookup: values exactly as written, with context and source."""
    v = profiles.get_vehicle(vehicle_id) if vehicle_id else None
    res = search(q, v, limit=15, use_vectors=False)
    c = get_conn()
    out = []
    for r in res["results"]:
        sql = "SELECT * FROM specs WHERE chunk_id=?"
        a: list = [r["chunk_id"]]
        if kind:
            sql += " AND kind=?"
            a.append(kind)
        for s in c.execute(sql, a):
            out.append({**dict(s), "qualifiers": jloads(s["qualifiers"], []), "document": r["document"],
                        "applicability": r["applicability"], "heading": r["heading"]})
    return {"query": q, "specs": out, "excluded_not_applicable": res["excluded_not_applicable"]}


# ---------------------------------------------------------------- assistant
@app.post("/api/ask")
def api_ask(body: dict = Body(...)):
    q = str(body.get("question", "")).strip()
    if not q:
        _err(ValueError("Question required"))
    context = ""
    rid = body.get("repair_id")
    if rid:
        r = rp.get_repair(int(rid))
        if r:
            context = "\n".join(f"- [{e['kind']}] {e['text']}" + (f" = {e['value']} {e['unit'] or ''}" if e["value"] else "")
                                for e in r["entries"] if e["kind"] != "assistant_answer")[:3000]
    resp = ask(q, body.get("vehicle_id"), rid, use_llm=bool(body.get("use_llm", True)), context=context)
    return resp


@app.get("/api/qa")
def qa_history(vehicle_id: int | None = None, limit: int = 30):
    sql, a = "SELECT id, vehicle_id, repair_id, question, created_at FROM qa_log", []
    if vehicle_id:
        sql += " WHERE vehicle_id=?"
        a.append(vehicle_id)
    return [dict(r) for r in get_conn().execute(sql + " ORDER BY id DESC LIMIT ?", (*a, limit))]


@app.get("/api/qa/{qid}")
def qa_get(qid: int):
    r = get_conn().execute("SELECT * FROM qa_log WHERE id=?", (qid,)).fetchone()
    if not r:
        _err(KeyError("Not found"), 404)
    return {**dict(r), "response": json.loads(r["response"])}


# ---------------------------------------------------------------- repairs
@app.get("/api/repairs")
def repairs(vehicle_id: int | None = None):
    return rp.list_repairs(vehicle_id)


@app.post("/api/repairs")
def repair_create(body: dict = Body(...)):
    try:
        return rp.create_repair(body.get("title", ""), body.get("vehicle_id"), body.get("mileage"))
    except rp.RepairError as e:
        _err(e)


@app.get("/api/repairs/{rid}")
def repair_get(rid: int):
    r = rp.get_repair(rid)
    if not r:
        _err(KeyError("Not found"), 404)
    return r


@app.patch("/api/repairs/{rid}")
def repair_update(rid: int, body: dict = Body(...)):
    try:
        return rp.update_repair(rid, **body)
    except rp.RepairError as e:
        _err(e)


@app.delete("/api/repairs/{rid}")
def repair_delete(rid: int):
    rp.delete_repair(rid)
    return {"ok": True}


@app.post("/api/repairs/{rid}/entries")
def repair_entry(rid: int, body: dict = Body(...)):
    try:
        return rp.add_entry(rid, body.get("kind", ""), body.get("text", ""), body.get("value"), body.get("unit"),
                            body.get("evidence"))
    except rp.RepairError as e:
        _err(e)


@app.get("/api/repairs/{rid}/print", response_class=HTMLResponse)
def repair_print(rid: int):
    r = rp.get_repair(rid)
    if not r:
        _err(KeyError("Not found"), 404)
    v = profiles.get_vehicle(r["vehicle_id"]) if r["vehicle_id"] else None
    return HTMLResponse(render_repair(r, v), headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})


# ---------------------------------------------------------------- recalls
@app.get("/api/recalls")
def recalls(vehicle_id: int | None = None):
    v = profiles.get_vehicle(vehicle_id) if vehicle_id else None
    m, y = attr_value(v, "model"), attr_value(v, "model_year")
    return {"online_enabled": appsettings.online_enabled(), "model": m, "model_year": y,
            "recalls": nhtsa.cached_recalls(m, int(y) if y else None) if v else nhtsa.cached_recalls()}


@app.post("/api/recalls/fetch")
def recalls_fetch(body: dict = Body(...)):
    v = profiles.get_vehicle(int(body.get("vehicle_id", 0)))
    m, y = attr_value(v, "model"), attr_value(v, "model_year")
    if not (m and y):
        _err(ValueError("Vehicle needs a model and model year to look up recalls"))
    try:
        return {"transmitted": {"host": "api.nhtsa.gov", "make": "TESLA", "model": m, "model_year": y},
                **nhtsa.fetch_recalls(m, int(y))}
    except OutboundBlocked as e:
        _err(e, 403)
    except Exception as e:
        _err(e, 502)


# ---------------------------------------------------------------- models & settings
@app.get("/api/models")
def models():
    s = get_settings()
    try:
        ms = get_backend().list_models()
    except InferenceUnavailable as e:
        return {"reachable": False, "error": str(e), "models": [], "selected": None}
    try:
        sel = resolve_model()
    except InferenceUnavailable:
        sel = None
    return {"reachable": True, "backend": s.llm_backend, "url": s.llm_base_url, "models": ms, "selected": sel,
            "embed_model": s.embed_model, "env_override": bool(s.llm_model)}


@app.post("/api/models/select")
def model_select(body: dict = Body(...)):
    name = str(body.get("name", ""))
    with tx() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('llm_model', ?)", (json.dumps(name),))
    ctx = body.get("num_ctx")
    if ctx is None:  # use the measured setting for this model on this hardware tier, if listed
        tier = ai.hardware().get("tier") or {}
        for t in ai.recommendations()["tiers"]:
            if t["id"] == tier.get("id"):
                ctx = next((m.get("num_ctx") for m in t["models"] if m["ollama"] == name), None)
    if ctx:
        appsettings.put("llm_num_ctx", int(ctx))
    return {"selected": name, "num_ctx": appsettings.effective_num_ctx()}


# ---------------------------------------------------------------- setup, background AI, downloads
@app.get("/api/setup")
def setup_status():
    hw = ai.hardware()
    running = ai.is_running()
    installed = []
    if running:
        try:
            installed = [m["name"] for m in get_backend().list_models()]
        except InferenceUnavailable:
            pass
    rec = ai.recommendations()
    tier = next((t for t in rec["tiers"] if hw["tier"] and t["id"] == hw["tier"]["id"]), rec["tiers"][0])
    s = get_settings()
    chat = [m for m in installed if "embed" not in m.lower()]
    try:
        selected = resolve_model() if running else None
    except InferenceUnavailable:
        selected = None
    c = get_conn()
    return {
        "hardware": hw, "ollama": {"installed": ai.find_ollama() is not None, "running": running,
                                   "download_url": "https://ollama.com/download"},
        "installed_models": installed, "chat_models": chat, "selected_model": selected,
        "embed_model": s.embed_model, "embed_installed": any(m.split(":")[0] == s.embed_model.split(":")[0] for m in installed),
        "recommended": tier, "all_tiers": rec["tiers"], "embedding_options": rec["embedding"],
        "pulls": ai.pulls(), "data_dir": str(s.data_dir),
        "documents": c.execute("SELECT count(*) FROM documents WHERE status='active'").fetchone()[0],
        "vehicles": c.execute("SELECT count(*) FROM vehicles").fetchone()[0],
        "online_enabled": appsettings.online_enabled(),
    }


@app.post("/api/ai/start")
def ai_start():
    return ai.ensure_running()


@app.post("/api/ai/pull")
def ai_pull(body: dict = Body(...)):
    name = str(body.get("model", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9._:/-]{1,120}", name):
        _err(ValueError("Invalid model name"))
    if not ai.is_running():
        r = ai.ensure_running()
        if not r.get("running"):
            _err(InferenceUnavailable(r.get("note", "Local AI is not running")), 409)
    return ai.pull(name)


@app.get("/api/downloads")
def downloads_list():
    out = []
    for src in all_sources().values():
        if src.user_download_available and src.download:
            out.append({"id": src.id, "title": src.title, "publisher": src.publisher, "models": src.models,
                        "generations": src.generations, "index_url": src.download.index_url,
                        "terms_url": src.terms_url, "terms_summary": src.terms_summary, "license": src.license,
                        "redistribution": src.permissions.redistribution, **downloader.status(src.id)})
    return out


@app.post("/api/downloads/{source_id}/acknowledge")
def downloads_ack(source_id: str):
    from ..sources.registry import get_source
    try:
        get_source(source_id)
    except KeyError as e:
        _err(e, 404)
    return appsettings.acknowledge_terms(source_id)


@app.post("/api/downloads/{source_id}/start")
def downloads_start(source_id: str, body: dict = Body(default={})):
    try:
        st = downloader.start(source_id, interval_s=float(body.get("interval_s", 1.0)))
    except (downloader.DownloadRefused, KeyError) as e:
        _err(e, 409)
    return st.as_dict()


@app.post("/api/downloads/{source_id}/stop")
def downloads_stop(source_id: str):
    return {"stopping": downloader.stop(source_id)}


@app.post("/api/settings/online")
def settings_online(body: dict = Body(...)):
    appsettings.put("online_enabled", bool(body.get("enabled")))
    return {"online_enabled": appsettings.online_enabled()}


@app.get("/api/updates/check")
def updates_check():
    from .. import updater
    try:
        return updater.check_update()
    except (updater.UpdateError, Exception) as e:
        _err(e, 502)


@app.post("/api/updates/install")
def updates_install():
    from .. import updater
    try:
        return updater.install_latest()
    except updater.UpdateError as e:
        _err(e, 409)
    except Exception as e:
        _err(e, 502)


@app.get("/api/install/status")
def install_status():
    from .. import wininstall
    return wininstall.install_status()


@app.post("/api/install")
def install_app():
    from .. import wininstall
    try:
        return wininstall.install_app()
    except Exception as e:
        _err(e, 409)


@app.post("/api/uninstall")
def uninstall_app():
    from .. import wininstall
    try:
        return wininstall.uninstall_app(delete_exe=True)
    except Exception as e:
        _err(e, 409)


@app.get("/api/electrical/overview")
def electrical_overview(vehicle_id: int | None = None, q: str = "", kind: str | None = None):
    from .. import electrical
    return electrical.overview(vehicle_id=vehicle_id, q=q, kind=kind)


@app.get("/api/electrical/detail/{code}")
def electrical_detail(code: str, vehicle_id: int | None = None):
    from .. import electrical
    return electrical.detail(code, vehicle_id=vehicle_id)


@app.get("/api/electrical/specs")
def electrical_specs_api(vehicle_id: int | None = None, kind: str | None = None, q: str = ""):
    from .. import electrical
    return electrical.electrical_specs(vehicle_id=vehicle_id, kind=kind, q=q)


@app.get("/api/parts/overview")
def parts_overview(vehicle_id: int | None = None, q: str = "", kind: str = "part_number", revisions_only: bool = False):
    from .. import parts
    return parts.overview(vehicle_id=vehicle_id, q=q, kind=kind, revisions_only=revisions_only)


@app.get("/api/parts/detail/{code}")
def parts_detail(code: str, vehicle_id: int | None = None, kind: str = "part_number"):
    from .. import parts
    return parts.detail(code, vehicle_id=vehicle_id, kind=kind)


@app.get("/api/alerts/overview")
def alerts_overview(vehicle_id: int | None = None, q: str = ""):
    from .. import bulletins
    return bulletins.list_alerts(vehicle_id=vehicle_id, q=q)


@app.get("/api/alerts/detail/{code}")
def alerts_detail(code: str, vehicle_id: int | None = None):
    from .. import bulletins
    return bulletins.alert_detail(code, vehicle_id=vehicle_id)


@app.get("/api/diagnostics/trees")
def diagnostics_trees_list():
    from ..diagnostics import trees
    return trees.list_trees()


@app.get("/api/diagnostics/trees/{tree_id}")
def diagnostics_tree_get(tree_id: str, vehicle_id: int | None = None):
    from ..diagnostics import trees
    t = trees.get_tree(tree_id, vehicle_id=vehicle_id)
    if t is None:
        _err(KeyError(f"Unknown diagnostic workflow {tree_id!r}"), 404)
    return t


# ---------------------------------------------------------------- frontend
_DIST = REPO_ROOT / "frontend" / "dist"
if _DIST.exists():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = (_DIST / path).resolve()
        if path and _DIST.resolve() in f.parents and f.is_file():
            return FileResponse(f)
        return FileResponse(_DIST / "index.html")
