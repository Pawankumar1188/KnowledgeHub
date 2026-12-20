"""Shared, explicit generation and verification provider calls."""
import logging
import os
import threading
import time
from time import perf_counter

import requests

from app.settings import GROQ_MODEL, LLM_PROVIDER, OLLAMA_BASE_URL, OLLAMA_MODEL

logger = logging.getLogger(__name__)
_groq_lock = threading.Lock()
_groq_last_request = 0.0


def _pace_groq_requests():
    """Apply a small process-local gap to avoid bursty calls from retries."""
    global _groq_last_request
    interval = max(0.0, float(os.getenv("GROQ_MIN_REQUEST_INTERVAL_SECONDS", "3")))
    with _groq_lock:
        remaining = interval - (time.monotonic() - _groq_last_request)
        if remaining > 0:
            time.sleep(remaining)
        _groq_last_request = time.monotonic()


class ProviderConfigurationError(RuntimeError):
    """The selected provider cannot be used: missing key or missing client library."""


class EmptyProviderResponse(ValueError):
    """The provider answered successfully but returned no usable text."""


def generate_text(system, prompt, response_schema=None, timeout=120):
    """Return model text or raise a detail-free RuntimeError with elapsed time."""
    started = perf_counter()
    finish_reason = None
    try:
        if LLM_PROVIDER == "groq":
            api_key = os.getenv("GROQ_API_KEY", "").strip()
            if not api_key:
                raise ProviderConfigurationError("Groq is selected but GROQ_API_KEY is not configured.")
            _pace_groq_requests()
            try:
                from groq import Groq
            except ImportError as error:
                raise ProviderConfigurationError("The groq package is not installed.") from error
            client = Groq(api_key=api_key, timeout=timeout, max_retries=0)
            kwargs = {"model": GROQ_MODEL,
                      "messages": [{"role": "system", "content": system},
                                   {"role": "user", "content": prompt}],
                      "temperature": 0, "timeout": timeout}
            if response_schema:
                kwargs["response_format"] = {"type": "json_schema", "json_schema": {
                    "name": "evidence_verdict", "strict": True, "schema": response_schema}}
            result = client.chat.completions.create(**kwargs)
            choice = result.choices[0]
            finish_reason = getattr(choice, "finish_reason", None)
            content = choice.message.content
        else:
            model = os.getenv("OLLAMA_MODEL", OLLAMA_MODEL)
            payload = {"model": model, "system": system, "prompt": prompt,
                       "stream": False, "options": {"temperature": 0}}
            if response_schema:
                payload["format"] = response_schema
            response = requests.post(OLLAMA_BASE_URL + "/api/generate", json=payload,
                                     timeout=(5, timeout))
            response.raise_for_status()
            body = response.json()
            content = body.get("response") if isinstance(body, dict) else None
            finish_reason = body.get("done_reason") if isinstance(body, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise EmptyProviderResponse("empty model response")
        return content.strip()
    except Exception as error:
        category = "provider_unavailable_or_invalid"
        status = getattr(error, "status_code", None)
        name = type(error).__name__.casefold()
        if isinstance(error, ProviderConfigurationError):
            category = "provider_configuration_error"
        elif isinstance(error, EmptyProviderResponse):
            category = "provider_empty_response"
        elif isinstance(error, requests.Timeout) or "timeout" in name:
            category = "provider_timeout"
        elif isinstance(error, requests.ConnectionError) or "connection" in name:
            category = "provider_connection_error"
        elif isinstance(error, requests.HTTPError) or status:
            category = "provider_rate_limited" if status == 429 else (
                "provider_auth_error" if status in {401, 403} else "provider_http_error")
        elif "authentication" in name or "unauthorized" in name:
            category = "provider_auth_error"
        elif "ratelimit" in name:
            category = "provider_rate_limited"
        elif isinstance(error, ValueError):
            category = "provider_invalid_response"
        # Sanitized: provider, category and finish reason only. Never the key, prompt, documents or output.
        logger.warning("generation_provider_failed provider=%s category=%s finish_reason=%s",
                       LLM_PROVIDER, category,
                       finish_reason if isinstance(finish_reason, str) and finish_reason.isidentifier()
                       and len(finish_reason) <= 32 else "none")
        failure = RuntimeError("The configured generation provider is unavailable or returned an invalid response.")
        failure.generation_latency_ms = round((perf_counter() - started) * 1000, 2)
        failure.category = category
        raise failure from error

