"""Windows/desktop launcher: starts the app on this computer and opens it in the browser.
Everything stays local (127.0.0.1). Settings and data live in %LOCALAPPDATA%\\EnglishDailyTrainer."""
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

from backend.app.paths import user_data_dir

ENV_TEMPLATE = """# English Daily Trainer settings. Save this file, then close and reopen the app.
# Your OpenAI API key (speech, evaluation, AI features). Easiest: paste it on the app's Settings page.
# It stays on this computer only. Never share or upload this file.
OPENAI_API_KEY=
# Optional: a password if you will open the app from other devices.
APP_PASSWORD=
LLM_MODEL=gpt-4.1-mini
STT_MODEL=whisper-1
TTS_MODEL=gpt-4o-mini-tts
RETAIN_AUDIO=true
"""


def port_free(p: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", p)) != 0


def already_running(p: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{p}/api/auth/me", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def main() -> int:
    home = user_data_dir()
    home.mkdir(parents=True, exist_ok=True)
    env = home / ".env"
    if not env.exists():
        env.write_text(ENV_TEMPLATE, encoding="utf-8")
    port = 8000
    if not port_free(port):
        if already_running(port):
            print("English Daily Trainer is already running; opening it.")
            webbrowser.open(f"http://localhost:{port}/")
            return 0
        port = next(p for p in range(8001, 8100) if port_free(p))

    from backend.app.config import Settings
    from backend.app.main import create_app
    import uvicorn

    settings = Settings.from_env()
    print("=" * 60)
    print(" English Daily Trainer")
    print(f" Open:      http://localhost:{port}/")
    print(f" Settings:  {env}")
    print(f" Data:      {settings.data_dir}")
    if not settings.openai_api_key:
        print(" NOTE: no API key yet. Open the Settings page in the app and paste your key.")
        print("       Until then lessons open but speech and AI evaluation stay unavailable.")
    print(" Close this window to stop the app.")
    print("=" * 60)
    threading.Thread(target=lambda: (time.sleep(1.5), webbrowser.open(f"http://localhost:{port}/")), daemon=True).start()
    uvicorn.run(create_app(settings), host="127.0.0.1", port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # keep the console open so the error can be read
        print(f"\nThe app could not start: {type(e).__name__}: {e}")
        input("Press Enter to close…")
        sys.exit(1)
