"""Check Gemini Developer API access and list models that support generateContent.

Reads SAHAA_GEMINI_API_KEY (and optionally SAHAA_GEMINI_MODEL) from the
environment or backend/.env. Never prints the key. Makes one or two small API
calls; run it only when you intend to use the configured key.

Usage (from the repository root):
    backend/.venv/Scripts/python.exe backend/scripts/check_gemini.py [--try-model]
"""

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.core.config import Settings  # noqa: E402
from backend.app.services.ai_provider import AIProviderError, ChatMessage, build_ai_provider  # noqa: E402


def main() -> int:
    settings = Settings(_env_file=Path(__file__).resolve().parents[1] / ".env")
    if settings.gemini_api_key is None:
        print("SAHAA_GEMINI_API_KEY is not set.")
        return 1
    response = httpx.get(
        f"{settings.gemini_api_base.rstrip('/')}/models",
        headers={"x-goog-api-key": settings.gemini_api_key.get_secret_value()},
        params={"pageSize": 200},
        timeout=20,
    )
    print(f"GET /models -> HTTP {response.status_code}")
    if response.status_code != 200:
        return 1
    names = sorted(
        m["name"].removeprefix("models/")
        for m in response.json().get("models", [])
        if "generateContent" in m.get("supportedGenerationMethods", [])
    )
    print("Models supporting generateContent:")
    for name in names:
        print(f"  {name}")
    model = settings.gemini_model
    print(f"Configured SAHAA_GEMINI_MODEL: {model or '(not set)'}"
          + ("" if not model else "  [available]" if model in names else "  [NOT in list]"))

    if "--try-model" in sys.argv and model:
        provider = build_ai_provider(settings.model_copy(update={"ai_provider": "gemini"}))
        try:
            reply = provider.generate(
                "Reply in one short Tamil sentence.", [ChatMessage("user", "வணக்கம்")]
            )
            print(f"Test reply ({len(reply)} chars): {reply}")
        except AIProviderError as exc:
            print(f"Test call failed: {exc.code}: {exc.message}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
