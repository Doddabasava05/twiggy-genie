from __future__ import annotations

import httpx
from functools import lru_cache
from app.services.evaluation_limits import EvaluationLimiter, PromptTooLarge, QuotaPaused
from app.core.config import get_settings


class GeminiError(RuntimeError):
    pass


class GeminiRateLimit(GeminiError):
    pass


@lru_cache(maxsize=1)
def evaluation_limiter():
    cfg = get_settings()
    return EvaluationLimiter(cfg.evaluation_rpm, cfg.evaluation_tpm, cfg.evaluation_max_retries)


class GeminiClient:
    """Small async Gemini generateContent client; credentials stay server-side."""
    def __init__(self, *, api_key: str | None = None, model: str | None = None, timeout: float | None = None, transport=None):
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model = model or settings.gemini_model
        self.timeout = timeout or settings.gemini_timeout_seconds
        self.transport = transport
        self.limiter = evaluation_limiter() if settings.isolated_evaluation_database and transport is None else None
        self.metrics = {"requests": 0, "retries": 0, "rate_limits": 0, "wait_seconds": 0.0}

    async def generate(self, contents: list[dict], tools: list[dict], system_instruction: str) -> dict:
        if not self.api_key:
            raise GeminiError("Genie is not configured. Set GEMINI_API_KEY on the server.")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                body = {"systemInstruction": {"parts": [{"text": system_instruction}]}, "contents": contents,
                        "tools": tools, "generationConfig": {"temperature": 0.2}}

                async def post():
                    return await client.post(url, headers={"x-goog-api-key": self.api_key}, json=body)

                response = await self.limiter.send(post, body, self.metrics) if self.limiter else await post()
            if response.status_code == 429:
                raise GeminiRateLimit("Genie is busy due to a rate limit. Please try again shortly.")
            if response.status_code >= 400:
                raise GeminiError(f"Genie provider returned HTTP {response.status_code}.")
            return response.json()
        except QuotaPaused as exc:
            self.metrics["cooldown_seconds"] = 181
            raise GeminiRateLimit("Provider cooldown in progress.") from exc
        except PromptTooLarge as exc:
            raise GeminiError("Prompt exceeds the configured evaluation input token limit.") from exc
        except httpx.TimeoutException as exc:
            raise GeminiError("Genie timed out. Please try again.") from exc
        except httpx.HTTPError as exc:
            raise GeminiError("Genie is temporarily unavailable.") from exc
