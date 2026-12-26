"""Synthetic cases for time filtering, source isolation and privacy."""

import contextlib
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from pastme.chatgpt import ChatGPTAdapter
from pastme.coverage import SNAPSHOTS, analyze, end_exclusive, measure
from pastme.demo import demo_export
from pastme.ingest import Conversation, Message
from pastme.report import render
from scripts import phase0


def parse_stats(page):
    return json.loads(page.split('<script id="stats" type="application/json">')[1].split("</script>")[0])


def turn(timestamp, text, *, role="user", parent=None):
    return {"parent": parent, "message": {
        "create_time": timestamp,
        "author": {"role": role},
        "content": {"content_type": "text", "parts": [text]},
    }}


def fixture():
    # 2024-12-31 at 23:59:59.999 UTC+8, followed by midnight in the same chat.
    t = 1735660800
    return [
        {"title": "PRIVATE_FUTURE_TITLE", "id": "PRIVATE_ID", "mapping": {
            "next": turn(t, "PRIVATE_FUTURE", parent="a"),
            "unknown": turn(None, "PRIVATE_UNKNOWN"),
            "old": turn(t - 0.001, "PRIVATE_OLD", parent="unknown"),
            "a": turn(t - 0.0005, "PRIVATE_ANSWER", role="assistant", parent="old"),
            "hidden": turn(t - 30, "PRIVATE_SYSTEM", role="system"),
        }},
        {"mapping": {"new": turn(t + 10, "PRIVATE_FUTURE")}},
    ]


class TimelineTests(unittest.TestCase):
    def test_mixed_dates_in_one_chat_and_unknown_parent(self):
        chats = list(ChatGPTAdapter().read(io.BytesIO(json.dumps(fixture()).encode())))
        first = chats[0].before(end_exclusive("2024-12"))
        self.assertEqual(first.source, "chatgpt")
        self.assertEqual([m.text for m in first.messages], ["PRIVATE_OLD", "PRIVATE_ANSWER"])
        self.assertEqual([m.parent_id for m in first.messages], [None, "old"])
        self.assertNotIn("PRIVATE", repr(first))
        limited = measure(chats, through="2024-12")
        self.assertEqual(limited.chats, 1)
        self.assertEqual(limited.monthly, {"2024-12": 1})
        self.assertEqual(limited.undated, 0)
        self.assertEqual(measure(chats).undated, 1)

    def test_non_text_parts_and_metadata_are_not_user_words(self):
        mixed = turn(1735660800, "alpha")
        content = mixed["message"]["content"]
        content.update(content_type="multimodal_text",
                       parts=["alpha", {"asset_pointer": "PRIVATE_ASSET"}, "beta"])
        other = turn(1735660800, "PRIVATE_CONTEXT")
        other["message"]["content"]["content_type"] = "user_editable_context"
        raw = [{"mapping": {"mixed": mixed, "context": other}}]
        chats = list(ChatGPTAdapter().read(io.BytesIO(json.dumps(raw).encode())))
        self.assertEqual([m.text for m in chats[0].messages], ["alpha\nbeta", ""])
        self.assertEqual(measure(chats).with_text, {"2025-01": 1})

    def test_invalid_dates_fail_closed(self):
        for month in ("2025-00", "2025-13", "2025-6", "", "2025-01-01"):
            with self.assertRaises(ValueError):
                measure([], through=month)
        with self.assertRaises(ValueError):
            Message("user", datetime(2025, 1, 1), "")
        bad = [0, "later", None, 10**30, -1, True]
        raw = [{"mapping": {str(i): turn(t, "undated") for i, t in enumerate(bad)}}]
        chats = list(ChatGPTAdapter().read(io.BytesIO(json.dumps(raw).encode())))
        self.assertEqual(measure(chats).undated, len(bad))
        self.assertEqual(measure(chats, through="2025-12").chats, 0)

    def test_adapter_contract_has_no_chatgpt_assumptions(self):
        class TestAdapter:
            def matches(self, path):
                return path.name == "test.txt"

            def read(self, stream):
                stamp = datetime(2024, 12, 31, 17, tzinfo=timezone.utc)
                yield Conversation("test", None, (Message("user", stamp, stream.read().decode()),))

        archive = io.BytesIO()
        with ZipFile(archive, "w") as z:
            z.writestr("test.txt", "synthetic")
            z.writestr("conversations.json", "intentionally invalid")
        self.assertEqual(analyze(archive, TestAdapter()).monthly, {"2025-01": 1})

    def test_every_demo_button_matches_separate_cutoff(self):
        full = analyze(demo_export(), ChatGPTAdapter())
        page = render(full, demo=True)
        self.assertIn("模拟数据", page)
        data = parse_stats(page)
        self.assertEqual(data["cutoffs"], list(SNAPSHOTS))
        for key in SNAPSHOTS:
            sliced = analyze(demo_export(), ChatGPTAdapter(), through=key)
            self.assertEqual(data["totals"][key], [
                sum(sliced.monthly.values()), sum(sliced.with_text.values()), sliced.chats,
            ])
        self.assertEqual(data["undated"], 1)

    def test_cli_excludes_private_fields_and_future_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            archive = directory / "PRIVATE_NAME.zip"
            with ZipFile(archive, "w") as z:
                z.writestr("conversations.json", json.dumps(fixture()))
            out, err = io.StringIO(), io.StringIO()
            with patch.object(phase0, "REPORTS", directory), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                phase0.main([str(archive), "--through", "2024-12", "--html"])
            page = (directory / "coverage-2024-12.html").read_text(encoding="utf-8")
            self.assertNotIn("PRIVATE", page + out.getvalue() + err.getvalue())
            self.assertEqual(parse_stats(page)["months"], [["2024-12", 1, 1, 1]])
            self.assertEqual(parse_stats(page)["cutoffs"], ["2024-12"])
            self.assertEqual(json.loads(out.getvalue())["user_messages"], 1)
            self.assertEqual(len(list(directory.iterdir())), 2)

    def test_demo_does_not_discover_personal_archives(self):
        out = io.StringIO()
        with patch.object(phase0, "RAW", None), contextlib.redirect_stdout(out):
            phase0.main(["--demo"])
        self.assertEqual(json.loads(out.getvalue())["data_kind"], "synthetic")
