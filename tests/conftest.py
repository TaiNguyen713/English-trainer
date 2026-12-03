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
        self.last_prompt = ""
        self.vs_files, self.vs_deleted, self.vs_fail = {}, [], False

    @property
    def available(self):
        return self.up

    def structured(self, prompt, model_cls, retries=2):
        self.calls += 1
        self.last_prompt = prompt
        if not self.up:
            raise AIUnavailable("down")
        if self.bad_json:
            raise AIInvalidOutput("bad")
        return model_cls.model_validate(self.eval_payload)

    def tts(self, text):
        if not self.up:
            raise AIUnavailable("down")
        return b"ID3fake-mp3"

    # ---- embeddings / vector store doubles (TEST ONLY) ----
    @staticmethod
    def _vec(t):
        import re, zlib
        v = [0.0] * 2048
        for w in re.findall(r"[a-z]+", t.lower()):
            v[zlib.crc32(w.encode()) % 2048] += 1.0   # deterministic across processes
        return v

    def embed(self, texts):
        if not self.up:
            raise AIUnavailable("down")
        return [self._vec(t) for t in texts]

    verify_result = ("valid", "")

    def verify_key(self, key):
        return self.verify_result

    def set_key(self, key):
        self.s.openai_api_key = key
        self.up = bool(key)

    def vs_create(self, name):
        if not self.up:
            raise AIUnavailable("down")
        return "vs_test"

    def vs_add(self, vs_id, filename, data, attributes):
        if not self.up or self.vs_fail:
            raise AIUnavailable("Vector store upload failed: simulated")
        fid = f"file_{len(self.vs_files) + 1}"
        self.vs_files[fid] = (filename, data.decode(), attributes)
        return fid

    def vs_search(self, vs_id, query, k, filters=None):
        if not self.up:
            raise AIUnavailable("down")
        want = set(query.lower().split())
        out = []
        for fid, (fn, text, attrs) in self.vs_files.items():
            if filters and filters.get("type") == "eq" and attrs.get(filters["key"]) != filters["value"]:
                continue
            for para in text.split("\n\n"):
                s = len(want & set(para.lower().split()))
                if s:
                    out.append({"file_id": fid, "filename": fn, "score": s / 10, "attributes": attrs, "text": para})
        return sorted(out, key=lambda r: -r["score"])[:k]

    def vs_delete_file(self, vs_id, file_id):
        self.vs_deleted.append(file_id)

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


def make_pdf(chapters, blank=False):
    """Real PDF bytes: chapters = [(title, text)], one page per chapter, with an outline."""
    from fpdf import FPDF
    pdf = FPDF()
    for title, text in chapters:
        pdf.add_page()
        pdf.set_font("Helvetica", size=12)
        if title:
            pdf.start_section(title)
        if not blank:
            pdf.multi_cell(0, 8, text)
    return bytes(pdf.output())
