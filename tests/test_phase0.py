"""Synthetic exports only. No account or real chat history is required."""

import io
import json
import unittest
from zipfile import ZipFile

from scripts.phase0 import summarize


def export(files):
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        for name, body in files.items():
            archive.writestr(name, body)
    return data


def chat(*messages):
    return {
        "title": "PRIVATE_TITLE",
        "mapping": {str(i): {"message": m} for i, m in enumerate(messages)},
    }


class PhaseZeroTest(unittest.TestCase):
    def test_shards_roles_and_month_boundary(self):
        # UTC+8 midnight between 2023 and 2024
        user = {"author": {"role": "user"}, "create_time": 1704038400}
        first = chat(None, user, dict(user, create_time=1704038399),
                     dict(user, author={"role": "assistant"}),
                     dict(user, metadata={"is_visually_hidden_from_conversation": True}))
        second = chat(dict(user, create_time=None))
        data = export({
            "data/conversations-000.json": json.dumps([first]),
            "data/conversations-001.json": json.dumps([second]),
            "user.json": "unrelated",
            "attachments/notes.txt": "PRIVATE_ATTACHMENT",
        })
        self.assertEqual(summarize(data), {
            "conversation_files": 2, "conversations": 2, "user_messages": 3,
            "user_messages_without_valid_time": 1,
            "user_messages_by_month_utc_plus_8": {"2023-12": 1, "2024-01": 1},
        })

    def test_single_file_across_read_boundaries(self):
        large = chat({"author": {"role": "user"}, "content": "PRIVATE_TEXT" * 30000})
        body = json.dumps([chat(), large, chat()], indent=2)
        report = summarize(export({"conversations.json": body}))
        self.assertEqual(report["conversations"], 3)
        self.assertEqual(report["user_messages"], 1)
        self.assertNotIn("PRIVATE", json.dumps(report))

    def test_missing_or_broken_conversations(self):
        for files in ({"user.json": "[]"}, {"conversations.json": "[{"},
                      {"conversations.json": "[] trailing garbage"}):
            with self.assertRaises(ValueError):
                summarize(export(files))
