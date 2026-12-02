"""Thin wrapper around the OpenAI API. Everything real; nothing simulated.
When no key is configured every method raises AIUnavailable and the API layer
reports that clearly instead of returning fake output."""
import json
import logging
from typing import Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

from .config import Settings

log = logging.getLogger("trainer.ai")
T = TypeVar("T", bound=BaseModel)


class AIUnavailable(Exception):
    """Integration not configured or the upstream call failed."""


class AIInvalidOutput(Exception):
    """Model output failed JSON/schema validation after retries."""


COACH_SYSTEM = """You are an experienced English teacher and professional communication coach.
The learner is B1 working toward B2 and works in automotive diagnostics/testing.
Be supportive but honest. Never call incorrect English correct. Use natural modern English.
Always answer with a single JSON object and nothing else."""


class AIService:
    def __init__(self, settings: Settings):
        self.s = settings
        self._client = None

    @property
    def available(self) -> bool:
        return bool(self.s.openai_api_key)

    def status(self) -> dict:
        ok = self.available
        return {"llm": ok, "stt": ok, "tts": ok,
                "reason": None if ok else "OPENAI_API_KEY is not set on the backend"}

    def _c(self):
        if not self.available:
            raise AIUnavailable("OPENAI_API_KEY is not configured on the backend.")
        if self._client is None:
            from openai import OpenAI
            self._client = OpenAI(api_key=self.s.openai_api_key, timeout=60)
        return self._client

    # ---- structured JSON -------------------------------------------------
    def structured(self, user_prompt: str, model_cls: Type[T], retries: int = 2) -> T:
        feedback = ""
        for attempt in range(retries + 1):
            try:
                resp = self._c().responses.create(
                    model=self.s.llm_model, instructions=COACH_SYSTEM,
                    input=user_prompt + feedback, text={"format": {"type": "json_object"}})
                raw = resp.output_text
            except AIUnavailable:
                raise
            except Exception as e:  # network, auth, rate limit...
                log.exception("LLM call failed")
                raise AIUnavailable(f"LLM request failed: {type(e).__name__}: {e}") from e
            try:
                return model_cls.model_validate(json.loads(raw))
            except (json.JSONDecodeError, ValidationError) as e:
                log.warning("Invalid AI JSON (attempt %s): %s", attempt + 1, e)
                feedback = f"\n\nYour previous output was invalid ({str(e)[:400]}). Return corrected JSON only."
        raise AIInvalidOutput("AI returned invalid JSON after retries.")

    # ---- audio -----------------------------------------------------------
    def tts(self, text: str) -> bytes:
        try:
            r = self._c().audio.speech.create(model=self.s.tts_model, voice=self.s.tts_voice, input=text)
            return r.content
        except AIUnavailable:
            raise
        except Exception as e:
            raise AIUnavailable(f"TTS failed: {type(e).__name__}: {e}") from e

    def transcribe(self, audio: bytes, filename: str) -> tuple[str, Optional[float]]:
        """Returns (text, avg_logprob or None)."""
        c = self._c()
        try:
            if self.s.stt_model == "whisper-1":
                r = c.audio.transcriptions.create(model="whisper-1", file=(filename, audio),
                                                  language="en", response_format="verbose_json")
                segs = getattr(r, "segments", None) or []
                lps = [getattr(s, "avg_logprob", None) if not isinstance(s, dict) else s.get("avg_logprob") for s in segs]
                lps = [x for x in lps if x is not None]
                return (r.text or "").strip(), (sum(lps) / len(lps) if lps else None)
            r = c.audio.transcriptions.create(model=self.s.stt_model, file=(filename, audio), language="en")
            return (r.text or "").strip(), None
        except Exception as e:
            raise AIUnavailable(f"Transcription failed: {type(e).__name__}: {e}") from e
