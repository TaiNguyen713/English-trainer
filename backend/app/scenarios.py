"""Scenario Generator: AI-generated (validated) or bundled, always N questions."""
from .ai import AIService
from .schemas import Scenario
from .seed import BUNDLED


def generate_scenario(ai: AIService, category: str, n: int, level: str, weak: list[str]) -> dict:
    prompt = f"""Create a {category} English speaking-practice scenario as a realistic meeting/conversation.
Difficulty level: {level} (CEFR). Learner role is an automotive application engineer for technical/business.
The AI persona must react like a real participant: opening, asking for results, challenging, asking for evidence, agreeing next actions.
Write exactly {n} spoken questions (one or two sentences each, natural spoken English).
{('Weave in practice for these recurring learner error areas: ' + ', '.join(weak)) if weak else ''}
Return JSON exactly like: {{"scenario_id":"string","category":"{category}","level":"{level}","role":"string","learner_role":"string","topic":"string","context":"string","objectives":["string"],"questions":[{{"id":"Q001","question":"string","expected_concepts":["string"],"grammar_targets":["string"]}}]}}"""
    sc = ai.structured(prompt, Scenario).model_dump()
    sc["questions"] = sc["questions"][:n]
    return sc


def bundled_scenario(category: str, n: int, offset: int = 0) -> dict:
    """Authored content, rotated by `offset` so repeat lessons start at different questions."""
    base = BUNDLED[category]
    qs = base["questions"]
    n = min(n, len(qs))
    rotated = [qs[(offset + i) % len(qs)] for i in range(n)]
    return {**base, "questions": rotated}
