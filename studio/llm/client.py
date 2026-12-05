"""Google Gemini API client with structured JSON outputs, Search grounding, Embeddings, and Demo fallback."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from studio.config import StudioSettings
from studio.llm.demo_responses import build_demo_response

T = TypeVar("T", bound=BaseModel)


class StudioLLMClient:
    """Unified LLM wrapper targeting Google Gemini (`google-genai`) with Demo Mode fallback."""

    def __init__(self, settings: StudioSettings) -> None:
        self.settings = settings
        self._client = None
        if not settings.use_demo_mode():
            from google import genai  # type: ignore

            self._client = genai.Client(api_key=settings.gemini_api_key)

    @property
    def is_demo(self) -> bool:
        """Return True if operating in offline demo mode."""
        return self._client is None

    def generate_structured(
        self,
        *,
        role: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        use_search: bool = False,
        use_pro: bool = False,
    ) -> tuple[T, int]:
        """Generate a validated Pydantic model and return `(result, tokens_used)`."""
        if self._client is None:
            raw_dict = build_demo_response(role, user_prompt)
            return response_model.model_validate(raw_dict), 850

        from google.genai import types  # type: ignore

        model_name = self.settings.gemini_pro_model if use_pro else self.settings.gemini_model

        config_kwargs: dict = {
            "system_instruction": system_prompt,
            "response_mime_type": "application/json",
            "response_schema": response_model,
            "temperature": 0.4,
        }
        if use_search and self.settings.enable_web_search:
            # Note: Gemini allows Google Search grounding with structured text/JSON or tool pass
            config_kwargs["tools"] = [{"google_search": {}}]

        try:
            response = self._client.models.generate_content(
                model=model_name,
                contents=user_prompt,
                config=types.GenerateContentConfig(**config_kwargs),
            )
        except Exception:
            # Fallback without tools if a model/endpoint restricts search + response_schema combo
            config_kwargs.pop("tools", None)
            response = self._client.models.generate_content(
                model=model_name,
                contents=user_prompt,
                config=types.GenerateContentConfig(**config_kwargs),
            )

        tokens_used = 0
        if getattr(response, "usage_metadata", None) is not None:
            tokens_used = int(getattr(response.usage_metadata, "total_token_count", 0) or 0)
        if tokens_used == 0:
            tokens_used = max(400, len(user_prompt) // 4 + len(response.text or "") // 4)

        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, response_model):
            return parsed, tokens_used

        raw_text = (response.text or "").strip()
        if raw_text.startswith("```"):
            raw_text = raw_text.strip("`")
            if raw_text.startswith("json"):
                raw_text = raw_text[4:].strip()
        data = json.loads(raw_text)
        return response_model.model_validate(data), tokens_used

    def embed_texts(self, texts: list[str]) -> list[list[float]] | None:
        """Compute Gemini text embeddings, or return None in demo mode."""
        if self._client is None or not texts:
            return None
        try:
            result = self._client.models.embed_content(
                model=self.settings.gemini_embed_model,
                contents=texts,
            )
            embeddings = [list(e.values) for e in (result.embeddings or [])]
            return embeddings if len(embeddings) == len(texts) else None
        except Exception:
            return None

    def generate_image(self, prompt: str, output_path: Path) -> str:
        """Generate an image via Gemini Imagen when enabled; returns saved file path or ''."""
        if self._client is None or not self.settings.enable_image_generation:
            return ""
        try:
            result = self._client.models.generate_images(
                model="imagen-3.0-generate-002",
                prompt=prompt,
                config={"number_of_images": 1},
            )
            if result.generated_images:
                img = result.generated_images[0].image
                output_path.parent.mkdir(parents=True, exist_ok=True)
                img.save(str(output_path))
                return str(output_path)
        except Exception:
            return ""
        return ""
