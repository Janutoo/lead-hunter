"""OpenAI-compatible adapter: OpenAI, OpenRouter and local Ollama (same chat API)."""

import json

import openai

from app.ai.base import AIError, AIResult

BASE_URLS = {
    "openai": None,
    "openrouter": "https://openrouter.ai/api/v1",
}


class OpenAICompatProvider:
    def __init__(self, name: str, api_key: str | None, base_url: str | None):
        self.name = name
        self.client = openai.AsyncOpenAI(
            api_key=api_key or "ollama",  # Ollama ignores the key but the SDK requires one
            base_url=base_url,
            timeout=120.0,
            max_retries=2,
        )

    async def generate(
        self,
        *,
        model: str,
        system: str,
        user: str,
        max_tokens: int,
        purpose: str,  # noqa: ARG002 – part of the AIProvider interface
        json_schema: dict | None = None,
    ) -> AIResult:
        if not model:
            raise AIError(f"Ustaw model dla dostawcy {self.name} (AI_MODEL_DRAFT / AI_MODEL_OFFER)")
        kwargs: dict = dict(
            model=model,
            max_tokens=max_tokens,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        if json_schema:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "offer", "schema": json_schema, "strict": True},
            }
        try:
            response = await self.client.chat.completions.create(**kwargs)
        except openai.AuthenticationError as e:
            raise AIError(f"Nieprawidłowy klucz API ({self.name})") from e
        except openai.RateLimitError as e:
            raise AIError(f"Limit zapytań ({self.name}) – spróbuj za chwilę") from e
        except openai.APIStatusError as e:
            raise AIError(f"Błąd API {self.name} ({e.status_code})") from e
        except openai.APIConnectionError as e:
            raise AIError(f"Brak połączenia z {self.name}") from e
        choice = response.choices[0]
        text = (choice.message.content or "").strip()
        if not text:
            raise AIError("Model nie zwrócił treści")
        if json_schema:
            try:
                json.loads(text)
            except ValueError as e:
                raise AIError("Model zwrócił niepoprawny JSON") from e
        usage = response.usage
        return AIResult(
            text=text,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            model=response.model or model,
            provider=self.name,
        )
