import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .paths import FROZEN, bundle_root, user_data_dir


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass
class Settings:
    openai_api_key: str = ""
    llm_model: str = "gpt-4.1-mini"
    stt_model: str = "whisper-1"
    tts_model: str = "gpt-4o-mini-tts"
    tts_voice: str = "alloy"
    retain_audio: bool = True
    max_attempts: int = 3
    data_dir: Path = Path("./data")
    grammar_pass: int = 80
    embed_model: str = "text-embedding-3-small"
    kb_provider: str = "both"        # local | openai | both
    max_upload_mb: int = 200
    app_password: str = ""          # empty = no login (localhost only!)
    require_auth: bool = False       # web deployments: refuse to start without APP_PASSWORD
    env_file: Optional[Path] = None  # where the API key is stored (always local, git-ignored)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "trainer.sqlite3"

    @property
    def env_path(self) -> Path:
        return self.env_file or (self.data_dir / ".env")

    @property
    def library_dir(self) -> Path:
        return self.data_dir / "library"

    @property
    def inbox_dir(self) -> Path:
        return self.library_dir / "inbox"

    @property
    def audio_dir(self) -> Path:
        return self.data_dir / "audio"

    @classmethod
    def from_env(cls) -> "Settings":
        env_file = Path(os.environ.get("ENV_FILE") or (user_data_dir() if FROZEN else bundle_root()) / ".env")
        _load_dotenv(env_file)
        e = os.environ.get
        return cls(
            openai_api_key=e("OPENAI_API_KEY", ""),
            llm_model=e("LLM_MODEL", "gpt-4.1-mini"),
            stt_model=e("STT_MODEL", "whisper-1"),
            tts_model=e("TTS_MODEL", "gpt-4o-mini-tts"),
            tts_voice=e("TTS_VOICE", "alloy"),
            retain_audio=e("RETAIN_AUDIO", "true").lower() == "true",
            max_attempts=int(e("MAX_ATTEMPTS", "3")),
            data_dir=Path(e("DATA_DIR", str(user_data_dir() / "data") if FROZEN else "./data")),
            embed_model=e("EMBED_MODEL", "text-embedding-3-small"),
            kb_provider=e("KB_PROVIDER", "both").lower(),
            max_upload_mb=int(e("MAX_UPLOAD_MB", "200")),
            app_password=e("APP_PASSWORD", ""),
            require_auth=e("REQUIRE_AUTH", "false").lower() == "true",
            env_file=env_file,
        )
