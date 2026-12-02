"""CLI: add books to the knowledge base without the UI.
  python -m backend.app.ingest book1.pdf book2.pdf --category grammar --level B1
  python -m backend.app.ingest --inbox            # index everything in data/library/inbox/
"""
import argparse
from pathlib import Path

from .ai import AIService
from .config import Settings
from .db import init_db
from .kb import CATEGORIES, KnowledgeBase


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("--category", default="general", choices=sorted(CATEGORIES))
    ap.add_argument("--level")
    ap.add_argument("--title")
    ap.add_argument("--inbox", action="store_true")
    a = ap.parse_args(argv)
    s = Settings.from_env()
    init_db(s.db_path)
    kb = KnowledgeBase(s, AIService(s))
    ids = kb.scan_inbox(a.category) if a.inbox else []
    for f in a.files:
        doc_id, created = kb.register(f, title=a.title, category=a.category, level=a.level)
        if created:
            kb.ingest(doc_id)
        ids.append(doc_id)
    for i in ids:
        d = kb.document(i)
        print(f"#{d['id']} {d['title']}: {d['status']} · {d['chunk_count']} chunks · local={d['local_status']} openai={d['openai_status']}"
              + (f" · {d['error']}" if d["error"] else ""))
        for w in (d["quality"] or {}).get("warnings", []):
            print("   warning:", w)


if __name__ == "__main__":
    main()
