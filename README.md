# English Daily Trainer — Phases 1–3

**Phase 1:** core learning loop (three mandatory tasks, recording, STT, AI evaluation, correction, retry, SQLite persistence).
**Phase 2:** weekly schedule, 50/10/40 ratio balancing, Grammar Day, spaced repetition, error-driven topics, adaptive difficulty, weekly review.
**Phase 3:** Knowledge Library (PDF/DOCX/TXT → parse → chunk → local index **and** OpenAI vector store, cited retrieval, lesson grounding).
Personas/pronunciation (Phase 4) and analytics/export (Phase 5) are **not built yet**.

> **Học trên điện thoại / tablet / laptop / web:** xem [DEPLOY.md](DEPLOY.md) (HTTPS, mật khẩu, PWA, Docker, Render/Fly.io).

## Windows .exe
`pyinstaller english_trainer.spec` builds a one-file app (`launcher.py` starts the server on 127.0.0.1 and opens the browser; settings/data in `%LOCALAPPDATA%\EnglishDailyTrainer`). PyInstaller cannot cross-compile, so the Windows build runs on GitHub Actions (`.github/workflows/build-windows.yml`, *Run workflow* or push a `v*` tag) and publishes `EnglishDailyTrainer-windows.zip`. The exe is unsigned, so SmartScreen shows a warning on first run. End-user steps: `windows/README-WINDOWS.txt`.

## API key (stays local)
Paste it on the app's **Settings** page (or put `OPENAI_API_KEY=` in `.env`). It is stored only in the local `.env` (`%LOCALAPPDATA%\EnglishDailyTrainer\.env` for the .exe), which is git-ignored; no endpoint ever returns it (only a masked hint), and a test fails if anything that looks like a key is committed. Changing it from another device requires `APP_PASSWORD`.
Without a key: grammar exercises, spaced-repetition cards, keyword search of your books and the schedule work; the listen → speak → evaluate loop, TTS and AI generation do not.

## Run locally
```bash
cd english-daily-trainer
pip install -r requirements.txt
cp .env.example .env          # put OPENAI_API_KEY in .env (backend only)
python -m uvicorn backend.app.main:app_factory --factory --port 8000
# open http://localhost:8000   (microphone needs localhost or HTTPS)
python -m pytest -q           # tests (use a test-only fake AI; no network)
```
Without a key the app starts, lets you open a bundled lesson and do Task 1 with browser-voice fallback, and every AI feature
(TTS, STT, evaluation, generation) reports **unavailable** — nothing is simulated.

## Structure
```
backend/app/  config.py db.py schemas.py scoring.py ai.py seed.py main.py
frontend/     index.html style.css app.js      (Dashboard, Learning Room, Mistake Notebook)
tests/        conftest.py (FakeAI, test only)  test_workflow.py
```

## Architecture (modules)
| Module | Where | Responsibility |
|---|---|---|
| Scenario / Curriculum (minimal) | `seed.py`, `POST /api/sessions` | bundled authored scenarios or AI-generated (validated `Scenario` JSON); weak error areas are fed into generation |
| Audio Engine | `ai.py`, upload/audio routes | TTS, original-audio preservation, STT |
| Evaluation Engine | `evaluate` route + `scoring.py` | AI judges grammar/vocab/relevance/fluency + errors; **server** computes weighted score and pass decision |
| Correction Engine | same payload | corrected / natural / professional versions, learning point, retry |
| Progress Engine | `/api/progress`, `/api/mistakes`, report | aggregates from SQLite |

Flow enforced by the server: Task 1 (typed dictation, question hidden until submitted) → Task 2 (audio saved, then STT) →
Task 3 (typed answer, never pre-filled; similarity vs transcript stored) → evaluate → retry (new attempt, `attempt_number`+1, max 3 → question marked **weak**).
Pass = grammar ≥ 80, meaning preserved, no critical errors, speech present. Weights: grammar 25, vocab 20, relevance 20, pronunciation 20, fluency 15.

## API (JSON, `/api`)
`GET /status` · `POST /sessions {category, generate}` · `GET /sessions/active|{id}|{id}/report` · `POST /sessions/{id}/finish` ·
`GET /questions/{id}/audio` (TTS mp3) · `POST /questions/{id}/listening {typed}` · `POST /questions/{id}/retry` ·
`POST /attempts/{id}/audio` (multipart `audio`) · `POST /attempts/{id}/transcribe` · `PUT /attempts/{id}/written {text}` ·
`POST /attempts/{id}/evaluate` · `GET /mistakes` · `GET /progress`.
Errors: `{"detail":{"code","message"}}` — `503 ai_unavailable`, `502 ai_invalid_output`, `409 task_order`, `422 empty_*`.

## Phase 2 — how it works
- **Weekly template** (`curriculum.py`): Mon technical · Tue grammar · Wed daily · Thu grammar · Fri technical+business · Sat daily · Sun review. `POST /api/lessons/today` builds the lesson (one per day, idempotent). The 30-day cycle day is shown on the dashboard; content is generated per day, not fixed in advance.
- **50/10/40 balancing:** per-day *question quotas* are computed from the last 28 days of questions. Fridays split 6 questions between technical/business by largest deficit; single-category days add/remove one question when the rolling share drifts >7 points (after 20 questions). A 4-week simulation lands at 48/11/41 (tested ±5 points). Business is never a fixed weekday.
- **Grammar Day** (`grammar_bank.py`, `phase2.py`): stages review → rule → guided exercises → **speaking (reuses the 3-task loop + AI evaluation)** → test → finish. Exercises are authored and graded deterministically (2 tries, then the answer is revealed and becomes a review card). 7 topics (Tue: past vs perfect, question formation, linking clauses, articles; Thu: conditionals, modals, prepositions).
- **Error-driven topic choice:** each topic scores = recent mistakes in its categories + (100 − mastery) + due-for-review + never-practised bonus; the weakest topic in the day's pool wins.
- **Spaced repetition** (`srs.py`, simplified SM-2, intervals 1 → 3 → ×ease days): every evaluated error and new vocabulary item becomes a card due the next day; wrong answers reset to 1 day. Grammar topic mastery is scheduled the same way. Review page + due badge.
- **Adaptive difficulty:** after each finished lesson, last 10 closed questions: pass ≥80% and grammar ≥88 → one level up; pass <40% → one level down (B1 → B1+ → B1/B2 → B2− → B2). The level is passed to AI scenario generation; it does not change bundled content.
- **Weekly review (Sun):** this-week vs last-week mistake trend, pass/weak counts, and the due cards.
- New API: `GET /curriculum/today|week` · `POST /lessons/today` · `POST /sessions/{id}/advance` · `POST /sessions/{id}/grammar/{guided|test}/{idx}/answer` · `GET /reviews/due|stats` · `POST /reviews/{id}/answer` · `GET /grammar/mastery` · `GET /profile` · `GET /review/weekly`. `?date=YYYY-MM-DD` overrides "today" (used by tests).
- Phase 1 databases are migrated in place on startup.

## Phase 3 — Knowledge Library (RAG)
**Add books:** Library page (upload) · or drop files into `data/library/inbox/` and press *scan folder* · or CLI:
`python -m backend.app.ingest book.pdf --category grammar --level B1` / `python -m backend.app.ingest --inbox`.
Duplicates are detected by SHA-256. Categories: grammar, vocabulary, general, business, technical, other.

**Pipeline** (`kb_parse.py`, `kb.py`): parse (PDF per page via pypdf, DOCX headings, TXT) → quality check → chunk (≈900 chars, **never across pages**) → store.
Metadata is taken only from the file: PDF outline/bookmarks (fallback: "Unit/Chapter N" headings) for chapter, PDF page index and printed page label for page.
DOCX/TXT have no pages, so `page` is empty — never invented. Citation example: `Oxford Grammar, Unit 4 Past simple, p. 45 (PDF page 47)`.

**Two backends, one `search()`** (`mode=auto|local|openai|hybrid`, results fused with reciprocal-rank fusion):
| | Local | OpenAI File Search |
|---|---|---|
| Index | SQLite FTS5 (BM25, stemming) + embeddings (`EMBED_MODEL`) when a key exists | page-annotated text uploaded to a vector store, file attributes `category/level` |
| Works offline / without key | keyword search yes | no |
| Page/chapter | exact (from chunks) | recovered from `[[pN|chapter]]` markers in each returned passage; unknown (`null`) if absent |
`KB_PROVIDER=local|openai|both` controls what is indexed. Without a key books are still indexed locally; `Re-index → openai` syncs later.

**Quality gate:** scanned/image PDFs (≥50% empty pages) get status `needs_ocr` and are *not* indexed; garbled text (bad OCR/font encoding) raises a warning shown in the UI.

**Where the books are used:** (1) Grammar Day rule screen shows up to 3 short cited excerpts ("From your books"); (2) AI-generated scenarios receive excerpts as grounding (vocabulary/phrasing only, "don't copy") and the session records `grounded_on`; (3) free search in the Library. Excerpts are capped at ~450 characters — the app does not reproduce chapters. Only upload material you are licensed to use.

API: `GET/POST /api/library/documents` · `GET/DELETE /api/library/documents/{id}` · `POST …/{id}/reindex?backend=all|local|openai` · `POST /api/library/scan` · `GET /api/library/search?q&mode&category&level&k` · `GET /api/vocabulary`.

## Known limitations (be honest)
- **OpenAI vector store calls are untested against the live API** (no key/network here): `vector_stores.create/files.create_and_poll/search` and attribute filters follow the documented SDK but may need small adjustments. Tests use a fake with the same interface; the local backend is tested with real generated PDFs.
- No OCR is performed. Run `ocrmypdf` on scanned books first.
- PDF text extraction depends on the file: multi-column layouts, tables and sidebars can interleave text; chapter detection needs bookmarks or "Unit N" headings.
- `MIN_SEMANTIC_SIM=0.30` is an untuned starting value; tune it on your real books.
- Grammar-day excerpts are chosen by topic title + first rule, so quality depends on how your book words that topic. Retrieval does not yet rewrite exercises from the book (Phase 4/5).
- Grammar exercises are authored (7 topics × 4 guided + 2 test); AI-generated exercises are not implemented, because deterministic answer keys need human-written alternatives.
- Bundled scenarios hold only 3–6 questions per category and rotate; use "generate with AI" for variety (needs the key).
- Error → topic mapping and the mastery formula are heuristics; the "weak/improving/watch" notebook status is a 14-day frequency trend.
- Mistake cards are graded by fuzzy text similarity (≥85%) against the AI's correction, so a valid but differently-worded fix can be marked wrong.
- **Pronunciation is not truly assessed.** The "intelligibility" score is a proxy from Whisper segment confidence (`whisper-1` only);
  with other STT models it is `unavailable` and the weights are renormalised. A phoneme-level engine is future work (Phase 4).
- Fluency is judged from the transcript text, not from timing/pauses in the audio.
- Adaptive "similar question with different wording" on retry is not implemented; retry re-asks the same question.
- Single user. Optional shared password (`APP_PASSWORD`, rate-limited, HMAC cookie) — no per-user accounts, no consent screen beyond `RETAIN_AUDIO`. Mistake status (weak/improving/new) is a simple frequency heuristic.
- Not run against the live OpenAI API in this build environment (no key/network): prompts, model names and SDK calls are unverified live. Tests use a fake AI.
- Scores are internal indicators, not CEFR.
