"""Server-side transport for Chat Completions. Never follow redirects."""

from http.client import HTTPConnection, HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
from urllib.parse import SplitResult

from .agent import InvalidReply

TIMEOUT = 40
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


class ProviderError(Exception):
    """Only fixed error codes, never upstream text, belong in client responses."""

    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


def setting(variable: str, path: Path) -> str:
    """Read one assignment, without evaluating shell commands or interpolating values."""
    configured = os.getenv(variable, "").strip()
    if configured:
        return configured
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return ""
    for line in lines:
        name, sep, value = line.partition("=")
        if sep and name.strip() == variable:
            return value.strip().strip("\"'")
    return ""


def read_key(variable: str, path: Path) -> str:
    key = setting(variable, path)
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        return ""
    return key


def chat(key: str, data: dict, *, endpoint: SplitResult, timeout=TIMEOUT) -> str:
    local = endpoint.hostname in LOOPBACK_HOSTS
    if endpoint.scheme != "https" and not (local and endpoint.scheme == "http"):
        raise ProviderError(400, "api_request")
    if not key and not local:
        raise ProviderError(503, "missing_key")
    payload = json.dumps(data, ensure_ascii=False).encode()
    if key and key.encode() in payload:
        raise ProviderError(400, "sensitive_input")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    # The endpoint is resolved once from local startup options, never the request body.
    connection = HTTPConnection if endpoint.scheme == "http" else HTTPSConnection
    conn = connection(endpoint.netloc, timeout=timeout)
    try:
        conn.request("POST", endpoint.path, body=payload, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            code = {400: "api_request", 401: "api_auth", 402: "api_balance",
                    403: "api_auth", 404: "api_model", 422: "api_request",
                    429: "api_rate"}.get(response.status)
            if response.status == 429:
                try:
                    error = json.loads(response.read(8192))["error"]
                    if error.get("code") == "insufficient_quota":
                        code = "api_balance"
                except (ValueError, TypeError, KeyError, AttributeError):
                    pass
            raise ProviderError(response.status if code else 503, code or "api_unavailable")
        choice = json.loads(response.read(1_000_000))["choices"][0]
        message = choice["message"]
        if message.get("refusal") or choice.get("finish_reason") == "content_filter":
            raise ProviderError(422, "api_refusal")
        text = message["content"]
        if choice.get("finish_reason") == "length" or not isinstance(text, str) or not text.strip():
            raise InvalidReply("Empty or truncated model output")
        if key and key in text:
            raise ProviderError(503, "api_unavailable")
        return text
    except TimeoutError:
        raise ProviderError(504, "api_timeout") from None
    except (OSError, HTTPException, json.JSONDecodeError, UnicodeError, KeyError,
            IndexError, TypeError, AttributeError):
        raise ProviderError(503, "api_unavailable") from None
    finally:
        conn.close()
