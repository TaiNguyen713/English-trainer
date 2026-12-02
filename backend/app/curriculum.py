"""Curriculum Engine: weekly template, 50/10/40 ratio balancing, error-driven grammar
topic choice, and adaptive difficulty. Deterministic — AI only fills in content."""
from datetime import date, timedelta
from typing import Optional

from .grammar_bank import THU_POOL, TOPICS, TUE_POOL

TARGET = {"technical": 0.50, "business": 0.10, "daily": 0.40}
WINDOW_DAYS = 28
CYCLE_DAYS = 30
MIN_FOR_ADJUST = 20          # questions in the window before quotas self-adjust
DIFFICULTY_LABEL = {1: "B1", 2: "B1+", 3: "B1/B2", 4: "B2-", 5: "B2"}

# weekday() -> (lesson_type, label, allowed conversation categories, base question count)
WEEK = {
    0: ("conversation", "Technical Conversation", ["technical"], 6),
    1: ("grammar", "Grammar Day", [], 0),
    2: ("conversation", "Daily Conversation", ["daily"], 4),
    3: ("grammar", "Grammar Day", [], 0),
    4: ("conversation", "Technical + Business Meeting", ["technical", "business"], 6),
    5: ("conversation", "Daily Conversation", ["daily"], 4),
    6: ("review", "Weekly Review", [], 0),
}
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def conversation_counts(c, today: date) -> dict[str, int]:
    since = (today - timedelta(days=WINDOW_DAYS)).isoformat()
    rows = c.execute(
        """SELECT COALESCE(q.category, s.category) cat, COUNT(*) n FROM questions q JOIN sessions s ON s.id=q.session_id
           WHERE s.lesson_type='conversation' AND date(s.created_at) > ? GROUP BY cat""", (since,)).fetchall()
    out = {k: 0 for k in TARGET}
    for r in rows:
        if r["cat"] in out:
            out[r["cat"]] = r["n"]
    return out


def plan_conversation(weekday: int, counts: dict[str, int]) -> dict[str, int]:
    """Question quota per category for this day, balanced against the rolling window."""
    _, _, allowed, base = WEEK[weekday]
    total = sum(counts.values())
    if len(allowed) == 1:
        cat, n = allowed[0], base
        if total >= MIN_FOR_ADJUST:
            share = counts[cat] / total
            if share > TARGET[cat] + 0.07:
                n -= 1
            elif share < TARGET[cat] - 0.07:
                n += 1
        return {cat: max(2, n)}
    # mixed day: give each question to the allowed category with the largest deficit
    quota = {k: 0 for k in allowed}
    cur = dict(counts)
    for _ in range(base):
        t = sum(cur.values()) + 1
        pick = max(allowed, key=lambda k: TARGET[k] * t - cur[k])
        quota[pick] += 1
        cur[pick] += 1
    return {k: v for k, v in quota.items() if v}


def _weakness(c, topic_id: str, today: date) -> float:
    cats = TOPICS[topic_id]["errors"]
    since = (today - timedelta(days=30)).isoformat()
    marks = ",".join("?" * len(cats))
    n = c.execute(f"SELECT COUNT(*) FROM mistakes WHERE category IN ({marks}) AND date(created_at) > ?",
                  (*cats, since)).fetchone()[0]
    m = c.execute("SELECT * FROM grammar_mastery WHERE topic=?", (topic_id,)).fetchone()
    score = 2.0 * n
    if not m:
        return score + 2.5                       # never practised
    score += (100 - m["mastery"]) / 20
    if m["next_review"] and m["next_review"] <= today.isoformat():
        score += 3                               # spaced-repetition due
    return score


def choose_grammar_topic(c, weekday: int, today: date) -> dict:
    pool = TUE_POOL if weekday == 1 else THU_POOL
    ranked = sorted(pool, key=lambda t: (-_weakness(c, t, today), pool.index(t)))
    return {"topic": ranked[0], "scores": {t: round(_weakness(c, t, today), 2) for t in pool}}


def get_profile(c, today: date) -> dict:
    p = c.execute("SELECT * FROM profile WHERE id=1").fetchone()
    if not p:
        c.execute("INSERT OR IGNORE INTO profile(id,start_date,difficulty) VALUES (1,?,2)", (today.isoformat(),))
        p = c.execute("SELECT * FROM profile WHERE id=1").fetchone()
    start = date.fromisoformat(p["start_date"])
    day_no = (today - start).days
    return {"start_date": p["start_date"], "difficulty": p["difficulty"],
            "level": DIFFICULTY_LABEL[p["difficulty"]],
            "cycle_day": (day_no % CYCLE_DAYS) + 1, "cycle_number": day_no // CYCLE_DAYS + 1}


def adapt_difficulty(c) -> dict:
    """Raise/lower difficulty from the last 10 closed questions. Moves one step at a time."""
    p = c.execute("SELECT difficulty FROM profile WHERE id=1").fetchone()
    if not p:
        return {"changed": 0}
    rows = c.execute("""SELECT q.status, json_extract(a.evaluation_json,'$.scores.grammar') g
        FROM questions q JOIN attempts a ON a.question_id=q.id AND a.attempt_number=(SELECT MAX(attempt_number) FROM attempts WHERE question_id=q.id)
        WHERE q.status IN ('passed','weak') AND a.evaluation_json IS NOT NULL ORDER BY q.id DESC LIMIT 10""").fetchall()
    d = p["difficulty"]
    if len(rows) >= 8:
        pass_rate = sum(r["status"] == "passed" for r in rows) / len(rows)
        grammar = sum(r["g"] or 0 for r in rows) / len(rows)
        if pass_rate >= 0.8 and grammar >= 88 and d < 5:
            d += 1
        elif pass_rate < 0.4 and d > 1:
            d -= 1
    if d != p["difficulty"]:
        c.execute("UPDATE profile SET difficulty=? WHERE id=1", (d,))
    return {"changed": d - p["difficulty"], "difficulty": d}


def today_plan(c, today: date) -> dict:
    wd = today.weekday()
    ltype, label, allowed, _ = WEEK[wd]
    prof = get_profile(c, today)
    plan = {"date": today.isoformat(), "weekday": DAY_NAMES[wd], "lesson_type": ltype, "label": label,
            "level": prof["level"], "difficulty": prof["difficulty"],
            "cycle_day": prof["cycle_day"], "cycle_number": prof["cycle_number"]}
    if ltype == "conversation":
        counts = conversation_counts(c, today)
        plan["quota"] = plan_conversation(wd, counts)
        plan["window_counts"] = counts
    elif ltype == "grammar":
        ch = choose_grammar_topic(c, wd, today)
        plan["grammar_topic"] = ch["topic"]
        plan["grammar_title"] = TOPICS[ch["topic"]]["title"]
        plan["topic_scores"] = ch["scores"]
    return plan


def week_overview(c, today: date) -> list[dict]:
    monday = today - timedelta(days=today.weekday())
    out = []
    for i in range(7):
        ltype, label, allowed, _ = WEEK[i]
        d = monday + timedelta(days=i)
        done = c.execute("SELECT COUNT(*) FROM sessions WHERE lesson_date=? AND status='finished'", (d.isoformat(),)).fetchone()[0]
        out.append({"date": d.isoformat(), "weekday": DAY_NAMES[i], "lesson_type": ltype, "label": label,
                    "is_today": d == today, "completed": bool(done)})
    return out
