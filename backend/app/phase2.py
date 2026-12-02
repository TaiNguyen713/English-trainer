"""Phase 2 routes: daily lessons from the curriculum, Grammar Day, spaced repetition,
mastery, weekly review. Registered from main.create_app."""
import json
from datetime import date, timedelta
from typing import Optional

from fastapi import Depends, Query
from pydantic import BaseModel

from . import curriculum, srs
from .grammar_bank import TOPICS
from .scenarios import GROUND, bundled_scenario, generate_scenario

STAGES = ["review", "lesson", "exercises", "speaking", "test", "done"]


class LessonIn(BaseModel):
    generate: bool = False


class AnswerIn(BaseModel):
    answer: str


def parse_day(s: Optional[str]) -> date:
    return date.fromisoformat(s) if s else date.today()


# ------------------------------------------------------------------ views
def _items(c, sid, phase, items, reveal_all=False):
    res = {r["idx"]: r for r in c.execute("SELECT * FROM grammar_results WHERE session_id=? AND phase=?", (sid, phase))}
    out = []
    for i, it in enumerate(items):
        r = res.get(i)
        done = bool(r and (r["correct"] or r["revealed"]))
        d = {"idx": i, "type": it["type"], "prompt": it["prompt"], "tries": r["tries"] if r else 0,
             "correct": bool(r and r["correct"]), "revealed": bool(r and r["revealed"]), "last_answer": r["last_answer"] if r else None}
        if done:
            d["expected"] = it["answers"][0]
            d["explanation"] = it["explanation"]
        out.append(d)
    return out


def grammar_block(c, s) -> Optional[dict]:
    if s["lesson_type"] != "grammar" or not s["plan_json"]:
        return None
    plan = json.loads(s["plan_json"])
    t = TOPICS[plan["grammar_topic"]]
    weak = c.execute("""SELECT category, COUNT(*) n FROM mistakes GROUP BY category ORDER BY n DESC LIMIT 3""").fetchall()
    examples = [dict(r) for r in c.execute(
        "SELECT original, correction, explanation FROM mistakes ORDER BY id DESC LIMIT 4")]
    return {"topic": plan["grammar_topic"], "title": t["title"], "rule": t["rule"], "examples": t["examples"],
            "guided": _items(c, s["id"], "guided", t["guided"]), "test": _items(c, s["id"], "test", t["test"]),
            "references": plan.get("references", []),
            "old_mistakes": {"top_categories": [dict(r) for r in weak], "recent": examples}}


def extras(c, s) -> dict:
    out = {"lesson_type": s["lesson_type"], "lesson_date": s["lesson_date"], "stage": s["stage"]}
    plan = json.loads(s["plan_json"]) if s["plan_json"] else None
    if plan:
        out["plan"] = {k: plan[k] for k in ("label", "weekday", "level", "quota", "grammar_title") if k in plan}
    g = grammar_block(c, s)
    if g:
        out["grammar"] = g
    if s["lesson_type"] == "review":
        out["weekly"] = weekly_summary(c, parse_day(s["lesson_date"]))
    return out


def weekly_summary(c, today: date) -> dict:
    a, b = (today - timedelta(days=6)).isoformat(), (today - timedelta(days=13)).isoformat()
    q = lambda lo, hi: c.execute(
        "SELECT category, COUNT(*) n FROM mistakes WHERE date(created_at)>=? AND date(created_at)<? GROUP BY category",
        (lo, hi)).fetchall()
    cur = {r["category"]: r["n"] for r in q(a, (today + timedelta(days=1)).isoformat())}
    prev = {r["category"]: r["n"] for r in q(b, a)}
    trend = [{"category": k, "this_week": cur.get(k, 0), "last_week": prev.get(k, 0)}
             for k in sorted(set(cur) | set(prev), key=lambda k: -cur.get(k, 0))]
    sess = c.execute("SELECT COUNT(*) FROM sessions WHERE status='finished' AND date(created_at)>=?", (a,)).fetchone()[0]
    qs = c.execute("""SELECT SUM(q.status='passed') p, SUM(q.status='weak') w FROM questions q JOIN sessions s ON s.id=q.session_id
                      WHERE date(s.created_at)>=?""", (a,)).fetchone()
    due = c.execute("SELECT COUNT(*) FROM review_items WHERE due_at<=?", (today.isoformat(),)).fetchone()[0]
    return {"sessions_finished": sess, "questions_passed": qs["p"] or 0, "questions_weak": qs["w"] or 0,
            "mistake_trend": trend, "cards_due": due}


# --------------------------------------------------------- session finish
def on_finish(c, s) -> None:
    today = parse_day(s["lesson_date"]) if s["lesson_date"] else date.today()
    if s["lesson_type"] == "grammar" and s["plan_json"]:
        plan = json.loads(s["plan_json"])
        topic = plan["grammar_topic"]
        rows = c.execute("SELECT tries, correct FROM grammar_results WHERE session_id=?", (s["id"],)).fetchall()
        n_items = len(TOPICS[topic]["guided"]) + len(TOPICS[topic]["test"])
        pts = sum(1.0 if (r["correct"] and r["tries"] == 1) else 0.5 if r["correct"] else 0.0 for r in rows)
        ex_acc = pts / n_items if n_items else 0
        sp = c.execute("SELECT status FROM questions WHERE session_id=?", (s["id"],)).fetchall()
        sp_rate = sum(r["status"] == "passed" for r in sp) / len(sp) if sp else ex_acc
        acc = 0.7 * ex_acc + 0.3 * sp_rate
        m = c.execute("SELECT * FROM grammar_mastery WHERE topic=?", (topic,)).fetchone()
        mastery = acc * 100 if not m else 0.6 * m["mastery"] + 0.4 * acc * 100
        reps, interval, ease = srs.next_state(m["reps"] if m else 0, m["interval_days"] if m else 0,
                                              m["ease"] if m else 2.3, acc >= 0.7)
        c.execute("""INSERT INTO grammar_mastery(topic,mastery,sessions,last_practiced,next_review,interval_days,ease,reps)
                     VALUES (?,?,1,?,?,?,?,?) ON CONFLICT(topic) DO UPDATE SET mastery=excluded.mastery, sessions=sessions+1,
                     last_practiced=excluded.last_practiced, next_review=excluded.next_review,
                     interval_days=excluded.interval_days, ease=excluded.ease, reps=excluded.reps""",
                  (topic, round(mastery, 1), today.isoformat(), (today + timedelta(days=interval)).isoformat(), interval, ease, reps))
    curriculum.adapt_difficulty(c)


# ------------------------------------------------------------------ routes
def register(app, settings, ai, db, err, session_view, insert_questions, kb=None):
    def lesson_view(c, row):
        return session_view(c, row["id"])

    @app.get("/api/curriculum/today")
    def cur_today(date_: Optional[str] = Query(None, alias="date"), c=Depends(db)):
        return curriculum.today_plan(c, parse_day(date_))

    @app.get("/api/curriculum/week")
    def cur_week(date_: Optional[str] = Query(None, alias="date"), c=Depends(db)):
        d = parse_day(date_)
        return {"profile": curriculum.get_profile(c, d), "days": curriculum.week_overview(c, d)}

    @app.post("/api/lessons/today")
    def start_today(body: LessonIn, date_: Optional[str] = Query(None, alias="date"), c=Depends(db)):
        today = parse_day(date_)
        plan = curriculum.today_plan(c, today)
        ex = c.execute("SELECT * FROM sessions WHERE lesson_date=? AND lesson_type=? ORDER BY id DESC LIMIT 1",
                       (today.isoformat(), plan["lesson_type"])).fetchone()
        if ex:  # idempotent: one lesson per day
            return lesson_view(c, ex)
        ltype = plan["lesson_type"]
        weak = [r["category"] for r in c.execute("SELECT category FROM mistakes GROUP BY category ORDER BY COUNT(*) DESC LIMIT 3")]
        qrows, source, primary = [], "bundled", None
        if ltype == "conversation":
            for cat, n in plan["quota"].items():
                if body.generate:
                    sc, source = generate_scenario(ai, cat, n, plan["level"], weak, kb.references(*GROUND[cat]) if kb else []), "ai"
                else:
                    seen = c.execute("SELECT COUNT(*) FROM questions WHERE category=?", (cat,)).fetchone()[0]
                    sc = bundled_scenario(cat, n, seen)
                primary = primary or sc
                for q in sc["questions"]:
                    qrows.append({"text": q["question"], "expected_concepts": q.get("expected_concepts", []),
                                  "grammar_targets": q.get("grammar_targets", []), "category": cat,
                                  "topic": sc["topic"], "role": sc["role"], "context": sc["context"]})
            category = list(plan["quota"])[0]
        elif ltype == "grammar":
            t = TOPICS[plan["grammar_topic"]]
            category = "grammar"
            plan["references"] = kb.references(f"{t['title']} {t['rule'][0]}", "grammar") if kb else []
            primary = {"scenario_id": "GRAM_" + plan["grammar_topic"], "category": "grammar", "level": plan["level"],
                       "role": "Grammar coach", "learner_role": "Learner", "topic": t["title"],
                       "context": "Grammar Day: learn the rule, practise it, then use it when speaking.", "objectives": t["rule"][:1], "questions": []}
            for p in t["speaking"]:
                qrows.append({"text": p, "expected_concepts": [], "grammar_targets": [t["title"]], "category": "grammar",
                              "topic": t["title"], "role": "Grammar coach", "context": "Speaking application"})
        else:
            category = "review"
            primary = {"scenario_id": "REVIEW", "category": "review", "level": plan["level"], "role": "Coach",
                       "learner_role": "Learner", "topic": "Weekly Review", "context": "Review your mistakes, vocabulary and progress.",
                       "objectives": [], "questions": []}
        cur = c.execute("""INSERT INTO sessions(category,scenario_json,scenario_source,lesson_type,lesson_date,stage,plan_json)
                           VALUES (?,?,?,?,?,?,?)""",
                        (category, json.dumps(primary), source, ltype, today.isoformat(),
                         "review" if ltype == "grammar" else None, json.dumps(plan)))
        insert_questions(c, cur.lastrowid, qrows)
        return session_view(c, cur.lastrowid)

    # ---- Grammar Day stages -------------------------------------------------
    def need_grammar(c, sid):
        s = c.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if not s or s["lesson_type"] != "grammar":
            raise err(404, "not_found", "Grammar session not found")
        return s

    @app.post("/api/sessions/{sid}/advance")
    def advance(sid: int, c=Depends(db)):
        s = need_grammar(c, sid)
        stage = s["stage"]
        g = grammar_block(c, s)
        done = lambda items: all(i["correct"] or i["revealed"] for i in items)
        if stage == "exercises" and not done(g["guided"]):
            raise err(409, "stage_incomplete", "Finish all guided exercises first.")
        if stage == "speaking":
            pend = c.execute("SELECT COUNT(*) FROM questions WHERE session_id=? AND status='pending'", (sid,)).fetchone()[0]
            if pend:
                raise err(409, "stage_incomplete", "Finish the speaking tasks first.")
        if stage == "test" and not done(g["test"]):
            raise err(409, "stage_incomplete", "Answer all test items first.")
        if stage == "done":
            raise err(409, "stage_incomplete", "Already at the last stage.")
        c.execute("UPDATE sessions SET stage=? WHERE id=?", (STAGES[STAGES.index(stage) + 1], sid))
        return session_view(c, sid)

    @app.post("/api/sessions/{sid}/grammar/{phase}/{idx}/answer")
    def grammar_answer(sid: int, phase: str, idx: int, body: AnswerIn, c=Depends(db)):
        s = need_grammar(c, sid)
        want = {"guided": "exercises", "test": "test"}.get(phase)
        if not want or s["stage"] != want:
            raise err(409, "stage", f"This item is not available in stage '{s['stage']}'.")
        t = TOPICS[json.loads(s["plan_json"])["grammar_topic"]]
        items = t[phase]
        if not 0 <= idx < len(items):
            raise err(404, "not_found", "Item not found")
        if not body.answer.strip():
            raise err(422, "empty", "Type an answer.")
        it = items[idx]
        r = c.execute("SELECT * FROM grammar_results WHERE session_id=? AND phase=? AND idx=?", (sid, phase, idx)).fetchone()
        if r and (r["correct"] or r["revealed"]):
            raise err(409, "closed", "Item already completed.")
        tries = (r["tries"] if r else 0) + 1
        ok = srs.matches(body.answer, it["answers"])
        reveal = (not ok) and tries >= 2
        c.execute("""INSERT INTO grammar_results(session_id,phase,idx,tries,correct,revealed,last_answer) VALUES (?,?,?,?,?,?,?)
                     ON CONFLICT(session_id,phase,idx) DO UPDATE SET tries=excluded.tries, correct=excluded.correct,
                     revealed=excluded.revealed, last_answer=excluded.last_answer""",
                  (sid, phase, idx, tries, int(ok), int(reveal), body.answer))
        out = {"correct": ok, "tries": tries, "revealed": reveal}
        if ok or reveal:
            out |= {"expected": it["answers"][0], "explanation": it["explanation"]}
        else:
            out["message"] = f"Not quite. Re-read the rule for “{t['title']}” and try once more."
        # mistakes made in exercises feed the Mistake Notebook and spaced repetition
        if reveal:
            c.execute("INSERT INTO review_items(kind,prompt,answer,hint,category,due_at) VALUES ('mistake',?,?,?,?,?) "
                      "ON CONFLICT(kind,prompt,answer) DO NOTHING",
                      (it["prompt"], it["answers"][0], it["explanation"], "grammar", (date.today() + timedelta(days=1)).isoformat()))
        return out

    # ---- spaced repetition ----------------------------------------------------
    @app.get("/api/reviews/due")
    def due(limit: int = 10, date_: Optional[str] = Query(None, alias="date"), c=Depends(db)):
        today = parse_day(date_)
        rows = c.execute("SELECT id, kind, prompt, hint, category FROM review_items WHERE due_at<=? ORDER BY due_at, id LIMIT ?",
                         (today.isoformat(), limit)).fetchall()
        total = c.execute("SELECT COUNT(*) FROM review_items WHERE due_at<=?", (today.isoformat(),)).fetchone()[0]
        items = []
        for r in rows:  # hide the hint (explanation) until answered
            d = dict(r); d.pop("hint")
            d["instruction"] = ("Correct this sentence" if r["kind"] == "mistake" else "Type the word or phrase that matches this meaning")
            items.append(d)
        return {"total_due": total, "items": items}

    @app.post("/api/reviews/{rid}/answer")
    def review_answer(rid: int, body: AnswerIn, date_: Optional[str] = Query(None, alias="date"), c=Depends(db)):
        if not body.answer.strip():
            raise err(422, "empty", "Type an answer.")
        res = srs.grade(c, rid, body.answer, parse_day(date_))
        if not res:
            raise err(404, "not_found", "Card not found")
        return res

    @app.get("/api/reviews/stats")
    def review_stats(date_: Optional[str] = Query(None, alias="date"), c=Depends(db)):
        today = parse_day(date_).isoformat()
        r = c.execute("SELECT COUNT(*) total, SUM(due_at<=?) due, SUM(reps>=3) learned FROM review_items", (today,)).fetchone()
        return {"total": r["total"], "due": r["due"] or 0, "learned": r["learned"] or 0}

    @app.get("/api/grammar/mastery")
    def mastery(c=Depends(db)):
        rows = {r["topic"]: r for r in c.execute("SELECT * FROM grammar_mastery")}
        return {"topics": [{"topic": k, "title": v["title"], "day": v["day"],
                            "mastery": round(rows[k]["mastery"]) if k in rows else None,
                            "next_review": rows[k]["next_review"] if k in rows else None,
                            "sessions": rows[k]["sessions"] if k in rows else 0} for k, v in TOPICS.items()]}

    @app.get("/api/profile")
    def profile(date_: Optional[str] = Query(None, alias="date"), c=Depends(db)):
        return curriculum.get_profile(c, parse_day(date_))

    @app.get("/api/review/weekly")
    def weekly(date_: Optional[str] = Query(None, alias="date"), c=Depends(db)):
        return weekly_summary(c, parse_day(date_))
