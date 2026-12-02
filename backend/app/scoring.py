"""Deterministic scoring: dictation accuracy, spoken/written similarity,
weighted overall score and pass decision. No AI involved here."""
import difflib
import re
from typing import Optional

WEIGHTS = {"grammar": 25, "vocabulary": 20, "relevance": 20, "pronunciation": 20, "fluency": 15}


def words(text: str) -> list[str]:
    text = text.lower().replace("’", "'")
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text)


def listening_result(reference: str, typed: str) -> dict:
    ref, got = words(reference), words(typed)
    sm = difflib.SequenceMatcher(a=ref, b=got, autojunk=False)
    missing, incorrect, extra = [], [], []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "delete":
            missing += ref[i1:i2]
        elif op == "insert":
            extra += got[j1:j2]
        elif op == "replace":
            incorrect += [f"{a}→{b}" for a, b in zip(ref[i1:i2], got[j1:j2])]
            missing += ref[i1 + (j2 - j1):i2]
            extra += got[j1 + (i2 - i1):j2]
    matched = sum(b.size for b in sm.get_matching_blocks())
    denom = max(len(ref), len(got), 1)
    score = round(100 * matched / denom)
    return {"score": score, "missing_words": missing, "incorrect_words": incorrect, "extra_words": extra}


def similarity(a: str, b: str) -> float:
    wa, wb = words(a), words(b)
    if not wa and not wb:
        return 1.0
    return round(difflib.SequenceMatcher(a=wa, b=wb, autojunk=False).ratio(), 3)


def pronunciation_proxy(avg_logprob: Optional[float]) -> Optional[int]:
    """STT confidence is only a *proxy* for intelligibility, not a phoneme-level
    pronunciation assessment. Returns None when no confidence is available."""
    if avg_logprob is None:
        return None
    # -0.1 -> ~95, -0.5 -> ~75, -1.0 -> ~50, <= -1.5 -> ~25
    return max(0, min(100, round(100 + 50 * avg_logprob)))


def overall(scores: dict[str, Optional[int]]) -> int:
    """Weighted average; dimensions without data are dropped and the rest renormalised."""
    used = {k: v for k, v in scores.items() if v is not None}
    total_w = sum(WEIGHTS[k] for k in used)
    return round(sum(v * WEIGHTS[k] for k, v in used.items()) / total_w) if total_w else 0


def intelligibility(pron: Optional[int]) -> str:
    if pron is None:
        return "unknown"
    return "good" if pron >= 70 else "fair" if pron >= 50 else "poor"


def pass_decision(*, grammar: int, meaning_preserved: bool, errors: list[dict],
                  transcript: str, grammar_min: int = 80) -> dict:
    critical = sum(1 for e in errors if e["severity"] == "critical")
    understandable = len(words(transcript)) >= 3
    conditions = {
        "grammar_minimum": grammar >= grammar_min,
        "meaning_preserved": bool(meaning_preserved),
        "no_critical_errors": critical == 0,
        "understandable_speech": understandable,
    }
    return {"conditions": conditions, "passed": all(conditions.values())}
