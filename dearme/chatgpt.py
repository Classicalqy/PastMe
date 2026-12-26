"""ChatGPT export adapter. Do not copy mutable titles or account metadata."""

from datetime import datetime, timezone
from io import TextIOWrapper
import json
from pathlib import PurePosixPath
import re
from typing import BinaryIO, Iterator

from .ingest import Conversation, Message


CONVERSATIONS = re.compile(r"conversations(?:[-_]?\d+)?\.json", re.I)


def _objects(stream):
    """Decode one object at a time from a potentially very large JSON array."""
    decoder = json.JSONDecoder()
    buffer = ""
    pos = 0

    def peek():
        nonlocal buffer, pos
        while True:
            while pos < len(buffer) and buffer[pos].isspace():
                pos += 1
            if pos < len(buffer):
                return buffer[pos]
            buffer, pos = stream.read(65536), 0
            if not buffer:
                return ""

    if peek() != "[":
        raise ValueError
    pos += 1
    first = True
    while peek() != "]":
        if not first:
            if peek() != ",":
                raise ValueError
            pos += 1
        if peek() != "{":
            raise ValueError
        while True:
            try:
                item, pos = decoder.raw_decode(buffer, pos)
                break
            except json.JSONDecodeError:
                # The current object may extend beyond the most recent read.
                chunk = stream.read(max(65536, len(buffer) - pos))
                if not chunk:
                    raise
                buffer, pos = buffer[pos:] + chunk, 0
        yield item
        first = False
    pos += 1
    if peek():
        raise ValueError


def _timestamp(value):
    if type(value) not in (float, int) or value <= 0:
        return None
    try:
        stamp = datetime.fromtimestamp(value, timezone.utc)
        # Exclude malformed far-future dates and milliseconds interpreted as seconds.
        return stamp if stamp.year < 9999 else None
    except (OSError, ValueError, OverflowError):
        return None


def _text(content):
    # A multimodal part can contain file pointers. Never turn those into text.
    if not isinstance(content, dict) or content.get("content_type") not in (
        None, "text", "multimodal_text"
    ):
        return ""
    parts = content.get("parts")
    if not isinstance(parts, list):
        return ""
    return "\n".join(p for p in parts if isinstance(p, str))


def _messages(mapping) -> Iterator[Message]:
    for node_id, node in mapping.items():
        message = node.get("message") or {}
        role = (message.get("author") or {}).get("role")
        if role not in ("user", "assistant"):
            continue
        if (message.get("metadata") or {}).get("is_visually_hidden_from_conversation"):
            continue
        yield Message(
            role=role,
            created_at=_timestamp(message.get("create_time")),
            text=_text(message.get("content")),
            message_id=node_id,  # parent links refer to mapping keys
            parent_id=node.get("parent"),
        )


class ChatGPTAdapter:
    def matches(self, path: PurePosixPath) -> bool:
        return CONVERSATIONS.fullmatch(path.name) is not None

    def read(self, stream: BinaryIO) -> Iterator[Conversation]:
        with TextIOWrapper(stream, encoding="utf-8-sig") as text:
            for chat in _objects(text):
                yield Conversation(
                    source="chatgpt",
                    conversation_id=chat.get("conversation_id") or chat.get("id"),
                    messages=tuple(_messages(chat["mapping"])),
                )
