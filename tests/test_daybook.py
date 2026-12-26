"""Synthetic time-boundary and disclosure tests for the local calendar."""

from datetime import datetime
import json
from unittest import TestCase

from dearme.coverage import LOCAL_TIME
from dearme.daybook import Daybook
from dearme.profile_source import Turn


def entry(when, text, chat="A", **options):
    stamp = datetime.fromisoformat(when).replace(tzinfo=LOCAL_TIME)
    return Turn(stamp, chat, when, text, **options)


class CalendarTests(TestCase):
    def setUp(self):
        self.rows = [
            entry("2024-12-01 23:59:59", "怎么做早餐"),
            entry("2024-12-02 00:00:00", "我打算学钢琴"),
            entry("2024-12-31 00:00:00", "可以推荐电影吗"),
            entry("2024-12-31 00:00:59.987", "换一部"),
            entry("2024-12-31 00:01:00", "换一部！"),
            entry("2024-12-31 00:05:00", "如何安装程序", chat="B"),
            entry("2024-12-31 23:59:59", "我想去旅行"),
            entry("2025-01-02 00:00:00", "怎么修图", chat="B"),
        ]
        self.book = Daybook(reversed(self.rows))

    def test_prefix_matches_truncated_export_even_for_style_and_summary(self):
        at = self.book.lookup("2024-12-31", "00:00", True)
        self.assertEqual(at, Daybook(self.rows[:4]).lookup("2024-12-31", "00:00", True))
        self.assertEqual((at["through"], at["n"], at["count"]), (4, 2, 1))
        self.assertEqual((at["recent"]["days"], at["recent"]["n"]), (2, 3))
        self.assertIn("1 条消息", at["answer"])
        self.assertNotIn("旅行", str(at))
        self.assertNotIn("换一部！", str(at))

    def test_session_boundaries_and_evidence(self):
        x = self.book.lookup("2024-12-31")
        self.assertEqual(x["through"], self.book.lookup("2024-12-31", "23:59")["through"])
        self.assertEqual((x["n"], x["count"]), (5, 2))
        self.assertEqual([e["n"] for e in x["events"]], [3, 1, 1])
        self.assertNotIn("evidence", str(x))
        self.assertNotIn("可以推荐电影吗", str(x))
        revealed = self.book.lookup("2024-12-31", reveal=True)
        self.assertEqual(revealed["events"][-1]["evidence"][0]["kind"], "计划与意向")
        self.assertEqual(revealed["events"][0]["evidence"][0]["text"], self.rows[2].text)
        self.assertNotIn("我打算学钢琴", str(revealed))
        self.assertNotIn("怎么修图", str(revealed))

    def test_gap_and_outside_range(self):
        gap = self.book.lookup("2025-01-01", reveal=True)
        self.assertFalse(gap["events"])
        self.assertIn("没有找到", gap["answer"])
        self.assertEqual(gap["through"], 7)
        self.assertEqual(self.book.lookup("2023-01-01")["through"], 0)
        self.assertIn("范围", self.book.lookup("2030-01-01")["answer"])
        self.assertEqual(self.book.query({"view":"calendar"}), {"days":{
            "2024-12-01":1, "2024-12-02":1, "2024-12-31":5, "2025-01-02":1}})

    def test_actions_come_from_eligible_messages_with_matching_topics(self):
        book = Daybook([
            entry("2024-06-02 07:01","为什么跑步会出汗"),
            entry("2024-06-02 17:03","怎么选相机镜头"),
            entry("2024-06-02 21:52","如何回信", excluded=True),
        ])
        first = book.lookup("2024-06-02","07:01")
        self.assertIn("追问原因", first["answer"])
        self.assertNotIn("摄影", str(first))
        self.assertIn("比较不同的选择", book.lookup("2024-06-02")["answer"])
        self.assertNotIn("回复", book.lookup("2024-06-02")["answer"])

    def test_hidden_turns_count_but_never_supply_sensitive_text(self):
        rows = [
            entry("2024-05-02 11:00", "邮箱 user@example.invalid 旅行"),
            entry("2024-05-02 11:01", "我想去医院挂号", topic="daily"),
            entry("2024-05-02 11:02", "我最近在读小说", excluded=True),
            entry("2024-05-02 11:03", "import numpy # 示例", form="code"),
        ]
        result = Daybook(rows).query({"date":"2024-05-02", "reveal":True})
        self.assertEqual(result["n"], 4)
        self.assertEqual(result["events"][0]["evidence"], [])
        self.assertEqual(result["recent"]["sample"], 0)
        self.assertFalse(result["recent"]["topics"])
        for row in rows:
            self.assertNotIn(row.text, json.dumps(result, ensure_ascii=False))

    def test_strict_request_schema(self):
        for req in [None, [], {}, {"date":"2025-02-29"}, {"date":"2025-03-01","clock":"24:00"},
                    {"date":"2025-02-27","reveal":"yes"}, {"date":"2025-03-01","clock":"9:05"},
                    {"date":"2025-03-02","question":"anything"}, {"view":"calendar","reveal":True}]:
            with self.subTest(req=req), self.assertRaises(ValueError):
                self.book.query(req)
