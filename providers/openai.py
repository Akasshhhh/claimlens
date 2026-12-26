"""OpenAI-compatible provider adapter for direct OpenAI or OpenRouter.

The adapter deliberately returns the SDK response unchanged.  The agent owns
response normalization and strict output validation; this module only maps
transport failures to the shared provider error contract.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

import openai

from claimlens.contracts import (
    ProviderAuthError,
    ProviderTimeoutError,
    ProviderTransientError,
)


DEFAULT_REQUEST_TIMEOUT = 15.0
DEFAULT_REASONING_EFFORT = "minimal"
DEFAULT_MAX_COMPLETION_TOKENS = 2000
DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def _env_first(*names: str) -> str | None:
    for name in names:
        value = os.getenv(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def resolve_provider_config(
    *,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    provider_name: str | None = None,
) -> dict[str, str | None]:
    """Resolve explicit arguments and OpenRouter/OpenAI environment settings.

    ``OPENROUTER_API_KEY`` (with optional ``OPENROUTER_MODEL`` and
    ``OPENROUTER_BASE_URL``) selects OpenRouter.  The legacy
    ``OPENAI_API_KEY`` / ``OPENAI_MODEL`` / ``OPENAI_BASE_URL`` variables keep
    working for direct OpenAI or another OpenAI-compatible endpoint.
    """

    env_provider = _env_first("LLM_PROVIDER", "OPENAI_PROVIDER_NAME")
    env_openrouter_key = _env_first("OPENROUTER_API_KEY")
    env_openai_key = _env_first("OPENAI_API_KEY")
    env_openrouter_base = _env_first("OPENROUTER_BASE_URL")
    env_openai_base = _env_first("OPENAI_BASE_URL")
    env_openrouter_model = _env_first("OPENROUTER_MODEL")
    env_openai_model = _env_first("OPENAI_MODEL")

    programmatic = api_key is not None or model is not None
    use_openrouter = bool(
        (provider_name or env_provider or "").lower() == "openrouter"
        or (base_url and "openrouter.ai" in base_url)
        or (
            not provider_name
            and not env_provider
            and not programmatic
            and (
                bool(env_openrouter_key)
                or (env_openai_base is not None and "openrouter.ai" in env_openai_base)
            )
        )
    )

    if api_key is not None:
        resolved_key = api_key
    elif use_openrouter:
        resolved_key = env_openrouter_key or env_openai_key or ""
    else:
        resolved_key = env_openai_key or env_openrouter_key or ""

    if model is not None:
        resolved_model = model
    elif use_openrouter:
        resolved_model = env_openrouter_model or env_openai_model or ""
    else:
        resolved_model = env_openai_model or env_openrouter_model or ""

    if base_url is not None:
        resolved_base_url = base_url
    elif use_openrouter:
        resolved_base_url = env_openrouter_base or env_openai_base or DEFAULT_OPENROUTER_BASE_URL
    else:
        resolved_base_url = env_openai_base

    if provider_name is not None:
        resolved_provider = provider_name
    elif env_provider:
        resolved_provider = env_provider
    elif resolved_base_url and "openrouter.ai" in resolved_base_url:
        resolved_provider = "openrouter"
    else:
        resolved_provider = "openai"

    return {
        "api_key": resolved_key or None,
        "model": resolved_model or None,
        "base_url": resolved_base_url or None,
        "provider_name": resolved_provider,
    }


def _status_code(exc: BaseException) -> int | None:
    value = getattr(exc, "status_code", getattr(exc, "status", None))
    return value if isinstance(value, int) else None


def _message(exc: BaseException) -> str:
    text = str(exc).replace("\n", " ").replace("\r", " ")
    return text[:500] or type(exc).__name__


class OpenAIProvider:
    """One OpenAI-compatible Chat Completions request per ``complete`` call.

    Defaults are resolved from OpenRouter variables when present, otherwise
    from direct OpenAI variables.  ``AsyncOpenAI`` is injectable so tests can
    use a fake without changing the production request shape.
    """

    provider_name = "openai"
    reasoning_effort = DEFAULT_REASONING_EFFORT

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        *,
        client: Any | None = None,
        base_url: str | None = None,
        provider_name: str | None = None,
        request_timeout: float = DEFAULT_REQUEST_TIMEOUT,
        reasoning_effort: str = DEFAULT_REASONING_EFFORT,
        max_completion_tokens: int = DEFAULT_MAX_COMPLETION_TOKENS,
    ) -> None:
        if request_timeout <= 0:
            raise ValueError("request_timeout must be positive")

        config = resolve_provider_config(
            api_key=api_key,
            model=model,
            base_url=base_url,
            provider_name=provider_name,
        )
        self.api_key = config["api_key"] or ""
        self.model = config["model"] or ""
        self.base_url = config["base_url"]
        self.provider_name = config["provider_name"] or "openai"
        if not self.model:
            raise ValueError("OPENROUTER_MODEL or OPENAI_MODEL is not set")
        if client is None and not self.api_key:
            raise ProviderAuthError("OPENROUTER_API_KEY or OPENAI_API_KEY is not set")

        self.request_timeout = float(request_timeout)
        if max_completion_tokens <= 0:
            raise ValueError("max_completion_tokens must be positive")
        self.reasoning_effort = reasoning_effort
        self.max_completion_tokens = int(max_completion_tokens)
        if client is not None:
            self._client = client
        else:
            client_kwargs: dict[str, Any] = {
                "api_key": self.api_key,
                "timeout": self.request_timeout,
                # The agent owns the explicit per-turn retry policy.  The
                # SDK's default hidden retries would add extra HTTP attempts
                # inside one provider attempt and undermine that budget.
                "max_retries": 0,
            }
            if self.base_url:
                client_kwargs["base_url"] = self.base_url
            self._client = openai.AsyncOpenAI(**client_kwargs)

    @property
    def settings(self) -> dict[str, Any]:
        """Exact non-secret request settings for run metadata."""

        settings: dict[str, Any] = {
            "provider": self.provider_name,
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "temperature": None,
            "request_timeout_seconds": self.request_timeout,
            "max_completion_tokens": self.max_completion_tokens,
        }
        if self.base_url:
            settings["base_url"] = self.base_url
        return settings

    @property
    def metadata(self) -> dict[str, Any]:
        return dict(self.settings)

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> Any:
        """Make one bounded SDK request using the shared provider contract."""

        try:
            # Do not add temperature: reasoning models reject it and the
            # explicit low reasoning setting is part of the protocol.
            return await self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools,
                reasoning_effort=self.reasoning_effort,
                max_completion_tokens=self.max_completion_tokens,
                timeout=self.request_timeout,
            )
        except ProviderAuthError:
            raise
        except ProviderTimeoutError:
            raise
        except ProviderTransientError:
            raise
        except openai.AuthenticationError as exc:
            raise ProviderAuthError("LLM authentication failed") from exc
        except openai.RateLimitError as exc:
            raise ProviderTransientError(f"LLM rate limit: {_message(exc)}") from exc
        except openai.APITimeoutError as exc:
            raise ProviderTimeoutError("LLM request timed out") from exc
        except (asyncio.TimeoutError, TimeoutError) as exc:
            raise ProviderTimeoutError("LLM request timed out") from exc
        except openai.InternalServerError as exc:
            raise ProviderTransientError(f"LLM server error: {_message(exc)}") from exc
        except openai.APIConnectionError as exc:
            raise ProviderTransientError(f"LLM connection error: {_message(exc)}") from exc
        except openai.APIStatusError as exc:
            status = _status_code(exc)
            if status in {401, 403}:
                raise ProviderAuthError("LLM authentication failed") from exc
            if status == 408:
                raise ProviderTimeoutError("LLM request timed out") from exc
            if status == 429 or status is not None and status >= 500:
                raise ProviderTransientError(f"LLM API error: {_message(exc)}") from exc
            raise
        except Exception as exc:
            # Fakes and compatible OpenAI endpoints often expose status_code
            # without using the SDK exception classes.
            status = _status_code(exc)
            if status in {401, 403}:
                raise ProviderAuthError("LLM authentication failed") from exc
            if status == 408:
                raise ProviderTimeoutError("LLM request timed out") from exc
            if status == 429 or status is not None and status >= 500:
                raise ProviderTransientError(f"LLM API error: {_message(exc)}") from exc
            raise


OpenAIAdapter = OpenAIProvider
OpenRouterProvider = OpenAIProvider


__all__ = [
    "DEFAULT_MAX_COMPLETION_TOKENS",
    "DEFAULT_OPENROUTER_BASE_URL",
    "DEFAULT_REASONING_EFFORT",
    "DEFAULT_REQUEST_TIMEOUT",
    "OpenAIAdapter",
    "OpenAIProvider",
    "OpenRouterProvider",
    "resolve_provider_config",
]
