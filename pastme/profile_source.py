"""Read current-branch user turns locally, retaining links only in memory."""

from dataclasses import dataclass, field
from datetime import datetime
from io import TextIOWrapper
import json
from pathlib import Path
import re
from zipfile import ZipFile

from .chatgpt import ChatGPTAdapter, _messages, _objects
from .coverage import LOCAL_TIME
from .ingest import members

# Entire messages are excluded, never just the matched substring.
PRIVATE = re.compile(
    r"(?i)(?:sk-[\w-]{10,}|BEGIN [A-Z ]*PRIVATE KEY|(?:password|passwd|api[_ -]?key|"
    r"access[_ -]?token|secret|密码|密钥|验证码|身份证|手机号|学号|护照|家庭住址)|"
    r"\d{7,}|(?:\d{1,3}\.){3}\d{1,3}|@|https?://|www\.|/Users/|/home/|[a-z0-9_-]{30,})"
)
MATERIAL = re.compile(
    r"(?i)(?:```|[{}<>]|\b(?:traceback|import |from \S+ import|return |sudo |def \w+\(|"
    r"dear (?:prof|dr|sir)|sincerely|regards|abstract:|self\.|localhost|pip install|ssh )"
    r"|尊敬的|敬爱的|(?:翻译|译成|润色|改写|原文|如下|下文|下面这段|以下|这段话|rewrite|translate|polish)"
    r".{0,15}[:：\n]|^\s*[>“「『\"]|[。！？?!]\s*[”」』\"]$)"
)


@dataclass(repr=False)
class Turn:
    stamp: datetime
    chat: str
    key: str
    text: str
    previous: str | None = None
    row: int = 0
    tier: str = ""
    theme: str = ""
    topic: str = ""
    form: str = ""
    excluded: bool = field(default=False)

    @property
    def day(self):
        return self.stamp.date().isoformat()

    @property
    def usable(self):
        return not self.excluded and not PRIVATE.search(self.text)

    @property
    def style(self):
        # Conservative sample for the surface form of a request. Preserve punctuation.
        s = self.text
        return (self.usable and self.form not in {"code", "material", "safe"}
                and 2 <= len(s) <= 160 and s.count("\n") <= 1
                and len(re.findall("[一-鿿]", s)) >= 2
                and not MATERIAL.search(s)
                and not re.search(r"翻译|译为|译成|润色|代写|改写|翻成|中译英|英译中", s))


def _chats(source):
    adapter = ChatGPTAdapter()

    def stream(f):
        with TextIOWrapper(f, encoding="utf-8-sig") as text:
            yield from _objects(text)

    if source.is_file():
        with ZipFile(source) as archive:
            for member in sorted(members(archive, adapter), key=lambda x: x.filename):
                yield from stream(archive.open(member))
    else:
        paths = sorted(p for p in source.rglob("*.json") if adapter.matches(p)
                       and p.is_file() and not p.is_symlink() and "__MACOSX" not in p.parts)
        if len({p.parent for p in paths}) != 1:
            raise ValueError("Select one extracted export")
        for p in paths:
            yield from stream(p.open("rb"))


def collect(chats):
    found = {}
    for i, c in enumerate(chats):
        mapping = c["mapping"]
        cursor, chain, seen = c["current_node"], [], set()
        while cursor is not None:
            if cursor in seen:
                raise ValueError("Cyclic branch")
            seen.add(cursor)
            chain.append(cursor)
            cursor = mapping[cursor].get("parent")
        chat = c.get("conversation_id") or c.get("id") or f"chat-{i}"
        previous = None
        for m in _messages({key: mapping[key] for key in reversed(chain)}):
            if m.role != "user":
                continue
            if not m.created_at or not m.text.strip():
                previous = None
                continue
            stamp = m.created_at.astimezone(LOCAL_TIME)
            row = Turn(stamp, chat, m.message_id, m.text.strip(), previous)
            first = found.setdefault(row.key, row)
            # Branch copies can have different times within the same local day.
            if (first.day, first.text) != (row.day, row.text):
                raise ValueError("Conflicting duplicate")
            previous = row.key if first.chat == chat else None
    result = sorted(found.values(), key=lambda r: (r.day, r.key))
    for i, turn in enumerate(result, 1):
        turn.row = i
    if not result:
        raise ValueError("No dated user text on current branches")
    return result


def add_review(rows, base):
    """Optional frozen local review, ordered by Beijing date then mapping ID."""
    def read(name):
        return json.loads((base / name).read_text(encoding="utf8"))

    tags = read("portrait/classifications.json")
    topics = read("topic_api/classifications.json")
    forms = read("timeline/records.json")
    for r, tag, t, f in zip(rows, tags, topics, forms, strict=True):
        if not (r.row == tag["row"] == t["row"] == f["row"]
                and r.day == tag["day"] == t["date"] == f["date"]
                and tag["tier"] == t["original_tier"] == f["portrait"]
                and t["local_topic"] == f["topic"]):
            raise ValueError("Review and export do not align")
        r.tier, r.theme, r.form = tag["tier"], tag["theme"], f["form"]
        r.topic = t["api_topic"]
        r.excluded = r.tier == "hold" or t["status"] in ("isolated", "sensitive")


def load(source: Path, review: Path | None = None):
    rows = collect(_chats(source))
    if review:
        add_review(rows, review)
    return rows
