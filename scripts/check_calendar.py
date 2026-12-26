"""Audit a local ChatGPT export against day and minute queries. Counts only."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pastme.daybook import open_book


def check(book):
    days = defaultdict(list)
    for turn, _, _ in book.rows:
        days[turn.day].append(turn.stamp.strftime("%H:%M"))
    totals = Counter()
    for day, times in days.items():
        full = book.lookup(day)
        if (len(times) != full["n"] or sum(e["n"] for e in full["events"]) != len(times)
                or full["through"] != totals["turns"] + len(times)
                or any("evidence" in event for event in full["events"])):
            raise ValueError("Day count or disclosure mismatch")
        totals["days"] += 1
        for key in ("available", "activity", "subjects"):
            totals[key] += any(e[key] for e in full["events"])
        for event in full["events"]:
            minute = event["start"]
            result = book.lookup(day, minute, reveal=True)
            expected = sum(t <= minute for t in times)
            if result["n"] != expected or result["through"] != totals["turns"] + expected:
                raise ValueError("Minute count mismatch")
            for part in result["events"]:
                if part["end"] > minute or any(row["at"] > minute for row in part["evidence"]):
                    raise ValueError("Later record included")
            totals["session_starts"] += 1
        totals["turns"] += len(times)
    return dict(totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--reviewed", action="store_true")
    args = parser.parse_args()
    print(check(open_book(args.source, args.reviewed)))
