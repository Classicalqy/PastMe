"""OpenAI Chat Completions with a strict schema for the reply and local citations."""

import json
from pathlib import Path
from . import cloud

KEY_FILE = Path(__file__).resolve().parents[1] / "private/openai.env"
MODELS = ("gpt-6-luna", "gpt-6-sol")

REPLY_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "past_me_reply", "strict": True,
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


def personal_completion(model, messages):
    """Keep the fictional exhibit's response contract separate from private chat."""
    from . import grounding
    if "原话" not in json.loads(messages[1]["content"]):
        # No slots for citations when replying to news, laughter or a new scenario.
        response_format = {"type":"json_schema","json_schema":{"name":"personal_dialogue","strict":True,
            "schema":{"type":"object","properties":{"body":{"type":"string"}},
                      "required":["body"],"additionalProperties":False}}}
        return structured(model,messages,response_format=response_format,max_tokens=512)
    return structured(model, messages, response_format=grounding.FORMAT, max_tokens=1600)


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
