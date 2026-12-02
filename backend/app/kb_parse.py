"""Document parsing, chapter/page metadata, quality checks and chunking.
Page numbers come only from the file itself (PDF page index / printed page label);
when a format has no pages (DOCX, TXT) page is None — never invented."""
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

CHUNK_CHARS = 900
MIN_CHUNK = 60
HEADING_RE = re.compile(r"^\s*(unit|chapter|lesson|module|part|section)\s+(\d+|[ivxl]+)\b[^\n]{0,80}$", re.I)


@dataclass
class Page:
    number: Optional[int]          # 1-based PDF page index (None for DOCX/TXT)
    label: Optional[str]           # printed page label if the PDF defines one
    text: str
    chapter: Optional[str] = None


@dataclass
class Parsed:
    pages: list[Page]
    quality: dict = field(default_factory=dict)


class ParseError(Exception):
    pass


def _outline_map(reader) -> list[tuple[int, str]]:
    out = []

    def walk(items):
        for it in items:
            if isinstance(it, list):
                walk(it)
            else:
                try:
                    out.append((reader.get_destination_page_number(it), str(it.title).strip()))
                except Exception:
                    continue
    try:
        walk(reader.outline)
    except Exception:
        return []
    return sorted((p, t) for p, t in out if p is not None and t)


def parse_pdf(path: Path) -> list[Page]:
    from pypdf import PdfReader
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                raise ParseError("The PDF is password protected.")
        n = len(reader.pages)
    except ParseError:
        raise
    except Exception as e:
        raise ParseError(f"Cannot read PDF: {type(e).__name__}: {e}")
    outline = _outline_map(reader)
    try:
        labels = list(reader.page_labels)
    except Exception:
        labels = [None] * n
    pages, current = [], None
    for i in range(n):
        try:
            text = reader.pages[i].extract_text() or ""
        except Exception:
            text = ""
        title = None
        for p, t in outline:
            if p <= i:
                title = t
            else:
                break
        if title is None:  # fallback: heading-looking line near the top of the page
            for line in text.splitlines()[:4]:
                if HEADING_RE.match(line):
                    current = line.strip()
                    break
            title = current
        label = labels[i] if i < len(labels) and str(labels[i]) != str(i + 1) else None
        pages.append(Page(i + 1, label, text, title))
    return pages


def parse_docx(path: Path) -> list[Page]:
    import docx
    try:
        d = docx.Document(str(path))
    except Exception as e:
        raise ParseError(f"Cannot read DOCX: {type(e).__name__}: {e}")
    pages, chapter, buf = [], None, []

    def flush():
        if buf:
            pages.append(Page(None, None, "\n".join(buf), chapter))
            buf.clear()
    for p in d.paragraphs:
        if p.style is not None and p.style.name.lower().startswith("heading"):
            flush()
            chapter = p.text.strip() or chapter
        if p.text.strip():
            buf.append(p.text.strip())
        if sum(len(x) for x in buf) > 3000:
            flush()
    flush()
    return pages


def parse_txt(path: Path) -> list[Page]:
    raw = path.read_bytes()
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeError:
            continue
    pages, chapter, buf = [], None, []
    for line in text.splitlines():
        if HEADING_RE.match(line):
            if buf:
                pages.append(Page(None, None, "\n".join(buf), chapter))
                buf = []
            chapter = line.strip()
        buf.append(line)
    if buf:
        pages.append(Page(None, None, "\n".join(buf), chapter))
    return pages


def quality_report(pages: list[Page], is_pdf: bool) -> dict:
    total = len(pages)
    texts = [p.text for p in pages]
    chars = [len(t.strip()) for t in texts]
    empty = sum(1 for c in chars if c < 20)
    all_text = "\n".join(texts)
    n = max(len(all_text), 1)
    weird = sum(1 for ch in all_text if ch == "�" or (not ch.isalnum() and not ch.isspace() and ch not in ".,;:!?'\"()-–—/%&[]“”‘’…·•"))
    words = re.findall(r"[A-Za-z]{2,}", all_text)
    vowelless = sum(1 for w in words if len(w) > 3 and not re.search(r"[aeiouyAEIOUY]", w))
    q = {"pages": total, "empty_pages": empty, "avg_chars_per_page": round(sum(chars) / total) if total else 0,
         "garbled_symbol_ratio": round(weird / n, 3), "vowelless_word_ratio": round(vowelless / len(words), 3) if words else 0.0}
    warnings = []
    status = "ok"
    if total == 0 or empty / total >= 0.5:
        status = "needs_ocr"
        warnings.append("Most pages contain no extractable text. This looks like a scanned PDF; run OCR first (e.g. ocrmypdf) and upload again.")
    else:
        if empty / total > 0.15:
            warnings.append(f"{empty} of {total} pages have no text (images, blank pages or scans).")
        if q["garbled_symbol_ratio"] > 0.05 or q["vowelless_word_ratio"] > 0.08:
            warnings.append("The extracted text looks garbled (possible bad OCR or font encoding). Check a few excerpts before relying on it.")
    q["status"], q["warnings"] = status, warnings
    return q


def parse_document(path: Path) -> Parsed:
    ext = path.suffix.lower()
    if ext == ".pdf":
        pages = parse_pdf(path)
    elif ext == ".docx":
        pages = parse_docx(path)
    elif ext in (".txt", ".md"):
        pages = parse_txt(path)
    else:
        raise ParseError(f"Unsupported file type '{ext}'. Use PDF, DOCX or TXT.")
    return Parsed(pages, quality_report(pages, ext == ".pdf"))


def _clean(text: str) -> str:
    text = text.replace("­", "").replace("\r", "")
    text = re.sub(r"-\n(?=[a-z])", "", text)           # re-join hyphenated line breaks
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def chunk_pages(pages: list[Page]) -> list[dict]:
    """Chunks never cross a page, so a citation's page number is always accurate."""
    chunks = []
    for pg in pages:
        text = _clean(pg.text)
        if len(text) < MIN_CHUNK:
            continue
        paras = [p.strip() for p in re.split(r"\n\s*\n|\n(?=[A-Z0-9•\-])", text) if p.strip()]
        cur = ""
        parts = []
        for para in paras:
            if len(para) > CHUNK_CHARS:                 # split very long paragraphs on sentences
                sents = re.split(r"(?<=[.!?])\s+", para)
            else:
                sents = [para]
            for s in sents:
                if cur and len(cur) + len(s) + 1 > CHUNK_CHARS:
                    parts.append(cur); cur = s
                else:
                    cur = f"{cur} {s}".strip() if cur else s
        if cur:
            parts.append(cur)
        if len(parts) > 1 and len(parts[-1]) < MIN_CHUNK:   # fold a tiny tail into the previous chunk
            parts[-2] += " " + parts.pop()
        for t in parts:
            chunks.append({"text": t, "page": pg.number, "page_label": pg.label, "chapter": pg.chapter})
    return chunks
