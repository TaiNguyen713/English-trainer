"""Pydantic contracts for every AI-produced JSON payload (spec section 8)."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

Severity = Literal["critical", "major", "minor", "naturalness"]


class ScenarioQuestion(BaseModel):
    id: str
    question: str = Field(min_length=8)
    expected_concepts: list[str] = []
    grammar_targets: list[str] = []


class Scenario(BaseModel):
    scenario_id: str
    category: Literal["technical", "business", "daily"]
    level: str = "B1-B2"
    role: str
    learner_role: str
    topic: str
    context: str
    objectives: list[str] = []
    questions: list[ScenarioQuestion] = Field(min_length=1, max_length=12)


class ErrorItem(BaseModel):
    original: str
    correction: str
    category: str = "grammar"
    severity: Severity
    explanation: str

    @field_validator("severity", mode="before")
    @classmethod
    def _lower(cls, v):
        return str(v).strip().lower()


class VocabItem(BaseModel):
    term: str
    note: str = ""


class CorrectionPayload(BaseModel):
    corrected_answer: str
    natural_answer: str
    professional_answer: str
    learning_point: str
    retry_instruction: str = "Rewrite your answer, then record it again."


class EvaluationPayload(BaseModel):
    grammar_score: int = Field(ge=0, le=100)
    vocabulary_score: int = Field(ge=0, le=100)
    relevance_score: int = Field(ge=0, le=100)
    fluency_score: int = Field(ge=0, le=100)
    meaning_preserved: bool
    errors: list[ErrorItem] = []
    correction: CorrectionPayload
    new_vocabulary: list[VocabItem] = []
    retry_focus: list[str] = []
    previous_errors_resolved: Optional[bool] = None


class ListeningIn(BaseModel):
    typed: str


class WrittenIn(BaseModel):
    text: str


class SessionIn(BaseModel):
    category: Literal["technical", "business", "daily"] = "technical"
    generate: bool = False
