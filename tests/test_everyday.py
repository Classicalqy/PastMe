"""Fictional evidence only. Tests do not open any local reports or exports."""

from datetime import datetime, timedelta
import json
from unittest import TestCase

from pastme.coverage import LOCAL_TIME
from pastme.everyday import build, KINDS, QUESTIONS
from pastme.persona import fingerprint
from pastme.profile_source import Turn
from scripts.phase1 import render


class EverydayTests(TestCase):
    def setUp(self):
        base = datetime(2024, 12, 31, 23, 55, tzinfo=LOCAL_TIME)
        texts = ["一起去看画展🤔🤔", "几点集合？", "我有一点担心", "午后还有时间吗",
                 "想练习画画", "未来的话题"]
        self.rows = [Turn(base + timedelta(minutes=i), "hidden-chat", f"turn{i}", text,
                          f"turn{i-1}" if i else None, row=i+1)
                     for i, text in enumerate(texts)]
        self.note = dict(
            fingerprint=fingerprint(self.rows[:5]), headline="冬天", intro="", limit="", cover=1,
            scenes=[dict(kind=kind, title=kind, body="", quotes=[[i, texts[i-1]]])
                    for i, kind in enumerate(KINDS, 1)],
            responses=[["虚构示例", [1]] for _ in QUESTIONS], trails={"画展": 1})
        self.note["scenes"][0].update(chain=True, quotes=[[1, texts[0]], [2, texts[1]]])
        self.note["scenes"][1]["quotes"] = [[5, texts[4]]]

    def test_cutoff_and_marks(self):
        out = build(self.rows, "2024-12", note=self.note)
        self.assertEqual(out, build(self.rows[:5], "2024-12", note=self.note))
        self.assertEqual(out["stage"]["marks"]["🤔"], dict(n=1, chats=1, tail=1))
        self.assertEqual(out["reading"]["count"], 5)
        page = render([out], life=True)
        self.assertNotIn("未来的话题", page)
        self.assertNotIn("hidden-chat", page)
        self.assertNotIn("__PROFILE_STYLE__", page)
        self.assertIn("default-src 'none'", page)
        self.assertEqual(build(self.rows, "2025-12", "2024-12")["stage"]["n"], 1)

    def test_creative_reference_must_be_in_reviewed_quotes(self):
        self.note["responses"][0][1] = [6]
        with self.assertRaises(ValueError):
            build(self.rows, "2024-12", note=self.note)

    def test_longer_plan_only_emits_exact_selected_fragment(self):
        self.rows[4].text = "我计划去旅行。" + "很长的安排"*34
        self.note["fingerprint"] = fingerprint(self.rows[:5])
        entry = self.note["scenes"][1]
        entry["quotes"] = [[5, "我计划去旅行"]]
        out = build(self.rows, "2024-12", note=self.note)
        self.assertEqual(out["stage"]["n"], 4)
        self.assertNotIn("很长的安排", json.dumps(out, ensure_ascii=False))
        entry["quotes"] = [[5, "我已经去旅行"]]
        with self.assertRaises(ValueError):
            build(self.rows, "2024-12", note=self.note)

    def test_no_implicit_release_or_chain_across_gaps(self):
        out = build(self.rows, "2024-12")
        self.assertIsNone(out["reading"])
        self.assertNotIn("画展", json.dumps(out, ensure_ascii=False))
        self.rows[1].previous = None
        self.note["fingerprint"] = fingerprint(self.rows[:5])
        with self.assertRaisesRegex(ValueError, "Non-consecutive"):
            build(self.rows, "2024-12", note=self.note)

    def test_no_rescue_of_sensitive_or_excluded_turns(self):
        self.rows[4].text = "我喜欢旅行，密码应该怎么存"
        self.note["fingerprint"] = fingerprint(self.rows[:5])
        self.note["scenes"][1]["quotes"] = [[5, "我喜欢旅行"]]
        with self.assertRaises(KeyError):
            build(self.rows, "2024-12", note=self.note)
