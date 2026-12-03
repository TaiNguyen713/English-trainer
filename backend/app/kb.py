"""Knowledge Retrieval Engine — two backends behind one search():
  local  : SQLite FTS5 (keyword/BM25) + optional embeddings (semantic), fused with RRF
  openai : OpenAI vector store (File Search), uploaded as page-annotated text
  hybrid : both, fused with RRF.
Citations only ever contain metadata actually present in the source."""
import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Optional

import numpy as np

from .ai import AIService, AIUnavailable
from .config import Settings
from .db import connect
from .kb_parse import Parsed, ParseError, chunk_pages, parse_document

CATEGORIES = {"grammar", "vocabulary", "general", "business", "technical", "other"}
MIN_SEMANTIC_SIM = 0.30      # cosine cut-off for text-embedding-3-small; a starting value, tune on real books
SNIPPET_CHARS = 450          # excerpts are deliberately short (no bulk reproduction of books)
MARK_RE = re.compile(r"\[\[(?:p(\d+)|s)\|?([^\]]*)\]\]\s*")
STOP = set("a an the of to in on at for and or is are was were be been it this that with as by from".split())


def _tokens(q: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9']+", q.lower()) if w not in STOP and len(w) > 1]


def citation(title: str, chapter: Optional[str], page: Optional[int], label: Optional[str]) -> str:
    parts = [title]
    if chapter:
        parts.append(chapter)
    if label and page and str(label) != str(page):
        parts.append(f"p. {label} (PDF page {page})")
    elif page:
        parts.append(f"p. {page}")
    return ", ".join(parts)


def _snip(text: str) -> str:
    t = MARK_RE.sub("", text).strip()
    t = re.sub(r"\s+", " ", t)
    return t if len(t) <= SNIPPET_CHARS else t[:SNIPPET_CHARS].rsplit(" ", 1)[0] + "…"


def _key(r: dict) -> tuple:
    return (r["source"], r.get("page"), re.sub(r"\W+", "", r["snippet"])[:40].lower())


def rrf(lists: list[list[dict]], k: int, c: int = 60) -> list[dict]:
    """Reciprocal rank fusion. Results seen by several backends keep one entry listing all of them."""
    scores, first, seen = {}, {}, {}
    for lst in lists:
        for rank, r in enumerate(lst):
            key = _key(r)
            scores[key] = scores.get(key, 0) + 1 / (c + rank + 1)
            first.setdefault(key, r)
            seen.setdefault(key, set()).add(r["backend"])
    out = []
    for key, sc in sorted(scores.items(), key=lambda x: -x[1])[:k]:
        out.append({**first[key], "score": round(sc, 4), "backends": sorted(seen[key])})
    return out


class KnowledgeBase:
    def __init__(self, settings: Settings, ai: AIService):
        self.s, self.ai = settings, ai
        self.s.library_dir.mkdir(parents=True, exist_ok=True)
        (self.s.library_dir / "files").mkdir(exist_ok=True)
        self.s.inbox_dir.mkdir(exist_ok=True)

    # ------------------------------------------------------------ registration
    @property
    def use_local(self) -> bool:
        return self.s.kb_provider in ("local", "both")

    @property
    def use_openai(self) -> bool:
        return self.s.kb_provider in ("openai", "both")

    def register(self, src: Path, *, title: Optional[str] = None, category: str = "general",
                 level: Optional[str] = None, topic: Optional[str] = None, move: bool = False) -> tuple[int, bool]:
        """Store the file and create a document row. Returns (doc_id, created)."""
        if category not in CATEGORIES:
            raise ValueError(f"category must be one of {sorted(CATEGORIES)}")
        h = hashlib.sha256()
        with open(src, "rb") as f:
            for blk in iter(lambda: f.read(1 << 20), b""):
                h.update(blk)
        sha = h.hexdigest()
        with connect(self.s.db_path) as c:
            ex = c.execute("SELECT id FROM documents WHERE sha256=?", (sha,)).fetchone()
            if ex:
                if move:
                    src.unlink(missing_ok=True)
                return ex["id"], False
            dest = self.s.library_dir / "files" / f"{sha[:16]}{src.suffix.lower()}"
            (shutil.move if move else shutil.copy2)(src, dest)
            cur = c.execute("INSERT INTO documents(title,filename,path,sha256,category,level,topic) VALUES (?,?,?,?,?,?,?)",
                            (title or src.stem.replace("_", " "), src.name, str(dest), sha, category, level, topic))
            return cur.lastrowid, True

    # --------------------------------------------------------------- ingestion
    def ingest(self, doc_id: int) -> dict:
        with connect(self.s.db_path) as c:
            d = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if not d:
            raise KeyError(doc_id)
        try:
            parsed = parse_document(Path(d["path"]))
        except ParseError as e:
            self._set(doc_id, status="failed", error=str(e))
            return self.document(doc_id)
        except Exception as e:  # never let one bad file crash the worker
            self._set(doc_id, status="failed", error=f"Unexpected parser error: {type(e).__name__}: {e}")
            return self.document(doc_id)
        q = parsed.quality
        self._set(doc_id, quality_json=json.dumps(q), pages=q["pages"])
        if q["status"] == "needs_ocr":
            self._set(doc_id, status="needs_ocr", error=q["warnings"][0])
            return self.document(doc_id)
        chunks = chunk_pages(parsed.pages)
        if not chunks:
            self._set(doc_id, status="failed", error="No usable text could be extracted.")
            return self.document(doc_id)
        if self.use_local:
            self._index_local(doc_id, chunks)
        self._set(doc_id, status="ready", error=None, chunk_count=len(chunks))
        if self.use_openai:
            self.sync_openai(doc_id, parsed)
        return self.document(doc_id)

    def _set(self, doc_id: int, **kw) -> None:
        with connect(self.s.db_path) as c:
            c.execute(f"UPDATE documents SET {','.join(k + '=?' for k in kw)} WHERE id=?", (*kw.values(), doc_id))

    def _index_local(self, doc_id: int, chunks: list[dict]) -> None:
        with connect(self.s.db_path) as c:
            for row in c.execute("SELECT id FROM chunks WHERE document_id=?", (doc_id,)).fetchall():
                c.execute("DELETE FROM chunks_fts WHERE rowid=?", (row["id"],))
            c.execute("DELETE FROM chunks WHERE document_id=?", (doc_id,))
            for i, ch in enumerate(chunks):
                cur = c.execute("INSERT INTO chunks(document_id,ord,text,page,page_label,chapter) VALUES (?,?,?,?,?,?)",
                                (doc_id, i, ch["text"], ch["page"], ch["page_label"], ch["chapter"]))
                c.execute("INSERT INTO chunks_fts(rowid,text) VALUES (?,?)", (cur.lastrowid, ch["text"]))
            c.execute("UPDATE documents SET local_status='indexed', embedded=0 WHERE id=?", (doc_id,))
        self.embed_document(doc_id)

    def embed_document(self, doc_id: int) -> str:
        """Semantic vectors need the API; without a key the doc stays keyword-searchable."""
        if not self.ai.available:
            return "skipped: no API key (keyword search only)"
        with connect(self.s.db_path) as c:
            rows = c.execute("SELECT id,text FROM chunks WHERE document_id=? ORDER BY ord", (doc_id,)).fetchall()
        try:
            vecs = self.ai.embed([r["text"] for r in rows])
        except AIUnavailable as e:
            return f"failed: {e}"
        with connect(self.s.db_path) as c:
            for r, v in zip(rows, vecs):
                c.execute("UPDATE chunks SET embedding=? WHERE id=?", (json.dumps(v), r["id"]))
            c.execute("UPDATE documents SET embedded=1 WHERE id=?", (doc_id,))
        return "ok"

    def _vs_id(self) -> str:
        with connect(self.s.db_path) as c:
            r = c.execute("SELECT value FROM kv WHERE key='openai_vector_store'").fetchone()
        if r:
            return r["value"]
        vid = self.ai.vs_create("english-daily-trainer")
        with connect(self.s.db_path) as c:
            c.execute("INSERT OR REPLACE INTO kv(key,value) VALUES ('openai_vector_store',?)", (vid,))
        return vid

    def sync_openai(self, doc_id: int, parsed: Optional[Parsed] = None) -> dict:
        with connect(self.s.db_path) as c:
            d = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if d["status"] != "ready":
            return self.document(doc_id)
        if not self.ai.available:
            self._set(doc_id, openai_status="skipped", openai_note="No API key: only the local index is used. Add a key in Settings, then re-index.")
            return self.document(doc_id)
        try:
            parsed = parsed or parse_document(Path(d["path"]))
            lines = []
            for pg in parsed.pages:
                for para in chunk_pages([pg]):
                    tag = f"[[p{pg.number}|{pg.chapter or ''}]]" if pg.number else f"[[s|{pg.chapter or ''}]]"
                    lines.append(f"{tag} {para['text']}")
            data = ("\n\n".join(lines)).encode()
            attrs = {"document_id": doc_id, "category": d["category"], "level": d["level"] or "", "title": d["title"][:200]}
            vs = self._vs_id()
            fid = self.ai.vs_add(vs, Path(d["filename"]).stem + ".txt", data, attrs)
            self._set(doc_id, openai_status="indexed", openai_file_id=fid, openai_note=None)
        except (AIUnavailable, ParseError) as e:
            self._set(doc_id, openai_status="failed", openai_note=str(e))
        return self.document(doc_id)

    def delete(self, doc_id: int) -> bool:
        with connect(self.s.db_path) as c:
            d = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
            if not d:
                return False
            for r in c.execute("SELECT id FROM chunks WHERE document_id=?", (doc_id,)).fetchall():
                c.execute("DELETE FROM chunks_fts WHERE rowid=?", (r["id"],))
            c.execute("DELETE FROM chunks WHERE document_id=?", (doc_id,))
            c.execute("DELETE FROM documents WHERE id=?", (doc_id,))
        if d["openai_file_id"] and self.ai.available:
            try:
                self.ai.vs_delete_file(self._vs_id(), d["openai_file_id"])
            except AIUnavailable:
                pass
        Path(d["path"]).unlink(missing_ok=True)
        return True

    def scan_inbox(self, category: str = "general") -> list[int]:
        """Register and index every supported file dropped into data/library/inbox/."""
        ids = []
        for p in sorted(self.s.inbox_dir.iterdir()):
            if p.is_file() and p.suffix.lower() in {".pdf", ".docx", ".txt", ".md"}:
                doc_id, created = self.register(p, category=category, move=True)
                if created:
                    self.ingest(doc_id)
                ids.append(doc_id)
        return ids

    # ----------------------------------------------------------------- queries
    def document(self, doc_id: int) -> dict:
        with connect(self.s.db_path) as c:
            d = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        return self._view(d) if d else {}

    def documents(self) -> list[dict]:
        with connect(self.s.db_path) as c:
            return [self._view(d) for d in c.execute("SELECT * FROM documents ORDER BY id DESC")]

    @staticmethod
    def _view(d) -> dict:
        v = {k: d[k] for k in ("id", "title", "filename", "category", "level", "topic", "status", "error", "pages",
                               "chunk_count", "local_status", "embedded", "openai_status", "openai_note", "created_at")}
        v["quality"] = json.loads(d["quality_json"]) if d["quality_json"] else None
        return v

    def ready_count(self) -> int:
        with connect(self.s.db_path) as c:
            return c.execute("SELECT COUNT(*) FROM documents WHERE status='ready'").fetchone()[0]

    def search(self, query: str, *, mode: str = "auto", category: Optional[str] = None, level: Optional[str] = None,
               k: int = 5) -> dict:
        """Returns {"results": [...], "backends_used": [...], "notes": [...]}. Never raises for a missing backend."""
        notes, lists, used = [], [], []
        want_local = mode in ("auto", "hybrid", "local") and self.use_local
        want_openai = mode in ("auto", "hybrid", "openai") and self.use_openai
        if mode == "openai" and not self.use_openai:
            notes.append("KB_PROVIDER excludes OpenAI search.")
        if mode == "local" and not self.use_local:
            notes.append("KB_PROVIDER excludes the local index.")
        if want_local:
            lists.append(self._search_local(query, category, level, k * 2, notes))
            used.append("local")
        if want_openai:
            if not self.ai.available:
                notes.append("OpenAI search skipped: no API key.")
            else:
                try:
                    lists.append(self._search_openai(query, category, level, k * 2))
                    used.append("openai")
                except AIUnavailable as e:
                    notes.append(f"OpenAI search failed: {e}")
        results = rrf([l for l in lists if l], k) if len(lists) > 1 else (lists[0][:k] if lists else [])
        return {"results": results, "backends_used": used, "notes": notes}

    def _filter_ids(self, c, category, level) -> list[int]:
        q, a = "SELECT id FROM documents WHERE status='ready'", []
        if category:
            q += " AND category=?"; a.append(category)
        if level:
            q += " AND (level=? OR level IS NULL OR level='')"; a.append(level)
        return [r["id"] for r in c.execute(q, a)]

    def _row_to_result(self, r, backend: str, score: float) -> dict:
        return {"source": r["title"], "document_id": r["document_id"], "chapter": r["chapter"], "page": r["page"],
                "page_label": r["page_label"], "category": r["category"], "level": r["level"],
                "citation": citation(r["title"], r["chapter"], r["page"], r["page_label"]),
                "snippet": _snip(r["text"]), "score": round(score, 4), "backend": backend}

    def _search_local(self, query: str, category, level, k: int, notes: list) -> list[dict]:
        toks = _tokens(query)
        if not toks:
            return []
        with connect(self.s.db_path) as c:
            ids = self._filter_ids(c, category, level)
            if not ids:
                return []
            marks = ",".join("?" * len(ids))
            match = " OR ".join(f'"{t}"' for t in toks)
            kw = c.execute(f"""SELECT ch.*, d.title, d.category, d.level, bm25(chunks_fts) s FROM chunks_fts
                JOIN chunks ch ON ch.id=chunks_fts.rowid JOIN documents d ON d.id=ch.document_id
                WHERE chunks_fts MATCH ? AND ch.document_id IN ({marks}) ORDER BY s LIMIT ?""", (match, *ids, k)).fetchall()
            kw_res = [self._row_to_result(r, "local", -r["s"]) for r in kw]
            vec_res = []
            if self.ai.available:
                rows = c.execute(f"""SELECT ch.*, d.title, d.category, d.level FROM chunks ch JOIN documents d ON d.id=ch.document_id
                    WHERE ch.embedding IS NOT NULL AND ch.document_id IN ({marks})""", ids).fetchall()
                if rows:
                    try:
                        qv = np.array(self.ai.embed([query])[0], dtype=np.float32)
                        mat = np.array([json.loads(r["embedding"]) for r in rows], dtype=np.float32)
                        sims = mat @ qv / (np.linalg.norm(mat, axis=1) * np.linalg.norm(qv) + 1e-9)
                        for i in np.argsort(-sims)[:k]:
                            if sims[i] > MIN_SEMANTIC_SIM:
                                vec_res.append(self._row_to_result(rows[i], "local", float(sims[i])))
                    except AIUnavailable as e:
                        notes.append(f"Semantic search unavailable, using keyword only: {e}")
            elif c.execute("SELECT COUNT(*) FROM chunks WHERE embedding IS NULL").fetchone()[0]:
                notes.append("Local semantic search off (no embeddings yet); keyword search only.")
        if vec_res and kw_res:
            return rrf([kw_res, vec_res], k)
        return (vec_res or kw_res)[:k]

    def _search_openai(self, query: str, category, level, k: int) -> list[dict]:
        filt = None
        conds = []
        if category:
            conds.append({"type": "eq", "key": "category", "value": category})
        if level:
            conds.append({"type": "eq", "key": "level", "value": level})
        if conds:
            filt = conds[0] if len(conds) == 1 else {"type": "and", "filters": conds}
        hits = self.ai.vs_search(self._vs_id(), query, k, filt)
        out = []
        with connect(self.s.db_path) as c:
            for h in hits:
                doc = c.execute("SELECT * FROM documents WHERE openai_file_id=?", (h["file_id"],)).fetchone()
                title = doc["title"] if doc else (h["attributes"].get("title") or h["filename"])
                m = MARK_RE.search(h["text"])          # page comes from our own markers, otherwise unknown
                page = int(m.group(1)) if m and m.group(1) else None
                chapter = (m.group(2) or None) if m else None
                label = None
                if doc and page:
                    r = c.execute("SELECT page_label FROM chunks WHERE document_id=? AND page=? LIMIT 1", (doc["id"], page)).fetchone()
                    label = r["page_label"] if r else None
                out.append({"source": title, "document_id": doc["id"] if doc else None, "chapter": chapter, "page": page,
                            "page_label": label, "category": doc["category"] if doc else h["attributes"].get("category"),
                            "level": doc["level"] if doc else None, "citation": citation(title, chapter, page, label),
                            "snippet": _snip(h["text"]), "score": round(h["score"], 4), "backend": "openai"})
        return out

    # --------------------------------------------------- lesson-facing helpers
    def references(self, query: str, category: Optional[str] = None, k: int = 3) -> list[dict]:
        """Short cited excerpts for lessons. Silent no-op when no book is indexed."""
        if not self.ready_count():
            return []
        try:
            res = self.search(query, mode="auto", category=category, k=k)["results"]
        except Exception:
            return []
        return [{"citation": r["citation"], "snippet": r["snippet"], "backends": r.get("backends") or [r["backend"]]} for r in res]
