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
                "reason": None if ok else "No API key yet. Add one in Settings."}

    def set_key(self, key: str) -> None:
        """Hot-swap the key (kept only in memory and in the local .env)."""
        self.s.openai_api_key = key
        self._client = None

    @staticmethod
    def verify_key(key: str) -> tuple[str, str]:
        """('valid'|'invalid'|'unverified', detail). A cheap authenticated call; never logs the key."""
        try:
            from openai import AuthenticationError, OpenAI
            OpenAI(api_key=key, timeout=15).models.list()
            return "valid", ""
        except AuthenticationError:
            return "invalid", "OpenAI rejected this key."
        except Exception as e:
            return "unverified", f"Could not reach OpenAI to check it ({type(e).__name__})."

    def _c(self):
        if not self.available:
            raise AIUnavailable("No API key configured. Add one in Settings.")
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

    # ---- embeddings ---------------------------------------------------------
    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        try:
            for i in range(0, len(texts), 64):
                r = self._c().embeddings.create(model=self.s.embed_model, input=texts[i:i + 64])
                out += [d.embedding for d in r.data]
            return out
        except AIUnavailable:
            raise
        except Exception as e:
            raise AIUnavailable(f"Embedding request failed: {type(e).__name__}: {e}") from e

    # ---- OpenAI vector store (File Search) -----------------------------------
    def vs_create(self, name: str) -> str:
        try:
            return self._c().vector_stores.create(name=name).id
        except AIUnavailable:
            raise
        except Exception as e:
            raise AIUnavailable(f"Vector store creation failed: {type(e).__name__}: {e}") from e

    def vs_add(self, vs_id: str, filename: str, data: bytes, attributes: dict) -> str:
        c = self._c()
        try:
            f = c.files.create(file=(filename, data), purpose="assistants")
            vf = c.vector_stores.files.create_and_poll(vector_store_id=vs_id, file_id=f.id, attributes=attributes)
            if getattr(vf, "status", "completed") != "completed":
                raise RuntimeError(f"indexing status: {vf.status}")
            return f.id
        except Exception as e:
            raise AIUnavailable(f"Vector store upload failed: {type(e).__name__}: {e}") from e

    def vs_search(self, vs_id: str, query: str, k: int, filters: Optional[dict] = None) -> list[dict]:
        try:
            kwargs = {"vector_store_id": vs_id, "query": query, "max_num_results": k}
            if filters:
                kwargs["filters"] = filters
            r = self._c().vector_stores.search(**kwargs)
            out = []
            for it in r.data:
                text = "\n".join(getattr(p, "text", "") for p in (it.content or []))
                out.append({"file_id": it.file_id, "filename": it.filename, "score": float(it.score or 0),
                            "attributes": dict(it.attributes or {}), "text": text})
            return out
        except AIUnavailable:
            raise
        except Exception as e:
            raise AIUnavailable(f"Vector store search failed: {type(e).__name__}: {e}") from e

    def vs_delete_file(self, vs_id: str, file_id: str) -> None:
        try:
            self._c().vector_stores.files.delete(file_id, vector_store_id=vs_id)
            self._c().files.delete(file_id)
        except Exception as e:
            log.warning("vector store delete failed: %s", e)
