# English Daily Trainer — Phase 1 MVP

Core learning loop (one conversation, three mandatory tasks, recording, STT, AI evaluation, correction, retry, SQLite persistence).
Grammar days, RAG, curriculum scheduling, personas and analytics are **not built yet** (Phases 2–5).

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

## Known limitations (be honest)
- **Pronunciation is not truly assessed.** The "intelligibility" score is a proxy from Whisper segment confidence (`whisper-1` only);
  with other STT models it is `unavailable` and the weights are renormalised. A phoneme-level engine is future work (Phase 4).
- Fluency is judged from the transcript text, not from timing/pauses in the audio.
- Adaptive "similar question with different wording" on retry is not implemented; retry re-asks the same question.
- Single user, no auth, no consent screen beyond `RETAIN_AUDIO`. Mistake status (weak/improving/new) is a simple frequency heuristic.
- Not run against the live OpenAI API in this build environment (no key/network): prompts, model names and SDK calls are unverified live. Tests use a fake AI.
- Scores are internal indicators, not CEFR.
