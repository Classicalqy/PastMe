"""Check the real local preview path without any network calls or transcript output."""

import argparse
from collections import Counter
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pastme.daybook import open_book
from pastme.personal import PersonalAgent
from pastme.rag import LIMIT as CHAT_LIMIT
from pastme.recall import MAX_RECORDS
from pastme.semantic import open_local


def offline(_messages):
    raise RuntimeError("Unexpected cloud request")


def check(book, mode="memory", semantic=False):
    agent = PersonalAgent(book, offline, index_factory=open_local if semantic else None)
    if semantic and agent.index is None:
        raise ValueError("Local semantic index unavailable")
    limit = CHAT_LIMIT if mode == "voice" else MAX_RECORDS
    totals = Counter()
    for day in book.days:
        midnight, full = None, None
        for clock in ("00:00", "12:00", None):
            point = dict(date=day,clock=clock)
            request = dict(point, action="preview", mode=mode, question="今天你在忙什么？")
            if mode == "voice":
                snapshot = agent.query(dict(point,action="portrait"))
                request.update(action="profile_preview", portraitId=snapshot["id"])
            result = agent.query(request)
            totals["queries"] += 1
            records = result.get("records", [])
            if len(records) > limit or any(r["date"] != day or r["at"] > (clock or "23:59") for r in records):
                raise ValueError("A record falls outside the selected time")
            if clock == "00:00":
                midnight = records
            elif clock == "12:00":
                noon = records
            else:
                full = records
        totals["days"] += 1
        totals["days_with_preview"] += bool(full)
        totals["different_midnight_vs_full"] += midnight != full
        totals["different_noon_vs_full"] += noon != full
    return dict(totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--mode", choices=["voice", "memory"], default="memory")
    parser.add_argument("--semantic", action="store_true", help="Require the offline BGE model")
    parser.add_argument("--reviewed", action="store_true")
    args = parser.parse_args()
    print(check(open_book(args.source, args.reviewed), args.mode, args.semantic))
