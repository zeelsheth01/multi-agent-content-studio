"""Tests ensuring deprecated Gemini/Imagen/Embedding model IDs are never used as defaults."""

from __future__ import annotations

from pathlib import Path

from studio.config import (
    BASE_DIR,
    DEFAULT_MODEL_PRICING_PER_1M_TOKENS,
    DEPRECATED_MODELS,
    StudioSettings,
)


def test_no_deprecated_models_in_settings_defaults_or_pricing(monkeypatch) -> None:
    for env_key in ("GEMINI_MODEL", "GEMINI_PRO_MODEL", "REVIEWER_MODEL", "GEMINI_EMBED_MODEL", "GEMINI_IMAGE_MODEL"):
        monkeypatch.delenv(env_key, raising=False)

    settings = StudioSettings()
    active_defaults = {
        settings.gemini_model,
        settings.gemini_pro_model,
        settings.reviewer_model,
        settings.gemini_embed_model,
        settings.gemini_image_model,
    }
    assert active_defaults.isdisjoint(DEPRECATED_MODELS)
    assert set(DEFAULT_MODEL_PRICING_PER_1M_TOKENS.keys()).isdisjoint(DEPRECATED_MODELS)
    assert settings.enable_image_generation is False


def test_no_deprecated_models_in_env_example_or_ui_or_docs() -> None:
    files_to_check = [
        BASE_DIR / ".env.example",
        BASE_DIR / "studio" / "ui" / "pages_secondary.py",
        BASE_DIR / "studio" / "llm" / "client.py",
    ]
    for path in files_to_check:
        text = Path(path).read_text(encoding="utf-8")
        for deprecated in DEPRECATED_MODELS:
            assert deprecated not in text, f"Found deprecated model '{deprecated}' in {path}"
