"""Spaced repetition (simplified SM-2) and answer grading. Pure functions + SQL helpers."""
from datetime import date, timedelta
from typing import Optional

from . import scoring


def next_state(reps: int, interval: int, ease: float, ok: bool) -> tuple[int, int, float]:
    if not ok:
        return 0, 1, max(1.3, ease - 0.2)
    reps += 1
    interval = 1 if reps == 1 else 3 if reps == 2 else max(interval + 1, round(interval * ease))
    return reps, interval, min(2.8, ease + 0.05)


def norm(text: str) -> str:
    t = text.lower().replace("’", "'")
    t = t.replace("won't", "will not").replace("can't", "cannot").replace("n't", " not").replace("cannot", "can not")
    return " ".join(scoring.words(t))


def matches(answer: str, accepted: list[str]) -> bool:
    a = norm(answer)
    return bool(a) and any(a == norm(x) for x in accepted)


def fuzzy_ok(answer: str, expected: str, threshold: float = 0.85) -> bool:
    return scoring.similarity(norm(answer), norm(expected)) >= threshold


def add_item(c, kind: str, prompt: str, answer: str, hint: str, category: Optional[str], today: date) -> None:
    prompt, answer = prompt.strip(), answer.strip()
    if not prompt or not answer or norm(prompt) == norm(answer):
        return
    c.execute("INSERT OR IGNORE INTO review_items(kind,prompt,answer,hint,category,due_at) VALUES (?,?,?,?,?,?)",
              (kind, prompt, answer, hint, category, (today + timedelta(days=1)).isoformat()))


def add_from_evaluation(c, errors: list[dict], vocab: list, today: date) -> None:
    for e in errors:
        add_item(c, "mistake", e["original"], e["correction"], e["explanation"], e["category"], today)
    for v in vocab:
        if v.note.strip():
            add_item(c, "vocab", v.note, v.term, "", "vocabulary", today)


def grade(c, item_id: int, answer: str, today: date) -> dict:
    it = c.execute("SELECT * FROM review_items WHERE id=?", (item_id,)).fetchone()
    if not it:
        return {}
    ok = fuzzy_ok(answer, it["answer"]) if it["kind"] == "mistake" else matches(answer, [it["answer"]])
    reps, interval, ease = next_state(it["reps"], it["interval_days"], it["ease"], ok)
    c.execute("UPDATE review_items SET reps=?, interval_days=?, ease=?, due_at=?, lapses=lapses+? WHERE id=?",
              (reps, interval, ease, (today + timedelta(days=interval)).isoformat(), 0 if ok else 1, item_id))
    return {"correct": ok, "expected": it["answer"], "hint": it["hint"], "next_due_in_days": interval}
