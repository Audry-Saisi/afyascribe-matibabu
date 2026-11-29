"""
Thin wrapper around the Anthropic (Claude) API.

Your key goes in backend/.env:
    ANTHROPIC_API_KEY=sk-ant-...

If no key is set (or OFFLINE_MODE=true) AfyaScribe uses its built-in offline
rules engine instead (see offline_engine.py), so the app still works with no internet.

Privacy note: when a key IS set, the transcript text (not audio) is sent to
Anthropic to generate the note. Audio transcription and all storage stay local.
"""
import json
import logging

import anthropic

from . import config

log = logging.getLogger(__name__)

# Models that accept the server-side refusal fallback (re-runs a declined request
# on a fallback model automatically). Other models are called without it.
_FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1", "claude-sonnet-5-5"}
_FALLBACK_BETA = "server-side-fallback-2026-07-01"

_client = None


class LLMError(RuntimeError):
    pass


def available() -> bool:
    """True when an API key is configured AND the internet is reachable right now."""
    if config.OFFLINE_MODE:
        return False
    from . import connectivity
    return connectivity.internet_ok()


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        if not config.ANTHROPIC_API_KEY:
            raise LLMError("No ANTHROPIC_API_KEY set in backend/.env")
        if config.ANTHROPIC_KEY_PROBLEM:
            raise LLMError(config.ANTHROPIC_KEY_PROBLEM)
        _client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY, max_retries=3, timeout=300.0)
    return _client


def _create(**kwargs):
    """Call messages.create with sensible defaults + friendly errors."""
    model = kwargs.pop("model", config.ANTHROPIC_MODEL)
    params = dict(model=model, max_tokens=kwargs.pop("max_tokens", 16000), **kwargs)
    try:
        if model in _FALLBACK_MODELS:
            resp = client().beta.messages.create(betas=[_FALLBACK_BETA], fallbacks="default", **params)
        else:
            resp = client().beta.messages.create(**params)
    except anthropic.AuthenticationError as e:
        raise LLMError("Anthropic rejected your ANTHROPIC_API_KEY. In backend/.env the line must look exactly like "
                       "ANTHROPIC_API_KEY=sk-ant-api03-... (one line, no spaces or quotes). Check the key is active at "
                       "console.anthropic.com, then restart AfyaScribe.") from e
    except anthropic.PermissionDeniedError as e:
        raise LLMError("Your API key does not have access to this model.") from e
    except anthropic.NotFoundError as e:
        raise LLMError(f"Model '{model}' not found. Check ANTHROPIC_MODEL in backend/.env.") from e
    except anthropic.RateLimitError as e:
        raise LLMError("Claude rate limit reached - wait a minute and try again.") from e
    except anthropic.BadRequestError as e:
        raise LLMError(f"Claude rejected the request: {e.message}") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"Claude API error ({e.status_code}). Try again shortly.") from e
    except anthropic.APIConnectionError as e:
        raise LLMError("Cannot reach the Claude API - check the internet connection, "
                       "or set OFFLINE_MODE=true in backend/.env.") from e
    if resp.stop_reason == "refusal":
        raise LLMError("The AI declined this request. Please write this part of the note manually.")
    return resp


def _text_of(resp) -> str:
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()


def complete(system: str, user: str, effort: str | None = None, max_tokens: int = 16000) -> str:
    """Plain-text completion."""
    resp = _create(
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": effort or config.PIPELINE_EFFORT},
        max_tokens=max_tokens,
    )
    if resp.stop_reason == "max_tokens":
        log.warning("Claude output hit max_tokens; result may be cut short.")
    return _text_of(resp)


def complete_json(system: str, user, schema: dict, effort: str | None = None, max_tokens: int = 16000) -> dict:
    """Completion that is guaranteed to return JSON matching `schema` (structured outputs).
    `user` may be a string or a list of content blocks (e.g. image + text)."""
    resp = _create(
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={
            "effort": effort or config.PIPELINE_EFFORT,
            "format": {"type": "json_schema", "schema": schema},
        },
        max_tokens=max_tokens,
    )
    text = _text_of(resp)
    try:
        return json.loads(text)
    except ValueError as e:
        raise LLMError("The AI returned an incomplete answer. Please try again.") from e


def chat(system: str, messages: list, tools: list | None = None, effort: str | None = None):
    """One turn of a tool-using conversation. Returns the raw response."""
    kwargs = dict(system=system, messages=messages, output_config={"effort": effort or "medium"})
    if tools:
        kwargs["tools"] = tools
    return _create(**kwargs)


def text_of(resp) -> str:
    return _text_of(resp)
