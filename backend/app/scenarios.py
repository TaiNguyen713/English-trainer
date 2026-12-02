"""Scenario Generator: AI-generated (validated) or bundled, always N questions."""
from .ai import AIService
from .schemas import Scenario
from .seed import BUNDLED


# (query, library category) used to ground AI-generated scenarios in the learner's own books
GROUND = {"technical": ("diagnostic test failure validation communication ECU software", "technical"),
          "business": ("meeting deadline negotiation report stakeholder planning", "business"),
          "daily": ("shopping travel family everyday conversation", None)}


def generate_scenario(ai: AIService, category: str, n: int, level: str, weak: list[str], refs: list[dict] = ()) -> dict:
    ground = ""
    if refs:
        ground = ("\nReference excerpts from the learner's own study books. Use them only for topic ideas, vocabulary and phrasing; "
                  "do NOT copy their sentences and do NOT claim anything they do not say:\n" +
                  "\n".join(f"- [{r['citation']}] {r['snippet']}" for r in refs))
    prompt = f"""Create a {category} English speaking-practice scenario as a realistic meeting/conversation.
Difficulty level: {level} (CEFR). Learner role is an automotive application engineer for technical/business.
The AI persona must react like a real participant: opening, asking for results, challenging, asking for evidence, agreeing next actions.
{ground}
Write exactly {n} spoken questions (one or two sentences each, natural spoken English).
{('Weave in practice for these recurring learner error areas: ' + ', '.join(weak)) if weak else ''}
Return JSON exactly like: {{"scenario_id":"string","category":"{category}","level":"{level}","role":"string","learner_role":"string","topic":"string","context":"string","objectives":["string"],"questions":[{{"id":"Q001","question":"string","expected_concepts":["string"],"grammar_targets":["string"]}}]}}"""
    sc = ai.structured(prompt, Scenario).model_dump()
    sc["questions"] = sc["questions"][:n]
    if refs:
        sc["grounded_on"] = [r["citation"] for r in refs]   # provenance: which of your books informed this scenario
    return sc


def bundled_scenario(category: str, n: int, offset: int = 0) -> dict:
    """Authored content, rotated by `offset` so repeat lessons start at different questions."""
    base = BUNDLED[category]
    qs = base["questions"]
    n = min(n, len(qs))
    rotated = [qs[(offset + i) % len(qs)] for i in range(n)]
    return {**base, "questions": rotated}
