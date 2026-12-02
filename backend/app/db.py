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


def init_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as c:
        c.executescript(SCHEMA)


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
