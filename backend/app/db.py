import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  category TEXT NOT NULL,
  scenario_json TEXT NOT NULL,
  scenario_source TEXT NOT NULL,           -- 'bundled' | 'ai'
  status TEXT NOT NULL DEFAULT 'active',   -- active | finished
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  finished_at TEXT
);
CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL REFERENCES sessions(id),
  idx INTEGER NOT NULL,
  external_id TEXT,
  text TEXT NOT NULL,
  expected_concepts TEXT NOT NULL DEFAULT '[]',
  grammar_targets TEXT NOT NULL DEFAULT '[]',
  revealed INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'pending'   -- pending | passed | weak
);
CREATE TABLE IF NOT EXISTS attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  question_id INTEGER NOT NULL REFERENCES questions(id),
  attempt_number INTEGER NOT NULL,
  listening_typed TEXT,
  listening_json TEXT,
  audio_path TEXT,
  transcript TEXT,
  stt_confidence REAL,
  written_text TEXT,
  spoken_written_similarity REAL,
  evaluation_json TEXT,
  correction_json TEXT,
  overall_score REAL,
  passed INTEGER,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE(question_id, attempt_number)
);
CREATE TABLE IF NOT EXISTS mistakes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  attempt_id INTEGER NOT NULL REFERENCES attempts(id),
  category TEXT NOT NULL,
  severity TEXT NOT NULL,
  original TEXT NOT NULL,
  correction TEXT NOT NULL,
  explanation TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS vocabulary (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  attempt_id INTEGER NOT NULL REFERENCES attempts(id),
  term TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS profile (
  id INTEGER PRIMARY KEY CHECK (id=1),
  start_date TEXT NOT NULL,
  difficulty INTEGER NOT NULL DEFAULT 2     -- 1=B1 .. 5=B2
);
CREATE TABLE IF NOT EXISTS grammar_results (
  session_id INTEGER NOT NULL REFERENCES sessions(id),
  phase TEXT NOT NULL,                      -- guided | test
  idx INTEGER NOT NULL,
  tries INTEGER NOT NULL DEFAULT 0,
  correct INTEGER NOT NULL DEFAULT 0,
  revealed INTEGER NOT NULL DEFAULT 0,
  last_answer TEXT,
  PRIMARY KEY (session_id, phase, idx)
);
CREATE TABLE IF NOT EXISTS grammar_mastery (
  topic TEXT PRIMARY KEY,
  mastery REAL NOT NULL DEFAULT 0,
  sessions INTEGER NOT NULL DEFAULT 0,
  last_practiced TEXT,
  next_review TEXT,
  interval_days INTEGER NOT NULL DEFAULT 0,
  ease REAL NOT NULL DEFAULT 2.3,
  reps INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS review_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,                       -- mistake | vocab
  prompt TEXT NOT NULL,
  answer TEXT NOT NULL,
  hint TEXT NOT NULL DEFAULT '',
  category TEXT,
  due_at TEXT NOT NULL,
  interval_days INTEGER NOT NULL DEFAULT 0,
  ease REAL NOT NULL DEFAULT 2.3,
  reps INTEGER NOT NULL DEFAULT 0,
  lapses INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE(kind, prompt, answer)
);
"""

SCHEMA_V3 = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  filename TEXT NOT NULL,
  path TEXT NOT NULL,
  sha256 TEXT NOT NULL UNIQUE,
  category TEXT NOT NULL DEFAULT 'general',  -- grammar|vocabulary|general|business|technical|other
  level TEXT,
  topic TEXT,
  status TEXT NOT NULL DEFAULT 'pending',    -- pending|ready|needs_ocr|failed
  error TEXT,
  quality_json TEXT,
  pages INTEGER NOT NULL DEFAULT 0,
  chunk_count INTEGER NOT NULL DEFAULT 0,
  local_status TEXT NOT NULL DEFAULT 'none', -- none|indexed|failed
  embedded INTEGER NOT NULL DEFAULT 0,
  openai_status TEXT NOT NULL DEFAULT 'none',-- none|indexed|skipped|failed
  openai_note TEXT,
  openai_file_id TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS chunks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  ord INTEGER NOT NULL,
  text TEXT NOT NULL,
  page INTEGER,
  page_label TEXT,
  chapter TEXT,
  embedding TEXT
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(document_id);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, tokenize='porter unicode61');
"""

# Columns added after Phase 1: (table, column, ddl)
MIGRATIONS = [
    ("sessions", "lesson_type", "TEXT NOT NULL DEFAULT 'conversation'"),
    ("sessions", "lesson_date", "TEXT"),
    ("sessions", "stage", "TEXT"),
    ("sessions", "plan_json", "TEXT"),
    ("questions", "category", "TEXT"),
    ("questions", "topic", "TEXT"),
    ("questions", "role", "TEXT"),
    ("questions", "context", "TEXT"),
]


def init_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as c:
        c.executescript(SCHEMA)
        c.executescript(SCHEMA_V2)
        c.executescript(SCHEMA_V3)
        for table, col, ddl in MIGRATIONS:  # idempotent upgrade of Phase 1 databases
            cols = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


@contextmanager
def connect(path: Path):
    conn = sqlite3.connect(path, check_same_thread=False)  # one connection per request
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
