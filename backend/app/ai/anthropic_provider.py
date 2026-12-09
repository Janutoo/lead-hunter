"""Anthropic Claude adapter (official SDK)."""

import anthropic

from app.ai.base import AIError, AIResult

# Models that accept server-side refusal fallbacks in "default" mode on the Claude API.
_FALLBACK_MODELS = ("claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5", "claude-fable-5-1")


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str):
        self.client = anthropic.AsyncAnthropic(api_key=api_key, timeout=120.0, max_retries=2)

    async def generate(
        self,
        *,
        model: str,
        system: str,
        user: str,
        max_tokens: int,
        purpose: str,
        json_schema: dict | None = None,
    ) -> AIResult:
        output_config: dict = {"effort": "low" if purpose == "draft" else "medium"}
        if json_schema:
            output_config["format"] = {"type": "json_schema", "schema": json_schema}
        kwargs = dict(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config=output_config,
        )
        try:
            if model in _FALLBACK_MODELS:
                # On a policy decline the API re-runs the request on Anthropic's recommended
                # fallback model inside the same call (routed by refusal category).
                response = await self.client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
                )
            else:
                response = await self.client.messages.create(**kwargs)
        except anthropic.AuthenticationError as e:
            raise AIError("Nieprawidłowy klucz ANTHROPIC_API_KEY") from e
        except anthropic.NotFoundError as e:
            raise AIError(f"Model {model} jest niedostępny") from e
        except anthropic.RateLimitError as e:
            raise AIError("Limit zapytań do Claude – spróbuj za chwilę") from e
        except anthropic.APIStatusError as e:
            raise AIError(f"Błąd API Claude ({e.status_code})") from e
        except anthropic.APIConnectionError as e:
            raise AIError("Brak połączenia z API Claude") from e

        if response.stop_reason == "refusal":
            raise AIError("Model odmówił przygotowania tej treści")
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        if not text:
            raise AIError("Model nie zwrócił treści")
        if response.stop_reason == "max_tokens" and not json_schema:
            raise AIError("Odpowiedź została ucięta – spróbuj ponownie")
        return AIResult(
            text=text,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            model=response.model,
            provider=self.name,
        )
