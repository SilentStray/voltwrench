"""Document parsers. Each returns a ParsedDocument with structure-preserving chunks.

Chunking rule: a chunk is a structural unit (a procedure section such as Remove/Install, or a
heading section). Steps keep their admonitions (Warning / CAUTION / Note) and figure references
inline, so a value is never separated from the warning that governs it. Oversized sections are split
only at step boundaries, and every piece repeats the procedure title and section heading.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

MAX_CHUNK_WORDS = 700

BLOCK_TAGS = {
    "p", "div", "section", "article", "li", "ol", "ul", "table", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
    "figure", "figcaption", "pre", "blockquote", "dl", "dt", "dd", "br", "thead", "tbody", "main",
}
SKIP_TAGS = {"script", "style", "svg", "noscript", "template", "iframe", "object", "embed", "form", "input"}
SAFETY_LEVELS = {"DANGER": "danger", "WARNING": "warning", "CAUTION": "caution"}


@dataclass
class ParsedChunk:
    heading: str
    text: str
    kind: str = "procedure_section"
    anchor: str | None = None
    warnings: list[dict] = field(default_factory=list)


@dataclass
class ParsedDocument:
    title: str
    doc_key: str
    chunks: list[ParsedChunk]
    procedure_id: str | None = None
    publication_date: str | None = None
    revision: str | None = None
    canonical_url: str | None = None
    section_path: list[str] = field(default_factory=list)
    variant_labels: list[str] = field(default_factory=list)
    drive_side: str | None = None
    related: list[dict] = field(default_factory=list)
    doc_type: str | None = None


class ParseError(Exception):
    pass


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def block_text(el: Tag) -> str:
    """Text with line breaks at block boundaries and inline content joined with spaces."""
    parts: list[str] = []

    def walk(node):
        if isinstance(node, Comment):
            return
        if isinstance(node, NavigableString):
            parts.append(re.sub(r"\s+", " ", str(node)))
            return
        if not isinstance(node, Tag) or node.name in SKIP_TAGS:
            return
        if node.name == "img":
            src = (node.get("src") or "").rsplit("/", 1)[-1]
            parts.append(f" [Figure: {src}] " if src else " [Figure] ")
            return
        block = node.name in BLOCK_TAGS
        if node.name in ("td", "th"):
            parts.append(" | ")
        if block:
            parts.append("\n")
        elif node.name == "a":
            parts.append(" ")
        for c in node.children:
            walk(c)
        if block:
            parts.append("\n")
        elif node.name == "a":
            parts.append(" ")

    walk(el)
    lines = [re.sub(r"\(\s+", "(", re.sub(r"\s+([.,;:)])", r"\1", _clean(x))) for x in "".join(parts).split("\n")]
    return "\n".join(x for x in lines if x)


def _split_steps(text: str) -> list[str]:
    """Split rendered section text into blocks at 'Step N.' boundaries (first block = preamble)."""
    blocks: list[str] = []
    cur: list[str] = []
    for line in text.split("\n"):
        if re.match(r"^Step \d+\.", line) and cur:
            blocks.append("\n".join(cur))
            cur = []
        cur.append(line)
    if cur:
        blocks.append("\n".join(cur))
    return blocks


def _pack(header: str, heading: str, body: str, anchor: str | None, warnings: list[dict], kind: str) -> list[ParsedChunk]:
    if len(body.split()) <= MAX_CHUNK_WORDS:
        return [ParsedChunk(heading, f"{header}\n{body}".strip(), kind, anchor, warnings)]
    out: list[ParsedChunk] = []
    buf: list[str] = []
    part = 1
    for blk in _split_steps(body):
        if buf and len(" ".join(buf).split()) + len(blk.split()) > MAX_CHUNK_WORDS:
            out.append(ParsedChunk(f"{heading} (part {part})", f"{header} (part {part})\n" + "\n".join(buf), kind, anchor, []))
            part += 1
            buf = []
        buf.append(blk)
    if buf:
        out.append(ParsedChunk(f"{heading} (part {part})", f"{header} (part {part})\n" + "\n".join(buf), kind, anchor, []))
    # Attach each warning to the piece whose text contains it.
    for w in warnings:
        for c in out:
            if w["text"][:60] in c.text:
                c.warnings.append(w)
                break
        else:
            out[0].warnings.append(w)
    return out


def _convert_admonitions(root: Tag, soup: BeautifulSoup) -> list[dict]:
    """Replace admonition cards with a single labelled paragraph; return the safety ones."""
    found = []
    for card in list(root.select("div.tds-status_msg")):
        t = card.select_one(".admonishment-title")
        title = _clean(t.get_text(" ")) if t else "Note"
        if t:
            t.decompose()
        body = _clean(card.get_text(" "))
        label = title.upper()
        step = card.find_parent("li", class_="step")
        p = soup.new_tag("p")
        p.string = f"{label}: {body}"
        card.replace_with(p)
        if label in SAFETY_LEVELS:
            found.append({"level": SAFETY_LEVELS[label], "text": body, "in_step": bool(step)})
    return found


def _number_steps(root: Tag) -> None:
    for ol in root.select("ol.steps"):
        for i, li in enumerate(ol.find_all("li", class_="step", recursive=False), 1):
            li.insert(0, NavigableString(f"Step {i}. "))
    for ol in root.select("ol.substeps"):
        for i, li in enumerate(ol.find_all("li", recursive=False)):
            li.insert(0, NavigableString(f"({chr(97 + i % 26)}) "))


def parse_tesla_dita_html(raw: bytes, filename: str, canonical_base_url: str | None, variant_labels: list[str]) -> ParsedDocument:
    soup = BeautifulSoup(raw.decode("utf-8", errors="replace"), "html.parser")
    main = soup.find("main")
    article = main.find("article") if main else None
    if article is None:
        raise ParseError("No <main><article> found; not a recognised service-manual topic page")
    h1 = article.find("h1")
    title = _clean(h1.get_text(" ")) if h1 else ""
    if not title:
        raise ParseError("Topic has no title")
    meta_id = soup.find("meta", attrs={"name": "DC.identifier"})
    doc_key = (meta_id.get("content") if meta_id else None) or Path(filename).stem
    date_el = article.select_one("div.date-modified")
    pub_date = _clean(date_el.get_text()) if date_el else None
    shortdesc = article.select_one("p.shortdesc")
    sd_text = _clean(shortdesc.get_text(" ")) if shortdesc else ""
    m = re.search(r"Correction code\s+(\d{8})", sd_text)
    procedure_id = m.group(1) if m else None

    section_path: list[str] = []
    active = soup.select_one("div.side-nav a.active")
    if active:
        for li in active.find_parents("li"):
            spans = [_clean(s.get_text(" ")) for s in li.find_all("span", recursive=False)]
            spans = [s for s in spans if s]
            if spans:
                section_path.insert(0, spans[-1])

    related = []
    for a in article.select("a.xref[href]"):
        href = a.get("href", "")
        if re.fullmatch(r"GUID-[0-9A-Fa-f-]+\.html", href):
            tm = re.search(r"Correction code\s+(\d{8})", a.get("title") or "")
            related.append({"target": href[:-5], "label": _clean(a.get_text(" ")),
                            "procedure_id": tm.group(1) if tm else None})

    labels = [lab for lab in variant_labels if re.search(rf"(?:^|[\s(]){re.escape(lab)}(?=$|[\s)])", title)]
    drive_side = "RHD" if re.search(r"\bRHD\b", title) else ("LHD" if re.search(r"\bLHD\b", title) else None)

    if h1:
        h1.decompose()
    if date_el:
        date_el.decompose()
    if shortdesc:
        shortdesc.decompose()
    warnings_all = _convert_admonitions(article, soup)
    _number_steps(article)

    canonical = None
    if canonical_base_url and re.fullmatch(r"GUID-[0-9A-Fa-f-]+\.html", Path(filename).name):
        canonical = canonical_base_url.rstrip("/") + "/" + Path(filename).name

    header_base = f"{title}" + (f" [Correction code {procedure_id}]" if procedure_id else "")
    chunks: list[ParsedChunk] = []
    nested = article.find_all("article", recursive=False)
    for n in nested:
        n.extract()
    pre = block_text(article)
    if pre:
        w = [x for x in warnings_all if x["text"][:60] in pre]
        chunks += _pack(header_base, "Overview", pre, None, w, "overview")
    for n in nested:
        h = n.find(re.compile("^h[2-6]$"))
        heading = _clean(h.get_text(" ")) if h else "Section"
        if h:
            h.decompose()
        body = block_text(n)
        if not body:
            continue
        w = [x for x in warnings_all if x["text"][:60] in body]
        chunks += _pack(f"{header_base} — {heading}", heading, body, n.get("id"), w, "procedure_section")
    if not chunks:
        chunks.append(ParsedChunk("Overview", header_base, "overview", None, []))
    return ParsedDocument(
        title=title, doc_key=doc_key, chunks=chunks, procedure_id=procedure_id, publication_date=pub_date,
        revision=pub_date, canonical_url=canonical, section_path=section_path, variant_labels=labels,
        drive_side=drive_side, related=related,
    )


def parse_generic_html(raw: bytes, filename: str, canonical_base_url: str | None, variant_labels: list[str]) -> ParsedDocument:
    soup = BeautifulSoup(raw.decode("utf-8", errors="replace"), "html.parser")
    for t in soup(list(SKIP_TAGS)):
        t.decompose()
    body = soup.find("main") or soup.body or soup
    title_el = soup.find("h1") or soup.find("title")
    title = _clean(title_el.get_text(" ")) if title_el else Path(filename).stem
    warnings = _convert_admonitions(body, soup)
    canon = soup.find("link", rel="canonical")
    canonical = canon.get("href") if canon and str(canon.get("href", "")).startswith("https://") else None
    # Section by h2/h3.
    chunks: list[ParsedChunk] = []
    heading = "Overview"
    anchor = None
    buf: list[str] = []

    def flush():
        txt = "\n".join(buf).strip()
        if txt:
            w = [x for x in warnings if x["text"][:60] in txt]
            chunks.extend(_pack(f"{title} — {heading}", heading, txt, anchor, w, "text"))

    for el in body.find_all(["h1", "h2", "h3", "p", "li", "table", "pre"], recursive=True):
        if el.find_parent(["li", "table", "pre"]) is not None and el.name != "table":
            continue
        if el.name in ("h1", "h2", "h3"):
            flush()
            buf = []
            heading = _clean(el.get_text(" ")) or heading
            anchor = el.get("id")
        else:
            t = block_text(el)
            if t:
                buf.append(("• " if el.name == "li" else "") + t)
    flush()
    if not chunks:
        raise ParseError("No text content found")
    labels = [lab for lab in variant_labels if lab in title]
    return ParsedDocument(title=title, doc_key=Path(filename).stem, chunks=chunks, canonical_url=canonical,
                          variant_labels=labels)


def parse_pdf(raw: bytes, filename: str, max_pages: int) -> ParsedDocument:
    import io

    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(raw), strict=False)
        if reader.is_encrypted:
            raise ParseError("Encrypted PDF; decrypt it with your own authorized copy before importing")
        n = len(reader.pages)
    except PdfReadError as e:
        raise ParseError(f"Unreadable PDF: {e}") from e
    if n > max_pages:
        raise ParseError(f"PDF has {n} pages, above the configured limit of {max_pages}")
    meta_title = None
    try:
        meta_title = (reader.metadata or {}).get("/Title")
    except Exception:
        meta_title = None
    title = _clean(str(meta_title)) if meta_title else Path(filename).stem
    chunks: list[ParsedChunk] = []
    for i, page in enumerate(reader.pages, 1):
        try:
            txt = page.extract_text() or ""
        except Exception as e:  # malformed page: record and continue
            txt = f"[page {i} could not be extracted: {type(e).__name__}]"
        lines = [_clean(x) for x in txt.splitlines()]
        txt = "\n".join(x for x in lines if x)
        if not txt:
            continue
        w = [{"level": SAFETY_LEVELS[k], "text": _clean(line), "in_step": False}
             for line in lines for k in SAFETY_LEVELS if line.upper().startswith(k)]
        chunks += _pack(f"{title} — page {i}", f"Page {i}", txt, f"page={i}", w, "text")
    if not chunks:
        raise ParseError("PDF contains no extractable text (scanned images need OCR, not yet supported)")
    return ParsedDocument(title=title, doc_key=Path(filename).stem, chunks=chunks)


def parse_text(raw: bytes, filename: str) -> ParsedDocument:
    text = raw.decode("utf-8", errors="replace")
    title = Path(filename).stem
    chunks: list[ParsedChunk] = []
    heading = "Overview"
    buf: list[str] = []

    def flush():
        t = "\n".join(_clean(x) for x in buf if _clean(x))
        if t:
            chunks.extend(_pack(f"{title} — {heading}", heading, t, None, [], "text"))

    for line in text.splitlines():
        m = re.match(r"^(#{1,3})\s+(.*)", line)
        if m:
            if m.group(1) == "#" and heading == "Overview" and not buf:
                title = m.group(2).strip()
                continue
            flush()
            buf = []
            heading = m.group(2).strip()
        else:
            buf.append(line)
    flush()
    if not chunks:
        raise ParseError("Empty text document")
    return ParsedDocument(title=title, doc_key=Path(filename).stem, chunks=chunks)


def choose_parser(parser: str, path: Path, raw: bytes) -> str:
    ext = path.suffix.lower()
    if parser not in ("auto", None, ""):
        if parser == "tesla_dita_html" and ext not in (".html", ".htm"):
            return {".pdf": "pdf", ".txt": "text", ".md": "text"}.get(ext, "unsupported")
        return parser
    if ext in (".html", ".htm"):
        head = raw[:4000].decode("utf-8", errors="ignore")
        if "DC.identifier" in head and "topictitle1" in raw.decode("utf-8", errors="ignore"):
            return "tesla_dita_html"
        return "generic_html"
    if ext == ".pdf":
        return "pdf"
    if ext in (".txt", ".md"):
        return "text"
    return "unsupported"
