"""OpenAI Chat Completions with a strict schema for the reply and local citations."""

from pathlib import Path
from . import cloud

KEY_FILE = Path(__file__).resolve().parents[1] / "private/openai.env"
MODELS = ("gpt-6-luna", "gpt-6-sol")

REPLY_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "dear_me_reply", "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "refs": {"type": "array", "items": {"type": "integer"}},
                "body": {"type": "string"},
            },
            "required": ["refs", "body"],
            "additionalProperties": False,
        },
    },
}


def read_key() -> str:
    return cloud.read_key("OPENAI_API_KEY", KEY_FILE)


def completion(model, messages, *, max_tokens=512):
    instructions = messages[0]["content"] + (
        "\n请自然回应来信，不必重复整段原话。对方让你提问时，用问句向未来的自己发问。"
    )
    return structured(model, [{"role":"developer", "content":instructions}, *messages[1:]],
                      response_format=REPLY_FORMAT, max_tokens=max_tokens)


def structured(model, messages, *, response_format, max_tokens):
    if model not in MODELS:
        raise cloud.ProviderError(400, "api_request")
    # Allow the one-time, long portrait request more time than chat turns.
    portrait = response_format["json_schema"]["name"] == "dated_portrait"
    return cloud.chat(read_key(), {
        "model": model,
        "messages": messages,
        "response_format": response_format,
        "max_completion_tokens": max_tokens,
        "reasoning_effort": "none",
        "store": False,
        "stream": False,
    }, timeout=120 if portrait else cloud.TIMEOUT)
