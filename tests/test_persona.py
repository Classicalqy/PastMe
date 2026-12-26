"""Purely fictional turn histories for Phase 1. Never read a personal export."""

from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from dearme.coverage import LOCAL_TIME
from dearme.persona import build, fingerprint
from dearme.profile_source import Turn, collect, load
from scripts import phase1

BASE = datetime(2024, 12, 31, 23, 58, tzinfo=LOCAL_TIME)


def example():
    def node(text, parent=None, seconds=0, role="user", hidden=False):
        return {"parent": parent, "message": {
            "author": {"role": role}, "create_time": (BASE + timedelta(seconds=seconds)).timestamp(),
            "metadata": {"is_visually_hidden_from_conversation": hidden},
            "content": {"parts": [text]}}}
    return {"id": "private-chat", "current_node": "later", "mapping": {
        "private-a": node("如何理解这道题"),
        "bot": node("助手回复", "private-a", 1, role="assistant"),
        "unused": node("旧分支", "bot", 2),
        "hidden": node("隐藏内容", "bot", 3, hidden=True),
        "private-b": node("如果换一个条件呢？", "hidden", 6),
        "later": node("我觉得还需要验证。", "private-b", 120),
    }}


class ProfileTests(TestCase):
    def setUp(self):
        self.rows = collect([example()])

    def test_branch_duplicate_and_beijing_boundary(self):
        rows = collect([example(), example()])
        self.assertEqual(len(rows), 3)
        first = build(rows, "2024-12")
        self.assertEqual(first["period"]["n"], 2)
        self.assertEqual(first["stage"]["follow"], 1)
        self.assertEqual(first["stage"]["hits"]["condition"]["follow"], 1)
        self.assertEqual(first["stage"]["hits"]["stance"]["n"], 0)
        second = build(rows, "2025-12", "2024-12")
        self.assertEqual(second["period"]["n"], 1)
        self.assertEqual(second["stage"]["follow"], 0)
        self.assertEqual(second["cumulative"]["n"], 3)
        self.assertEqual(second["recent"]["n"], 0)
        self.assertEqual(second["recent"]["length"], None)

    def test_future_changes_cannot_affect_a_snapshot(self):
        early = build(self.rows, "2024-12")
        self.rows[-1].text = "为什么要在未来换条件？"
        self.rows[-1].tier = "A"
        self.assertEqual(early, build(self.rows, "2024-12"))
        self.assertEqual(early, build(self.rows[:-1], "2024-12"))
        self.assertNotIn("private-",json.dumps(early))

    def test_material_and_sensitive_text_excluded(self):
        for text in ("请翻译这段", "解释这段\nimport numpy as np", "如何联系 user@example.org",
                     "我有密码需要保存", "纯文本"*80, "https://example.org/如何"):
            self.assertFalse(Turn(BASE, "c", "k", text).style)
        self.rows[0].excluded = True
        self.assertEqual(build(self.rows, "2024-12")["stage"]["follow"], 0)
        self.rows[0].excluded = False
        self.rows[0].stamp -= timedelta(days=1)
        self.assertEqual(build(self.rows, "2024-12")["stage"]["follow"], 0)

    def test_evidence_requires_matching_prefix_text_and_adjacency(self):
        note = dict(headline="测试", intro="", facts=[], interests="", caution="", imitation="", cover=1,
                    fingerprint=fingerprint(self.rows[:2]),
                    blocks=[dict(kind="think",title="",body="",chain=True,
                                 quotes=[[1,"如何理解"],[2,"如果换一个条件呢？"]])])
        out = build(self.rows, "2024-12", note=note)
        self.assertTrue(out["reading"]["blocks"][0]["quotes"][0]["partial"])
        note["blocks"][0]["quotes"][1][1] = "捏造的话"
        with self.assertRaises(ValueError):
            build(self.rows, "2024-12", note=note)
        note["blocks"][0]["quotes"][1] = [3, self.rows[2].text]
        with self.assertRaises(KeyError):
            build(self.rows, "2024-12", note=note)
        note["blocks"][0]["quotes"][1] = [1, "如何"]
        with self.assertRaises(ValueError):
            build(self.rows, "2024-12", note=note)
        self.rows[0].text = "不同的内容"
        with self.assertRaisesRegex(ValueError, "Different archive"):
            build(self.rows, "2024-12", note=note)

    def test_zip_directory_and_isolated_output(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            member = "conversations-001.json"
            payload = json.dumps([example()])
            (root/member).write_text(payload)
            with ZipFile(root/"sample.zip", "w") as z:
                z.writestr(member,payload)
            self.assertEqual(load(root), load(root/"sample.zip"))
            with patch.object(phase1, "DEST", root/"out"):
                phase1.generate(root, cutoff="2024-12")
            dest = root/"out"/"metrics"
            self.assertEqual({x.name for x in dest.iterdir()}, {"2024-12.html","2024-12.json"})
            html = (dest/"2024-12.html").read_text()
            self.assertNotIn("private-chat", html)
            self.assertNotIn("2025-12", html)
            self.assertNotIn("如何理解这道题", html)
            self.assertIn("default-src 'none'", html)

    def test_html_escaping(self):
        unsafe = "</script><img src=x onerror=alert(1)>"
        html = phase1.render([{"title": unsafe}])
        self.assertNotIn(unsafe, html)
        self.assertIn(r"\u003c/script>", html)
