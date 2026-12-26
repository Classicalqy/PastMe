"""The archive boundary. Downstream code consumes Conversation objects only."""

from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import PurePosixPath
from typing import BinaryIO, Iterator, Protocol
from zipfile import ZipFile


@dataclass(frozen=True, slots=True)
class Message:
    role: str
    created_at: datetime | None
    text: str = field(repr=False)
    message_id: str | None = field(default=None, repr=False)
    parent_id: str | None = field(default=None, repr=False)

    def __post_init__(self):
        if self.created_at is not None and self.created_at.utcoffset() is None:
            raise ValueError("Message timestamps must include a timezone")


@dataclass(frozen=True, slots=True)
class Conversation:
    source: str
    conversation_id: str | None = field(repr=False)
    messages: tuple[Message, ...]

    def before(self, end: datetime) -> "Conversation":
        """Keep dated messages strictly before end, with no dangling parent links."""
        kept = tuple(m for m in self.messages if m.created_at is not None and m.created_at < end)
        ids = {m.message_id for m in kept}
        return replace(self, messages=tuple(
            m if m.parent_id is None or m.parent_id in ids else replace(m, parent_id=None)
            for m in kept
        ))


class ArchiveAdapter(Protocol):
    """Parse one supported member of a ZIP, without loading attachments."""

    def matches(self, path: PurePosixPath) -> bool: ...

    def read(self, stream: BinaryIO) -> Iterator[Conversation]: ...


def members(archive: ZipFile, adapter: ArchiveAdapter):
    for entry in archive.infolist():
        path = PurePosixPath(entry.filename)
        if not entry.is_dir() and "__MACOSX" not in path.parts and adapter.matches(path):
            yield entry


def read_conversations(archive, entries, adapter: ArchiveAdapter) -> Iterator[Conversation]:
    for entry in entries:
        with archive.open(entry) as raw:
            yield from adapter.read(raw)
