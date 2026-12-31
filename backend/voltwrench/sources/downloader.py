"""User-initiated document downloader.

Guardrails (enforced here, not just documented):
  * Runs only for sources whose manifest declares a `download` block and allows user-initiated retrieval,
    and only after the user has acknowledged that source's terms in the app.
  * One request at a time, minimum interval between requests (default 1 s; cannot be set below 0.5 s).
  * robots.txt is checked before each run; a valid Disallow is honoured.
  * Stops immediately on 401/403/407 or any sign of a login page, CAPTCHA or bot challenge. It never
    authenticates, never retries around a block, never rotates identity.
  * 429 / 503: waits for Retry-After (max 10 min) once, then stops if it happens again.
  * Conditional requests (ETag / Last-Modified) on refresh; unchanged pages are not downloaded again.
  * Resumable: per-URL state lives in the database; a stopped run continues where it left off.
  * Content is stored compressed under the local data directory and is never redistributed.
"""
from __future__ import annotations

import gzip
import hashlib
import logging
import re
import threading
import time
import urllib.robotparser
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from ..appsettings import terms_ack
from ..config import get_settings
from ..db import get_conn, tx
from ..netguard import OutboundBlocked, guarded_client
from .registry import Source, get_source

log = logging.getLogger("voltwrench.downloader")

MIN_INTERVAL_S = 0.5
BLOCK_MARKERS = re.compile(rb"captcha|cf-challenge|access denied|are you a robot|please sign in|g-recaptcha", re.I)
GUID_LINK = re.compile(r'href="(GUID-[0-9A-Fa-f-]{36}\.html)"')

SCHEMA = """
CREATE TABLE IF NOT EXISTS downloads (
    source_id TEXT NOT NULL,
    url TEXT NOT NULL,
    status TEXT NOT NULL,          -- pending | done | not_modified | failed
    etag TEXT,
    last_modified TEXT,
    content_hash TEXT,
    bytes INTEGER,
    http_status INTEGER,
    error TEXT,
    fetched_at TEXT,
    PRIMARY KEY (source_id, url)
);
CREATE TABLE IF NOT EXISTS download_runs (
    id INTEGER PRIMARY KEY,
    source_id TEXT NOT NULL,
    status TEXT NOT NULL,          -- running | completed | stopped | blocked | failed
    discovered INTEGER DEFAULT 0,
    fetched INTEGER DEFAULT 0,
    not_modified INTEGER DEFAULT 0,
    failed INTEGER DEFAULT 0,
    message TEXT,
    started_at TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at TEXT
);
"""


class DownloadRefused(Exception):
    pass


class Blocked(Exception):
    pass


def ensure_schema() -> None:
    get_conn()  # schema is created by db.init_db


@dataclass
class RunState:
    source_id: str
    run_id: int
    phase: str = "starting"
    discovered: int = 0
    done: int = 0
    fetched: int = 0
    not_modified: int = 0
    failed: int = 0
    message: str = ""
    stop: threading.Event = field(default_factory=threading.Event)

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if k != "stop"}


_active: dict[str, RunState] = {}
_lock = threading.Lock()


def active_runs() -> list[dict]:
    return [r.as_dict() for r in _active.values()]


def stop(source_id: str) -> bool:
    r = _active.get(source_id)
    if r:
        r.stop.set()
        return True
    return False


def download_dir(source_id: str) -> Path:
    p = get_settings().data_dir / "downloads" / source_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def status(source_id: str) -> dict:
    ensure_schema()
    c = get_conn()
    counts = {r["status"]: r["n"] for r in c.execute(
        "SELECT status, count(*) n FROM downloads WHERE source_id=? GROUP BY status", (source_id,))}
    last = c.execute("SELECT * FROM download_runs WHERE source_id=? ORDER BY id DESC LIMIT 1", (source_id,)).fetchone()
    size = c.execute("SELECT coalesce(sum(bytes),0) FROM downloads WHERE source_id=?", (source_id,)).fetchone()[0]
    return {"source_id": source_id, "pages": counts, "stored_bytes": size, "last_run": dict(last) if last else None,
            "active": _active[source_id].as_dict() if source_id in _active else None,
            "terms_acknowledged": terms_ack(source_id)}


class _Fetcher:
    def __init__(self, interval: float):
        self.interval = max(MIN_INTERVAL_S, interval)
        self.client: httpx.Client = guarded_client("documents", timeout=45)
        self._last = 0.0
        self._retry_after_used = False

    def close(self):
        self.client.close()

    def get(self, url: str, headers: dict | None = None) -> httpx.Response:
        wait = self._last + self.interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        for attempt in range(3):
            self._last = time.monotonic()
            try:
                r = self.client.get(url, headers=headers or {})
            except httpx.TransportError as e:
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code in (401, 403, 407):
                raise Blocked(f"HTTP {r.status_code} from {urlparse(url).hostname}: access is restricted; stopping.")
            if r.status_code in (429, 503):
                ra = r.headers.get("retry-after", "60")
                delay = min(600, int(ra) if ra.isdigit() else 60)
                if self._retry_after_used:
                    raise Blocked(f"HTTP {r.status_code} (rate limited) again; stopping to respect the server.")
                self._retry_after_used = True
                log.info("rate limited; waiting %ss", delay)
                time.sleep(delay)
                continue
            if 500 <= r.status_code < 600 and attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code == 200 and BLOCK_MARKERS.search(r.content[:20000]) and b"topictitle1" not in r.content:
                raise Blocked("The server returned a login, CAPTCHA or bot-check page; stopping (never bypassed).")
            return r
        return r


def _robots_allows(fetcher: _Fetcher, url: str) -> tuple[bool, str]:
    u = urlparse(url)
    robots_url = f"{u.scheme}://{u.netloc}/robots.txt"
    try:
        r = fetcher.get(robots_url)
    except Blocked:
        raise
    except Exception as e:  # network error reading robots: be conservative
        return False, f"could not read robots.txt ({e})"
    ctype = r.headers.get("content-type", "")
    body = r.text if r.status_code == 200 else ""
    if r.status_code == 404 or ("text/plain" not in ctype and "user-agent" not in body.lower()):
        return True, f"robots.txt not present as a robots file (HTTP {r.status_code}, {ctype or 'no type'}): no rules"
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(body.splitlines())
    ok = rp.can_fetch("VoltWrench", url)
    return ok, "robots.txt allows" if ok else "robots.txt disallows this path"


def start(source_id: str, interval_s: float = 1.0, import_after: bool = True, embed_after: bool = True) -> RunState:
    ensure_schema()
    src = get_source(source_id)
    if not src.user_download_available or not src.download:
        raise DownloadRefused("This source does not offer downloads.")
    if not terms_ack(source_id):
        raise DownloadRefused("Read and acknowledge this source's terms before downloading.")
    with _lock:
        if source_id in _active:
            raise DownloadRefused("A download for this source is already running.")
        with tx() as c:
            run_id = c.execute("INSERT INTO download_runs(source_id, status) VALUES (?, 'running')", (source_id,)).lastrowid
        st = RunState(source_id, run_id)
        _active[source_id] = st
    threading.Thread(target=_run, args=(src, st, interval_s, import_after, embed_after), daemon=True,
                     name=f"download-{source_id}").start()
    return st


def _finish(st: RunState, status_: str, message: str) -> None:
    st.phase, st.message = status_, message
    with tx() as c:
        c.execute("""UPDATE download_runs SET status=?, discovered=?, fetched=?, not_modified=?, failed=?, message=?,
                     finished_at=datetime('now') WHERE id=?""",
                  (status_, st.discovered, st.fetched, st.not_modified, st.failed, message, st.run_id))
    with _lock:
        _active.pop(st.source_id, None)


def _run(src: Source, st: RunState, interval_s: float, import_after: bool, embed_after: bool) -> None:
    assert src.download
    fetcher = None
    new_files: list[Path] = []
    try:
        fetcher = _Fetcher(interval_s)
        index_url = src.download.index_url
        st.phase = "checking robots.txt"
        ok, why = _robots_allows(fetcher, index_url)
        st.message = why
        if not ok:
            _finish(st, "blocked", why)
            return
        st.phase = "reading index"
        r = fetcher.get(index_url)
        if r.status_code != 200:
            _finish(st, "failed", f"Index returned HTTP {r.status_code}")
            return
        pages = sorted(set(GUID_LINK.findall(r.text)))
        if not pages:
            _finish(st, "failed", "No pages found in the manual index (format may have changed).")
            return
        dest = download_dir(src.id)
        (dest / "index.html.gz").write_bytes(gzip.compress(r.content))
        c = get_conn()
        with tx(c):
            for p in pages:
                c.execute("INSERT OR IGNORE INTO downloads(source_id, url, status) VALUES (?,?, 'pending')",
                          (src.id, urljoin(index_url, p)))
        st.discovered = len(pages)
        st.phase = "downloading"
        rows = c.execute("SELECT url, status, etag, last_modified FROM downloads WHERE source_id=? ORDER BY "
                         "CASE status WHEN 'pending' THEN 0 WHEN 'failed' THEN 1 ELSE 2 END, url", (src.id,)).fetchall()
        # Resuming an incomplete download: skip already-downloaded pages on disk and carry forward progress.
        # Only when every page is already downloaded (0 pending/failed) does a new run perform conditional refresh.
        def _is_complete(r) -> bool:
            return r["status"] in ("done", "not_modified") and (dest / f"{r['url'].rsplit('/', 1)[-1]}.gz").exists()

        remaining = [r for r in rows if not _is_complete(r)]
        if remaining:
            st.done = len(rows) - len(remaining)
            work_rows = remaining
        else:
            work_rows = rows
        for row in work_rows:
            if st.stop.is_set():
                break
            url = row["url"]
            name = url.rsplit("/", 1)[-1]
            target = dest / f"{name}.gz"
            headers = {}
            if row["status"] in ("done", "not_modified") and target.exists():
                if row["etag"]:
                    headers["If-None-Match"] = row["etag"]
                if row["last_modified"]:
                    headers["If-Modified-Since"] = row["last_modified"]
            try:
                resp = fetcher.get(url, headers)
            except Blocked:
                raise
            except Exception as e:
                st.failed += 1
                with tx(c):
                    c.execute("UPDATE downloads SET status='failed', error=?, fetched_at=datetime('now') "
                              "WHERE source_id=? AND url=?", (f"{type(e).__name__}: {e}", src.id, url))
                continue
            if resp.status_code == 304:
                st.not_modified += 1
                with tx(c):
                    c.execute("UPDATE downloads SET status='not_modified', http_status=304, fetched_at=datetime('now') "
                              "WHERE source_id=? AND url=?", (src.id, url))
            elif resp.status_code == 200:
                body = resp.content
                digest = hashlib.sha256(body).hexdigest()
                target.write_bytes(gzip.compress(body, 6))
                new_files.append(target)
                st.fetched += 1
                with tx(c):
                    c.execute("""UPDATE downloads SET status='done', etag=?, last_modified=?, content_hash=?, bytes=?,
                                 http_status=200, error=NULL, fetched_at=datetime('now') WHERE source_id=? AND url=?""",
                              (resp.headers.get("etag"), resp.headers.get("last-modified"), digest, len(body), src.id, url))
            else:
                st.failed += 1
                with tx(c):
                    c.execute("UPDATE downloads SET status='failed', http_status=?, error=?, fetched_at=datetime('now') "
                              "WHERE source_id=? AND url=?", (resp.status_code, f"HTTP {resp.status_code}", src.id, url))
            st.done += 1
            # Import in batches so documentation becomes searchable while the download continues.
            if import_after and len(new_files) >= 50:
                _import(src, new_files, st)
                new_files = []
        if import_after and new_files:
            _import(src, new_files, st)
            new_files = []
        if embed_after and import_after and not st.stop.is_set():
            st.phase = "building semantic index"
            try:
                from ..retrieval.search import index_embeddings
                index_embeddings(progress=lambda n: setattr(st, "message", f"embedded {n} sections"))
            except Exception as e:  # embeddings are optional; keyword search still works
                st.message = f"Semantic index skipped: {e}"
        _finish(st, "stopped" if st.stop.is_set() else "completed",
                f"{st.fetched} downloaded, {st.not_modified} unchanged, {st.failed} failed")
    except Blocked as e:
        if import_after and new_files:
            _import(src, new_files, st)
        _finish(st, "blocked", str(e))
    except OutboundBlocked as e:
        _finish(st, "blocked", str(e))
    except Exception as e:
        log.exception("download failed")
        _finish(st, "failed", f"{type(e).__name__}: {e}")
    finally:
        if fetcher:
            fetcher.close()


def _import(src: Source, files: list[Path], st: RunState) -> None:
    from ..ingestion.pipeline import import_path
    st.phase = "indexing"
    ack = terms_ack(src.id)
    import_path(download_dir(src.id), src.id, attestation=f"Downloaded by the user from {src.download.index_url} "
                f"after acknowledging the source terms ({ack['at'] if ack else 'n/a'})", only=files)
    st.phase = "downloading"
