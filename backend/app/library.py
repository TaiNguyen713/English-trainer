"""Knowledge Library routes + CLI-friendly helpers."""
import re
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import BackgroundTasks, File, Form, Query, UploadFile

from .db import connect
from .kb import CATEGORIES, KnowledgeBase


def register(app, settings, kb: KnowledgeBase, err):
    @app.get("/api/library/documents")
    def list_docs():
        return {"documents": kb.documents(), "provider": settings.kb_provider,
                "openai_available": kb.ai.available, "inbox": str(settings.inbox_dir)}

    @app.get("/api/library/documents/{doc_id}")
    def get_doc(doc_id: int):
        d = kb.document(doc_id)
        if not d:
            raise err(404, "not_found", "Document not found")
        return d

    @app.post("/api/library/documents")
    async def upload(background: BackgroundTasks, file: UploadFile = File(...), title: Optional[str] = Form(None),
                     category: str = Form("general"), level: Optional[str] = Form(None), topic: Optional[str] = Form(None)):
        if category not in CATEGORIES:
            raise err(422, "bad_category", f"category must be one of {sorted(CATEGORIES)}")
        name = Path(file.filename or "upload").name
        ext = Path(name).suffix.lower()
        if ext not in {".pdf", ".docx", ".txt", ".md"}:
            raise err(415, "unsupported", "Upload a PDF, DOCX or TXT file.")
        limit = settings.max_upload_mb * 1024 * 1024
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / re.sub(r"[^A-Za-z0-9._ -]", "_", name)
            size = 0
            with open(tmp, "wb") as out:
                while chunk := await file.read(1 << 20):
                    size += len(chunk)
                    if size > limit:
                        raise err(413, "too_large", f"File exceeds {settings.max_upload_mb} MB.")
                    out.write(chunk)
            if size == 0:
                raise err(422, "empty", "The file is empty.")
            doc_id, created = kb.register(tmp, title=(title or "").strip() or None, category=category,
                                          level=(level or "").strip() or None, topic=(topic or "").strip() or None)
        if created:
            background.add_task(kb.ingest, doc_id)   # parse + index off the request
        return {"document": kb.document(doc_id), "duplicate": not created}

    @app.post("/api/library/scan")
    def scan(background: BackgroundTasks, category: str = "general"):
        if category not in CATEGORIES:
            raise err(422, "bad_category", f"category must be one of {sorted(CATEGORIES)}")
        pending = [p.name for p in settings.inbox_dir.iterdir() if p.is_file()]
        background.add_task(kb.scan_inbox, category)
        return {"inbox": str(settings.inbox_dir), "files_found": pending}

    @app.post("/api/library/documents/{doc_id}/reindex")
    def reindex(doc_id: int, backend: str = Query("all", pattern="^(all|local|openai)$")):
        if not kb.document(doc_id):
            raise err(404, "not_found", "Document not found")
        if backend == "openai":
            return kb.sync_openai(doc_id)
        if backend == "local":
            kb.embed_document(doc_id)
            return kb.document(doc_id)
        return kb.ingest(doc_id)

    @app.delete("/api/library/documents/{doc_id}")
    def delete(doc_id: int):
        if not kb.delete(doc_id):
            raise err(404, "not_found", "Document not found")
        return {"deleted": doc_id}

    @app.get("/api/library/search")
    def search(q: str = Query(..., min_length=2), mode: str = Query("auto", pattern="^(auto|local|openai|hybrid)$"),
               category: Optional[str] = None, level: Optional[str] = None, k: int = Query(5, ge=1, le=10)):
        return kb.search(q, mode=mode, category=category, level=level, k=k)

    @app.get("/api/vocabulary")
    def vocabulary():
        """Personal technical-vocabulary library: terms collected from your own sessions."""
        with connect(settings.db_path) as c:
            rows = c.execute("""SELECT term, MAX(note) note, COUNT(*) seen, MIN(date(created_at)) first_seen
                                FROM vocabulary GROUP BY lower(term) ORDER BY MAX(id) DESC LIMIT 300""").fetchall()
        return {"terms": [dict(r) for r in rows]}
