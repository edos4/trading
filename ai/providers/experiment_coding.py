"""One text-only OpenAI Responses API request for a frozen experiment change."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from core.experiments.contracts import RevisionBundle


MODEL = "gpt-6.2-sol"
BASE_URL = "https://api.openai.com/v1"
BILLING_URL = "https://platform.openai.com/settings/organization/billing/overview"
_MAX_REPLY_BYTES = 512 * 1024
_SHORT_CONTEXT_TOKENS = 272000

_MESSAGES = {
    "missing_key": "Configure the server-side OpenAI API key in Settings.",
    "invalid_key": "OpenAI rejected this API credential. Check the key in Settings.",
    "unavailable_model": f"This OpenAI credential cannot access {MODEL}.",
    "access_denied": "OpenAI denied access. Check the project permissions for this key.",
    "credit_balance_exhausted": "OpenAI prepaid credits are exhausted. Open billing to add credits.",
    "spend_limit": "OpenAI rejected this request because of an account or project limit.",
    "rate_limited": "OpenAI is rate limiting requests. Wait before retrying explicitly.",
    "timeout": "The OpenAI request timed out. Usage is unknown. Retry explicitly if needed.",
    "transport_failure": "The OpenAI connection failed. Retry explicitly if needed.",
    "rejected": "OpenAI rejected the coding request.",
    "incomplete": "OpenAI stopped before returning a complete strategy change.",
    "malformed": "OpenAI returned an invalid or oversized strategy change.",
    "credential_in_input": "Remove the OpenAI credential from the coding input before generating.",
}


class FileChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: Literal["notes.md", "strategy.py", "rules.json"]
    content: str | None = Field(max_length=128 * 1024)


_Note = Annotated[str, Field(min_length=1, max_length=800)]


class CodingChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    changes: list[FileChange] = Field(max_length=3)
    explanation: str = Field(min_length=1, max_length=4000)
    assumptions: list[_Note] = Field(max_length=12)
    unresolved_questions: list[_Note] = Field(max_length=12)

    @model_validator(mode="after")
    def validate_paths(self) -> CodingChange:
        paths = {change.path for change in self.changes}
        if len(paths) != len(self.changes) or any(c.path == "notes.md" and c.content is None for c in self.changes):
            raise ValueError("File changes must use unique paths and retain notes.md")
        return self

    def apply(self, parent: RevisionBundle) -> RevisionBundle:
        files = parent.files
        for change in self.changes:
            if change.content is None:
                files.pop(change.path, None)
            else:
                files[change.path] = change.content.encode()
        return RevisionBundle.from_files(files)


@dataclass(frozen=True)
class CodingRates:
    input: float = 2.0
    cached_input: float = 0.10
    cache_write: float = 2.50
    output: float = 10.0

    def estimate(self, usage: dict | None, tier: str, cache_ttl: str) -> float | None:
        if not usage or tier != "default" or cache_ttl != "30m" or usage["input_tokens"] > _SHORT_CONTEXT_TOKENS:
            return None
        cached, writes = usage["cached_tokens"], usage["cache_write_tokens"]
        ordinary = usage["input_tokens"] - cached - writes
        return (ordinary * self.input + cached * self.cached_input + writes * self.cache_write
                + usage["output_tokens"] * self.output) / 1_000_000


@dataclass(frozen=True)
class CodingReply:
    status: str
    message: str
    change: CodingChange | None = None
    bundle: RevisionBundle | None = None
    request_id: str | None = None
    response_id: str | None = None
    model: str = MODEL
    tier: str = "default"
    cache_ttl: str = "30m"
    usage: dict | None = None
    rates: CodingRates = CodingRates()

    def accounting(self) -> dict:
        return {"outcome": self.status, "model": self.model, "request_id": self.request_id,
                "response_id": self.response_id, "tier": self.tier, "cache_ttl": self.cache_ttl,
                "usage": self.usage, "rates": asdict(self.rates),
                "estimated_usd": self.rates.estimate(self.usage, self.tier, self.cache_ttl)}


def _identity(value: object) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", value) else None


def _usage(body: dict) -> dict | None:
    usage = body.get("usage")
    if not isinstance(usage, dict):
        return None
    input_details = usage.get("input_tokens_details") or {}
    if not isinstance(input_details, dict):
        return None
    counts = {"input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
              "cached_tokens": input_details.get("cached_tokens", 0),
              "cache_write_tokens": input_details.get("cache_write_tokens", 0)}
    if any(type(value) is not int or not 0 <= value <= 2_000_000 for value in counts.values()):
        return None
    if counts["cached_tokens"] + counts["cache_write_tokens"] > counts["input_tokens"]:
        return None
    return counts


def _error_status(status: int, body: dict) -> str:
    error = body.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    code = code if isinstance(code, str) else None
    if code == "credit_balance_exhausted":
        return code
    if code in {"insufficient_quota", "organization_spend_limit_exceeded", "project_spend_limit_exceeded",
                "organization_usage_limit_exceeded"}:
        return "spend_limit"
    if status == 401 or code == "invalid_api_key":
        return "invalid_key"
    if status == 404 or code in {"model_not_found", "model_not_available"}:
        return "unavailable_model"
    if status == 403:
        return "access_denied"
    if status == 429:
        return "rate_limited"
    if status >= 500:
        return "transport_failure"
    return "rejected"


class CodingProvider:
    def __init__(self, key: str, timeout: float, rates: CodingRates, *, transport: httpx.BaseTransport | None = None):
        self._key = key.strip()
        self.timeout = timeout
        self.rates = rates
        self.transport = transport

    @classmethod
    def configured(cls) -> CodingProvider:
        from config import settings
        return cls(settings.openai_api_key, settings.experiments_coding_timeout_seconds, CodingRates(
            input=settings.experiments_coding_input_usd_per_million,
            cached_input=settings.experiments_coding_cached_usd_per_million,
            cache_write=settings.experiments_coding_cache_write_usd_per_million,
            output=settings.experiments_coding_output_usd_per_million))

    @property
    def configured_key(self) -> bool:
        return bool(self._key)

    @property
    def masked_key(self) -> str | None:
        if self._key:
            return "••••" + (self._key[-4:] if len(self._key) > 4 else "")
        return None

    def account_fingerprint(self, salt: str) -> str | None:
        import hashlib
        import hmac
        return hmac.new(salt.encode(), self._key.encode(), hashlib.sha256).hexdigest() if self._key else None

    def _call(self, method: str, path: str, payload: dict | None = None, client_id: str | None = None) -> tuple[dict, str | None, str | None]:
        if not self.configured_key:
            return {}, None, "missing_key"
        headers = {"Authorization": f"Bearer {self._key}"}
        if client_id:
            headers["X-Client-Request-Id"] = client_id
        request_id = None
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport, follow_redirects=False) as client:
                with client.stream(method, BASE_URL + path, headers=headers, json=payload) as response:
                    request_id = _identity(response.headers.get("x-request-id"))
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw) > _MAX_REPLY_BYTES:
                            return {}, request_id, "malformed"
                    try:
                        body = json.loads(raw)
                    except (ValueError, RecursionError):
                        body = None
                    if not 200 <= response.status_code < 300:
                        return {}, request_id, _error_status(response.status_code, body if isinstance(body, dict) else {})
                    if not isinstance(body, dict):
                        return {}, request_id, "malformed"
                    return body, request_id, None
        except httpx.TimeoutException:
            return {}, request_id, "timeout"
        except (httpx.HTTPError, UnicodeError):
            return {}, request_id, "transport_failure"

    def check(self) -> dict:
        body, _, error = self._call("GET", f"/models/{MODEL}")
        state = error or ("connected" if body.get("id") == MODEL else "unavailable_model")
        return {"state": state, "message": _MESSAGES.get(state, f"OpenAI reports access to {MODEL}."),
                "model": MODEL, "masked_key": self.masked_key}

    def generate(self, context: dict, parent: RevisionBundle, *, client_id: str) -> CodingReply:
        if self._key and any(self._key in context[item] for item in ("input", "instructions")):
            return CodingReply("credential_in_input", _MESSAGES["credential_in_input"], rates=self.rates)
        payload = {"model": MODEL, "instructions": context["instructions"], "input": context["input"],
                   "max_output_tokens": context["max_output_tokens"], "service_tier": "default", "store": False,
                   "truncation": "disabled", "prompt_cache_options": {"mode": "implicit", "ttl": "30m"},
                   "text": {"format": {"type": "json_schema", "name": "experiment_strategy_change", "strict": True,
                                       "schema": CodingChange.model_json_schema()}}}
        body, request_id, error = self._call("POST", "/responses", payload, client_id)
        options = {"request_id": request_id, "response_id": _identity(body.get("id")),
                   "model": _identity(body.get("model")) or MODEL, "tier": _identity(body.get("service_tier")) or "default",
                   "usage": _usage(body), "rates": self.rates}
        if error is None and body.get("status") != "completed":
            error = "incomplete"
        if error is None:
            try:
                parts = [part["text"] for output in body["output"] if output["type"] == "message"
                         for part in output["content"] if part["type"] == "output_text"]
                text = "".join(parts)
                if self._key and self._key in text:
                    raise ValueError("Credential in provider output")
                change = CodingChange.model_validate_json(text)
                if self._key and self._key in change.model_dump_json():
                    raise ValueError("Credential in decoded provider output")
                return CodingReply("complete", "Strategy change returned", change, change.apply(parent), **options)
            except (ValidationError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
                error = "malformed"
        return CodingReply(error, _MESSAGES[error], **options)
