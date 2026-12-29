"""Chat Completions adapters for the demo, dated portraits and personal chat."""

import json
from pathlib import Path
import re

from . import cloud, providers
from .agent import InvalidReply

KEY_FILE = Path(__file__).resolve().parents[1] / "private/openai.env"
MODELS = providers.OPENAI_MODELS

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


def read_key(config=None) -> str:
    if config and config.provider != "openai":
        return cloud.read_key(config.key_name, providers.SETTINGS)
    return cloud.read_key("OPENAI_API_KEY", KEY_FILE)


def configured(model):
    # Existing callers that pass just a model ID always use the official OpenAI host.
    return model if isinstance(model, providers.Config) else providers.configure("openai", model)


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


def _matches(value, schema):
    """Check the closed JSON shapes used here when the upstream API cannot enforce them."""
    kind = schema["type"]
    if kind == "object":
        fields = schema["properties"]
        return (isinstance(value, dict) and value.keys() == fields.keys()
                and all(_matches(value[k], child) for k, child in fields.items()))
    if kind == "array":
        return (isinstance(value, list) and schema.get("minItems",0) <= len(value) <= schema.get("maxItems",len(value))
                and all(_matches(item, schema["items"]) for item in value))
    if kind == "integer":
        return type(value) is int and schema.get("minimum",value) <= value <= schema.get("maximum",value)
    if kind == "boolean":
        return type(value) is bool
    return kind == "string" and isinstance(value,str) and ("enum" not in schema or value in schema["enum"])


def _checked_json(text, schema):
    # Some prompt-only gateways wrap otherwise valid JSON in a Markdown fence.
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        text = re.sub(r"^```(?:json)?", "", text[:-3], flags=re.I).strip()
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        raise InvalidReply("Expected JSON") from None
    if not _matches(value, schema):
        raise InvalidReply("Unexpected model response shape")
    return text


def structured(model, messages, *, response_format, max_tokens):
    config = configured(model)
    native = config.provider == "openai"
    schema = response_format["json_schema"]["schema"]
    messages = [m.copy() for m in messages]
    if not native or config.model.startswith(("gpt-4", "gpt-3")):
        for m in messages:
            if m.get("role") == "developer":
                m["role"] = "system"
    payload = {"model":config.model, "messages":messages, "stream":False}
    if native:
        payload.update(max_completion_tokens=max_tokens, store=False)
        if config.model in MODELS:
            payload["reasoning_effort"] = "none"
    else:
        payload["max_tokens"] = max_tokens
        if config.provider == "deepseek":
            payload["thinking"] = {"type":"disabled"}
        elif config.provider == "qwen":
            payload["enable_thinking"] = False

    if config.output == "json_schema":
        payload["response_format"] = response_format
    else:
        messages[0]["content"] += (
            "\n仅返回一个满足以下 JSON Schema 的 JSON 对象。填写所有必填字段，遵守类型和数量限制，"
            "不要输出 Schema 本身、解释、推理过程或 Markdown。\n" +
            json.dumps(schema, ensure_ascii=False, separators=(",",":")))
        if config.output == "json_object":
            payload["response_format"] = {"type":"json_object"}
    # Allow the one-time, long portrait request more time than chat turns.
    portrait = response_format["json_schema"]["name"] == "dated_portrait"
    text = cloud.chat(read_key(config), payload, endpoint=config.endpoint, timeout=120 if portrait else cloud.TIMEOUT)
    if native and config.output == "json_schema":
        return text
    return _checked_json(text, schema)
