import json
import pytest
from fastapi.testclient import TestClient

from backend.app.ai import AIInvalidOutput, AIService, AIUnavailable
from backend.app.config import Settings
from backend.app.main import create_app


class FakeAI(AIService):
    """TEST-ONLY double. The production app never uses this."""
    def __init__(self, settings, up=True):
        super().__init__(settings)
        self.up, self.eval_payload, self.transcript, self.conf, self.bad_json = up, None, "The ECU did not respond.", -0.2, False
        self.calls = 0

    @property
    def available(self):
        return self.up

    def structured(self, prompt, model_cls, retries=2):
        self.calls += 1
        if not self.up:
            raise AIUnavailable("down")
        if self.bad_json:
            raise AIInvalidOutput("bad")
        return model_cls.model_validate(self.eval_payload)

    def tts(self, text):
        if not self.up:
            raise AIUnavailable("down")
        return b"ID3fake-mp3"

    def transcribe(self, audio, filename):
        if not self.up:
            raise AIUnavailable("Transcription failed: down")
        return self.transcript, self.conf


GOOD = {"grammar_score": 92, "vocabulary_score": 85, "relevance_score": 90, "fluency_score": 80, "meaning_preserved": True,
        "errors": [{"original": "ECU not response", "correction": "the ECU did not respond", "category": "verb_tense", "severity": "minor", "explanation": "did not + base verb"}],
        "correction": {"corrected_answer": "The ECU did not respond.", "natural_answer": "The ECU failed to respond.",
                       "professional_answer": "The ECU did not return a response.", "learning_point": "Past simple negative", "retry_instruction": "Rewrite."},
        "new_vocabulary": [{"term": "fail to respond", "note": "collocation"}], "retry_focus": []}
BAD = {**GOOD, "grammar_score": 55, "errors": [{**GOOD["errors"][0], "severity": "major"}]}


@pytest.fixture
def env(tmp_path):
    s = Settings(data_dir=tmp_path, openai_api_key="x")
    ai = FakeAI(s)
    ai.eval_payload = GOOD
    client = TestClient(create_app(s, ai))
    return client, ai, s


def start(client, category="technical"):
    return client.post("/api/sessions", json={"category": category}).json()


def listen(client, q, typed=None):
    typed = typed or "Could you explain why the test failed during the second validation cycle?"
    return client.post(f"/api/questions/{q['id']}/listening", json={"typed": typed})


def audio(client, aid, data=b"RIFFxxxxwebm"):
    return client.post(f"/api/attempts/{aid}/audio", files={"audio": ("a.webm", data, "audio/webm")})
