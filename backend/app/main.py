import json
import logging
from datetime import date
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import scoring
from .ai import AIInvalidOutput, AIService, AIUnavailable
from .config import Settings
from .db import connect, init_db
from .schemas import EvaluationPayload, ListeningIn, Scenario, SessionIn, WrittenIn
from . import auth, library, phase2, settings_api, srs, curriculum
from .kb import KnowledgeBase
from .paths import bundle_root
from .scenarios import GROUND, generate_scenario
from .seed import BUNDLED

log = logging.getLogger("trainer")
FRONTEND = bundle_root() / "frontend"
MAX_AUDIO_BYTES = 25 * 1024 * 1024


def create_app(settings: Optional[Settings] = None, ai: Optional[AIService] = None) -> FastAPI:
    settings = settings or Settings.from_env()
    if settings.require_auth and not settings.app_password:
        # Fail closed: a public deployment without a password would expose your OpenAI key to anyone.
        raise RuntimeError("REQUIRE_AUTH is on but APP_PASSWORD is empty. Set APP_PASSWORD before starting.")
    ai = ai or AIService(settings)
    settings.audio_dir.mkdir(parents=True, exist_ok=True)
    init_db(settings.db_path)
    app = FastAPI(title="English Daily Trainer")
    kb = KnowledgeBase(settings, ai)
    auth.install(app, settings)

    def db():
        with connect(settings.db_path) as c:
            yield c

    def err(status: int, code: str, msg: str, **extra):
        return HTTPException(status, detail={"code": code, "message": msg, **extra})

    @app.exception_handler(AIUnavailable)
    async def _unavail(_: Request, e: AIUnavailable):
        return Response(json.dumps({"detail": {"code": "ai_unavailable", "message": str(e)}}),
                        status_code=503, media_type="application/json")

    @app.exception_handler(AIInvalidOutput)
    async def _invalid(_: Request, e: AIInvalidOutput):
        return Response(json.dumps({"detail": {"code": "ai_invalid_output", "message": str(e)}}),
                        status_code=502, media_type="application/json")

    def insert_questions(c, sid, rows):
        for i, q in enumerate(rows):
            c.execute("""INSERT INTO questions(session_id,idx,external_id,text,expected_concepts,grammar_targets,category,topic,role,context)
                         VALUES (?,?,?,?,?,?,?,?,?,?)""",
                      (sid, i, f"Q{i + 1:03d}", q["text"], json.dumps(q["expected_concepts"]), json.dumps(q["grammar_targets"]),
                       q["category"], q["topic"], q["role"], q["context"]))

    # ------------------------------------------------------------ helpers
    def weak_categories(c, limit=3):
        rows = c.execute("SELECT category, COUNT(*) n FROM mistakes GROUP BY category ORDER BY n DESC LIMIT ?", (limit,)).fetchall()
        return [r["category"] for r in rows]

    def attempt_view(a) -> dict:
        d = {
            "id": a["id"], "attempt_number": a["attempt_number"],
            "listening": json.loads(a["listening_json"]) if a["listening_json"] else None,
            "listening_typed": a["listening_typed"],
            "has_audio": bool(a["audio_path"]), "transcript": a["transcript"],
            "written_text": a["written_text"], "spoken_written_similarity": a["spoken_written_similarity"],
            "evaluation": json.loads(a["evaluation_json"]) if a["evaluation_json"] else None,
            "correction": json.loads(a["correction_json"]) if a["correction_json"] else None,
            "overall_score": a["overall_score"], "passed": None if a["passed"] is None else bool(a["passed"]),
        }
        return d

    def question_view(c, q) -> dict:
        attempts = [attempt_view(a) for a in c.execute(
            "SELECT * FROM attempts WHERE question_id=? ORDER BY attempt_number", (q["id"],))]
        return {
            "id": q["id"], "idx": q["idx"], "status": q["status"], "revealed": bool(q["revealed"]),
            # The question transcript stays hidden until the listening task is submitted.
            "text": q["text"] if q["revealed"] else None,
            "grammar_targets": json.loads(q["grammar_targets"]), "attempts": attempts,
            "category": q["category"], "topic": q["topic"], "role": q["role"], "context": q["context"],
            "max_attempts": settings.max_attempts,
        }

    def session_view(c, sid: int) -> dict:
        s = c.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if not s:
            raise err(404, "not_found", "Session not found")
        qs = c.execute("SELECT * FROM questions WHERE session_id=? ORDER BY idx", (sid,)).fetchall()
        sc = json.loads(s["scenario_json"])
        return {**phase2.extras(c, s),
            "id": s["id"], "status": s["status"], "category": s["category"],
            "scenario_source": s["scenario_source"],
            "scenario": {k: sc[k] for k in ("scenario_id", "role", "learner_role", "topic", "context", "objectives", "level")},
            "grounded_on": sc.get("grounded_on", []),
            "questions": [question_view(c, q) for q in qs],
            "done": sum(1 for q in qs if q["status"] != "pending"),
        }

    def get_question(c, qid):
        q = c.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
        if not q:
            raise err(404, "not_found", "Question not found")
        return q

    def get_attempt(c, aid):
        a = c.execute("SELECT * FROM attempts WHERE id=?", (aid,)).fetchone()
        if not a:
            raise err(404, "not_found", "Attempt not found")
        return a

    def latest_attempt(c, qid):
        return c.execute("SELECT * FROM attempts WHERE question_id=? ORDER BY attempt_number DESC LIMIT 1", (qid,)).fetchone()

    # ------------------------------------------------------------- status
    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.get("/api/status")
    def status():
        return {"ai": ai.status(), "max_attempts": settings.max_attempts, "retain_audio": settings.retain_audio}

    # ----------------------------------------------------------- sessions
    @app.post("/api/sessions")
    def create_session(body: SessionIn, c=Depends(db)):
        source = "bundled"
        if body.generate:
            level = curriculum.get_profile(c, date.today())["level"]
            scenario = generate_scenario(ai, body.category, 5, level, weak_categories(c), kb.references(*GROUND[body.category]))
            source = "ai"
        else:
            scenario = {**BUNDLED[body.category], "questions": BUNDLED[body.category]["questions"][:5]}
        cur = c.execute("INSERT INTO sessions(category,scenario_json,scenario_source) VALUES (?,?,?)",
                        (body.category, json.dumps(scenario), source))
        sid = cur.lastrowid
        insert_questions(c, sid, [{"text": q["question"], "expected_concepts": q.get("expected_concepts", []),
                                   "grammar_targets": q.get("grammar_targets", []), "category": body.category,
                                   "topic": scenario["topic"], "role": scenario["role"], "context": scenario["context"]}
                                  for q in scenario["questions"]])
        return session_view(c, sid)

    @app.get("/api/sessions/active")
    def active_session(c=Depends(db)):
        r = c.execute("SELECT id FROM sessions WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
        return session_view(c, r["id"]) if r else {"session": None}

    @app.get("/api/sessions/{sid}")
    def get_session(sid: int, c=Depends(db)):
        return session_view(c, sid)

    @app.post("/api/sessions/{sid}/finish")
    def finish(sid: int, c=Depends(db)):
        view = session_view(c, sid)
        c.execute("UPDATE sessions SET status='finished', finished_at=datetime('now') WHERE id=?", (sid,))
        phase2.on_finish(c, c.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone())
        return report(c, sid, view)

    def report(c, sid, view=None):
        view = view or session_view(c, sid)
        qs = view["questions"]
        last = [q["attempts"][-1] for q in qs if q["attempts"]]
        ev = [a["evaluation"] for a in last if a["evaluation"]]
        avg = lambda xs: round(sum(xs) / len(xs)) if xs else None
        mist = c.execute("""SELECT category, COUNT(*) n FROM mistakes WHERE attempt_id IN
            (SELECT a.id FROM attempts a JOIN questions q ON q.id=a.question_id WHERE q.session_id=?)
            GROUP BY category ORDER BY n DESC""", (sid,)).fetchall()
        vocab = c.execute("""SELECT DISTINCT term, note FROM vocabulary WHERE attempt_id IN
            (SELECT a.id FROM attempts a JOIN questions q ON q.id=a.question_id WHERE q.session_id=?)""", (sid,)).fetchall()
        return {
            "session_id": sid, "total_questions": len(qs),
            "passed": sum(1 for q in qs if q["status"] == "passed"),
            "weak": sum(1 for q in qs if q["status"] == "weak"),
            "avg_listening": avg([a["listening"]["score"] for a in last if a["listening"]]),
            "avg_grammar": avg([e["scores"]["grammar"] for e in ev]),
            "avg_vocabulary": avg([e["scores"]["vocabulary"] for e in ev]),
            "avg_fluency": avg([e["scores"]["fluency"] for e in ev]),
            "avg_intelligibility_proxy": avg([e["scores"]["pronunciation"] for e in ev if e["scores"]["pronunciation"] is not None]),
            "avg_attempts": avg([len(q["attempts"]) for q in qs if q["attempts"]]),
            "repeated_mistakes": [dict(r) for r in mist],
            "new_vocabulary": [dict(r) for r in vocab],
            "note": "Scores are internal progress indicators, not a CEFR assessment. Pronunciation is an STT-confidence proxy only.",
        }

    @app.get("/api/sessions/{sid}/report")
    def get_report(sid: int, c=Depends(db)):
        return report(c, sid)

    # ------------------------------------------------------- Task 1: listen
    @app.get("/api/questions/{qid}/audio")
    def question_audio(qid: int, c=Depends(db)):
        q = get_question(c, qid)
        path = settings.audio_dir / f"q{qid}_tts.mp3"
        if not path.exists():
            path.write_bytes(ai.tts(q["text"]))
        return FileResponse(path, media_type="audio/mpeg")

    @app.get("/api/questions/{qid}/fallback-text")
    def fallback_text(qid: int, c=Depends(db)):
        """Only for the labelled browser-voice fallback when server TTS is down.
        The UI speaks it without displaying it."""
        if ai.available:
            raise err(409, "tts_available", "Use server TTS.")
        return {"text": get_question(c, qid)["text"]}

    @app.post("/api/questions/{qid}/listening")
    def submit_listening(qid: int, body: ListeningIn, c=Depends(db)):
        q = get_question(c, qid)
        if not body.typed.strip():
            raise err(422, "empty", "Type what you heard first.")
        if latest_attempt(c, qid):
            raise err(409, "already_done", "Listening task already submitted for this question.")
        res = scoring.listening_result(q["text"], body.typed)
        c.execute("INSERT INTO attempts(question_id,attempt_number,listening_typed,listening_json) VALUES (?,?,?,?)",
                  (qid, 1, body.typed, json.dumps(res)))
        c.execute("UPDATE questions SET revealed=1 WHERE id=?", (qid,))
        return {"listening": res, "question": q["text"]}

    # -------------------------------------------------------- Task 2: speak
    def run_transcription(c, a):
        data = Path(a["audio_path"]).read_bytes()
        text, lp = ai.transcribe(data, Path(a["audio_path"]).name)
        if not text:
            raise err(422, "empty_transcript", "No speech was detected in the recording. Please record again.")
        c.execute("UPDATE attempts SET transcript=?, stt_confidence=? WHERE id=?", (text, lp, a["id"]))
        if not settings.retain_audio:
            Path(a["audio_path"]).unlink(missing_ok=True)
        return text

    @app.post("/api/attempts/{aid}/audio")
    async def upload_audio(aid: int, audio: UploadFile = File(...), c=Depends(db)):
        a = get_attempt(c, aid)
        if not a["listening_json"]:
            raise err(409, "task_order", "Complete Task 1 (listening) first.")
        if a["evaluation_json"]:
            raise err(409, "already_evaluated", "This attempt is closed. Start a retry.")
        data = await audio.read()
        if not data:
            raise err(422, "empty_audio", "The recording is empty (recording may have been interrupted).")
        if len(data) > MAX_AUDIO_BYTES:
            raise err(413, "too_large", "Recording is too large.")
        ext = Path(audio.filename or "").suffix.lower()
        ext = ext if ext in {".webm", ".mp4", ".m4a", ".ogg", ".wav", ".mp3"} else ".webm"
        path = settings.audio_dir / f"a{aid}{ext}"
        path.write_bytes(data)  # the original is preserved before any STT call
        c.execute("UPDATE attempts SET audio_path=?, transcript=NULL, stt_confidence=NULL WHERE id=?", (str(path), aid))
        c.commit()
        a = get_attempt(c, aid)
        try:
            text = run_transcription(c, a)
        except AIUnavailable as e:
            c.commit()
            return Response(json.dumps({"detail": {"code": "transcription_failed", "message": str(e),
                                                    "audio_saved": True}}), status_code=503, media_type="application/json")
        return {"transcript": text}

    @app.post("/api/attempts/{aid}/transcribe")
    def retranscribe(aid: int, c=Depends(db)):
        a = get_attempt(c, aid)
        if not a["audio_path"] or not Path(a["audio_path"]).exists():
            raise err(409, "no_audio", "No saved recording for this attempt.")
        return {"transcript": run_transcription(c, a)}

    # --------------------------------------------------------- Task 3: write
    @app.put("/api/attempts/{aid}/written")
    def submit_written(aid: int, body: WrittenIn, c=Depends(db)):
        a = get_attempt(c, aid)
        if not a["audio_path"] or not a["transcript"]:
            raise err(409, "task_order", "Record and transcribe your answer (Task 2) first.")
        if a["evaluation_json"]:
            raise err(409, "already_evaluated", "This attempt is closed. Start a retry.")
        if not body.text.strip():
            raise err(422, "empty", "Type what you said.")
        sim = scoring.similarity(a["transcript"], body.text)
        c.execute("UPDATE attempts SET written_text=?, spoken_written_similarity=? WHERE id=?", (body.text, sim, aid))
        return {"spoken_written_similarity": sim}

    # ------------------------------------------------------------ evaluate
    @app.post("/api/attempts/{aid}/evaluate")
    def evaluate(aid: int, c=Depends(db)):
        a = get_attempt(c, aid)
        if a["evaluation_json"]:
            return attempt_view(a)
        if not (a["listening_json"] and a["transcript"] and a["written_text"]):
            raise err(409, "task_order", "All three tasks must be completed before evaluation.")
        q = get_question(c, a["question_id"])
        prev = c.execute("SELECT * FROM attempts WHERE question_id=? AND attempt_number<? ORDER BY attempt_number DESC LIMIT 1",
                         (q["id"], a["attempt_number"])).fetchone()
        prev_txt = ""
        if prev and prev["evaluation_json"]:
            pe = json.loads(prev["evaluation_json"])
            prev_txt = "Previous attempt errors (check whether they are fixed now): " + json.dumps(
                [{"original": e["original"], "correction": e["correction"]} for e in pe["errors"]])
        prompt = f"""Evaluate a learner's answer in a speaking exercise.
Question asked: {q['text']}
Expected concepts: {q['expected_concepts']}
Grammar targets: {q['grammar_targets']}
Learner's SPOKEN answer (speech-to-text transcript; judge grammar from it, ignore punctuation/capitalisation): {a['transcript']!r}
Learner's WRITTEN answer (typed from memory): {a['written_text']!r}
Spoken/written word similarity: {a['spoken_written_similarity']}
Attempt number: {a['attempt_number']}. {prev_txt}

Rules: score each dimension 0-100 strictly for a B1->B2 learner. Do not praise incorrect English.
Judge grammar/vocabulary on what the learner actually said and wrote; list every real error with severity
(critical = meaning misunderstood, major = significant grammar/structure, minor = article/preposition/plural, naturalness = correct but unnatural).
"original" must be a verbatim excerpt from the learner's text. Do NOT score pronunciation (no audio access).
Fluency is judged from the transcript only (hesitation, fragments, repetition).
If there are no errors return an empty errors list. Provide corrected, natural conversational and professional versions of the whole answer.
Return JSON exactly like: {{"grammar_score":0,"vocabulary_score":0,"relevance_score":0,"fluency_score":0,"meaning_preserved":true,
"errors":[{{"original":"","correction":"","category":"grammar|article|preposition|verb_tense|collocation|vocabulary|word_order|naturalness","severity":"critical|major|minor|naturalness","explanation":""}}],
"correction":{{"corrected_answer":"","natural_answer":"","professional_answer":"","learning_point":"","retry_instruction":""}},
"new_vocabulary":[{{"term":"","note":""}}],"retry_focus":[""],"previous_errors_resolved":null}}"""
        p = ai.structured(prompt, EvaluationPayload)
        errors = [e.model_dump() for e in p.errors]
        pron = scoring.pronunciation_proxy(a["stt_confidence"])
        scores = {"grammar": p.grammar_score, "vocabulary": p.vocabulary_score, "relevance": p.relevance_score,
                  "pronunciation": pron, "fluency": p.fluency_score}
        overall = scoring.overall(scores)
        decision = scoring.pass_decision(grammar=p.grammar_score, meaning_preserved=p.meaning_preserved,
                                         errors=errors, transcript=a["transcript"], grammar_min=settings.grammar_pass)
        listening = json.loads(c.execute("SELECT listening_json FROM attempts WHERE question_id=? AND attempt_number=1",
                                         (q["id"],)).fetchone()[0])
        evaluation = {
            "question_id": q["id"], "attempt_number": a["attempt_number"],
            "listening": listening,
            "speaking": {"transcript": a["transcript"], "pronunciation_score": pron,
                         "pronunciation_basis": "stt_confidence_proxy" if pron is not None else "unavailable",
                         "intelligibility": scoring.intelligibility(pron), "fluency": p.fluency_score},
            "scores": scores, "overall_score": overall, "errors": errors,
            "pass_conditions": decision["conditions"], "retry_required": not decision["passed"],
            "retry_focus": p.retry_focus, "previous_errors_resolved": p.previous_errors_resolved,
            "meaning_preserved": p.meaning_preserved,
        }
        correction = {**p.correction.model_dump(), "original_answer": a["written_text"],
                      "pass_conditions": decision["conditions"]}
        passed = decision["passed"]
        c.execute("UPDATE attempts SET evaluation_json=?, correction_json=?, overall_score=?, passed=? WHERE id=?",
                  (json.dumps(evaluation), json.dumps(correction), overall, int(passed), aid))
        for e in errors:
            c.execute("INSERT INTO mistakes(attempt_id,category,severity,original,correction,explanation) VALUES (?,?,?,?,?,?)",
                      (aid, e["category"], e["severity"], e["original"], e["correction"], e["explanation"]))
        for v in p.new_vocabulary:
            c.execute("INSERT INTO vocabulary(attempt_id,term,note) VALUES (?,?,?)", (aid, v.term, v.note))
        srs.add_from_evaluation(c, errors, p.new_vocabulary, date.today())
        if passed:
            c.execute("UPDATE questions SET status='passed' WHERE id=?", (q["id"],))
        elif a["attempt_number"] >= settings.max_attempts:
            c.execute("UPDATE questions SET status='weak' WHERE id=?", (q["id"],))  # queued for later review
        return attempt_view(get_attempt(c, aid))

    @app.post("/api/questions/{qid}/retry")
    def retry(qid: int, c=Depends(db)):
        q = get_question(c, qid)
        a = latest_attempt(c, qid)
        if not a or not a["evaluation_json"]:
            raise err(409, "task_order", "Evaluate the current attempt first.")
        if q["status"] != "pending":
            raise err(409, "closed", "This question is already closed.")
        if a["attempt_number"] >= settings.max_attempts:
            raise err(409, "max_attempts", "Maximum attempts reached.")
        c.execute("INSERT INTO attempts(question_id,attempt_number,listening_typed,listening_json) "
                  "SELECT question_id,?,listening_typed,listening_json FROM attempts WHERE id=?",
                  (a["attempt_number"] + 1, a["id"]))
        return question_view(c, q)

    # --------------------------------------------------------- notebooks
    @app.get("/api/mistakes")
    def mistakes(c=Depends(db)):
        groups = c.execute("""SELECT category, COUNT(*) frequency,
            SUM(severity='critical') critical, MAX(created_at) last_seen FROM mistakes GROUP BY category ORDER BY frequency DESC""").fetchall()
        out = []
        for g in groups:
            ex = c.execute("SELECT original, correction, explanation, severity FROM mistakes WHERE category=? ORDER BY id DESC LIMIT 3", (g["category"],)).fetchall()
            recent = c.execute("SELECT COUNT(*) FROM mistakes WHERE category=? AND date(created_at) >= date('now','-14 days')", (g["category"],)).fetchone()[0]
            prior = c.execute("SELECT COUNT(*) FROM mistakes WHERE category=? AND date(created_at) < date('now','-14 days') AND date(created_at) >= date('now','-28 days')", (g["category"],)).fetchone()[0]
            status = "weak" if recent >= 3 and recent >= prior else "improving" if prior > recent else "watch"
            out.append({**dict(g), "status": status, "examples": [dict(e) for e in ex]})
        return {"groups": out}

    @app.get("/api/progress")
    def progress(c=Depends(db)):
        t = c.execute("SELECT COUNT(*) n FROM sessions WHERE status='finished'").fetchone()["n"]
        days = c.execute("SELECT DISTINCT date(created_at) d FROM attempts ORDER BY d DESC").fetchall()
        row = c.execute("""SELECT AVG(json_extract(listening_json,'$.score')) l, AVG(overall_score) o,
                           AVG(json_extract(evaluation_json,'$.scores.grammar')) g, COUNT(*) n,
                           AVG(attempt_number) r FROM attempts WHERE listening_json IS NOT NULL""").fetchone()
        ev = c.execute("SELECT COUNT(*) n FROM attempts WHERE evaluation_json IS NOT NULL").fetchone()["n"]
        r = lambda v: None if v is None else round(v)
        return {"finished_sessions": t, "practice_days": len(days), "evaluated_attempts": ev,
                "avg_listening": r(row["l"]), "avg_overall": r(row["o"]), "avg_grammar": r(row["g"]),
                "avg_attempt_number": None if row["r"] is None else round(row["r"], 2),
                "total_mistakes": c.execute("SELECT COUNT(*) FROM mistakes").fetchone()[0],
                "note": "Internal progress indicators only; not a CEFR assessment."}

    phase2.register(app, settings, ai, db, err, session_view, insert_questions, kb)
    library.register(app, settings, kb, err)
    settings_api.register(app, settings, ai, err)

    if FRONTEND.exists():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
    return app


def app_factory() -> FastAPI:  # uvicorn --factory backend.app.main:app_factory
    return create_app()
