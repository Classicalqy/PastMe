"""Count user messages one conversation at a time. Only aggregates survive."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import re
from typing import Iterable
from zipfile import ZipFile

from .ingest import ArchiveAdapter, Conversation, members, read_conversations

LOCAL_TIME = timezone(timedelta(hours=8))
SNAPSHOTS = ("2024-12", "2025-12", "2026-06", "2026-12")


def end_exclusive(month: str) -> datetime:
    """First instant of the following month in UTC+8."""
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
        raise ValueError("Expected YYYY-MM")
    year, number = map(int, month.split("-"))
    if year == 0:
        raise ValueError("Invalid year")
    return datetime(year + (number == 12), number % 12 + 1, 1, tzinfo=LOCAL_TIME)


@dataclass
class Coverage:
    files: int = 0
    chats: int = 0
    undated: int = 0
    monthly: Counter = field(default_factory=Counter)
    with_text: Counter = field(default_factory=Counter)
    first_user_month: Counter = field(default_factory=Counter)

    def summary(self):
        # Retain the original JSON output for existing scripts.
        return {
            "conversation_files": self.files,
            "conversations": self.chats,
            "user_messages": sum(self.monthly.values()) + self.undated,
            "user_messages_without_valid_time": self.undated,
            "user_messages_by_month_utc_plus_8": dict(sorted(self.monthly.items())),
        }


def measure(chats: Iterable[Conversation], *, through: str | None = None) -> Coverage:
    end = end_exclusive(through) if through is not None else None
    result = Coverage()
    for chat in chats:
        if end is not None:
            chat = chat.before(end)
            if not chat.messages:
                continue
        result.chats += 1
        first = None
        for message in chat.messages:
            if message.role != "user":
                continue
            if message.created_at is None:
                result.undated += 1
                continue
            local = message.created_at.astimezone(LOCAL_TIME)
            month = f"{local.year:04d}-{local.month:02d}"
            result.monthly[month] += 1
            if message.text.strip():
                result.with_text[month] += 1
            if first is None or month < first:
                first = month
        if first is not None:
            result.first_user_month[first] += 1
    return result


def analyze(path, adapter: ArchiveAdapter, *, through: str | None = None) -> Coverage:
    with ZipFile(path) as archive:
        entries = list(members(archive, adapter))
        if not entries:
            raise ValueError("No conversation files")
        chats = read_conversations(archive, entries, adapter)
        result = measure(chats, through=through)
        result.files = len(entries)
        return result
