"""Contracts for inference. Uses a test double, never downloads weights."""

import json
from unittest import TestCase
from unittest.mock import Mock

from pastme.agent import Agent, InvalidReply, MAX_TURNS, UnknownContext, decode, memories
from pastme.retrieval import retrieve
from pastme.showcase import GREETINGS, STORIES


class AgentTests(TestCase):
    def setUp(self):
        self.generate = Mock(return_value='{"refs":[1],"body":"测试回复"}')
        self.agent = Agent(self.generate)

    def test_only_selected_quotes_reach_generation(self):
        for date in GREETINGS:
            reply = self.agent.ask(date, "最近怎么了？")
            messages, = self.generate.call_args.args
            self.assertEqual([m["role"] for m in messages], ["system", "user"])
            prompt = messages[0]["content"]
            visible = [s for s in STORIES if s.quote in prompt]
            self.assertTrue(1 <= len(visible) <= 3)
            self.assertTrue(all(s.day[:7] <= date for s in visible))
            for story in STORIES:
                self.assertNotIn(story.response, prompt)
            self.assertNotIn(GREETINGS[date][0], prompt)
            self.assertIn(reply["sources"][0], [s.day for s in visible])

    def test_no_evidence_is_not_model_output(self):
        for date, q in (("2024-12","你用示波器做了什么？"),("2025-12","还记得示波器吗？"),
                        ("2026-06","你用望远镜做过什么？"),("2024-12","2026年你在研究什么？")):
            result = self.agent.ask(date,q)
            self.assertEqual(result["kind"],"no_match")
            self.assertEqual(result["sources"],[])
        self.generate.assert_not_called()
        self.assertEqual(self.agent.ask("2026-06","你用示波器做了什么？")["sources"],["2026-06-25"])

    def test_open_question_uses_distinct_recent_interests(self):
        latest = [retrieve(records, "你最近在好奇什么？")[0].day
                  for records in self.agent.archive.values()]
        self.assertEqual(latest, ["2024-12-18", "2025-09-15", "2026-06-25", "2026-11-11"])

    def test_followups_are_scoped_to_one_date_and_parent(self):
        first = self.agent.ask("2026-06", "哪次脉冲？")
        self.agent.ask("2026-06", "然后呢？", first["context"])
        messages, = self.generate.call_args.args
        self.assertEqual([m["role"] for m in messages], ["system","user","assistant","user"])
        self.assertEqual(messages[1]["content"], "哪次脉冲？")
        self.assertEqual(json.loads(messages[2]["content"])["body"], first["body"])
        with self.assertRaises(UnknownContext):
            self.agent.ask("2024-12", "然后呢？", first["context"])
        self.agent.ask("2026-06", "新问题")
        self.assertEqual(len(self.generate.call_args.args[0]), 2)

    def test_limit_history(self):
        parent = None
        for i in range(MAX_TURNS + 3):
            parent = self.agent.ask("2024-12", f"聊聊{i}", parent)["context"]
        messages, = self.generate.call_args.args
        self.assertEqual(len(messages), 2 + 2*MAX_TURNS)
        self.assertEqual(messages[1]["content"], "聊聊2")

    def test_no_evidence_and_deduplication(self):
        items = memories()["2024-12"]
        self.assertEqual(decode('{"refs":[],"body":"没印象。"}', items)["sources"], [])
        result = decode('{"refs":[2,2,1],"body":"测试"}', items)
        self.assertEqual(result["sources"], [items[1].day, items[0].day])

    def test_duration_must_appear_in_cited_text(self):
        items = memories()["2025-12"]
        with self.assertRaises(InvalidReply):
            decode('{"refs":[12],"body":"那两天我很忙。"}', items)
        with self.assertRaises(InvalidReply):
            decode('{"refs":[1],"body":"花了两周。"}', items)
        self.assertEqual(decode('{"refs":[12],"body":"花了两周。"}', items)["sources"], ["2025-12-12"])

    def test_retry_when_a_long_passage_does_not_overlap_cited_text(self):
        self.generate.side_effect = [
            '{"refs":[1],"body":"那时候我犹豫要不要换工作那种状态，说清楚。比如我那时候其实挺矛盾的，既想稳定，又觉得外面机会多。"}',
            '{"refs":[1],"body":"如果模型只能看到两年前的消息，它能说出当时的我在犹豫什么吗？"}',
        ]
        reply = self.agent.ask("2026-12","你最近在好奇什么？")
        self.assertEqual(self.generate.call_count, 2)
        self.assertNotIn("换工作",reply["body"])

    def test_reject_unknown_ids_no_template_fallback(self):
        for ref in (3, 7, 18, -1, 0, True, "1", 1.1):
            self.generate.return_value = json.dumps({"refs":[ref], "body":"测试"})
            with self.assertRaises(InvalidReply):
                self.agent.ask("2024-12", "研究什么？")
        self.assertFalse(self.agent.contexts)
        self.generate.side_effect = ["bad format", '{"refs":[2],"body":"重试"}']
        self.assertEqual(self.agent.ask("2024-12", "研究什么？")["body"], "重试")

    def test_reject_invalid_requests_before_inference(self):
        for request in (("2025-02","测试"), ("2024-12","  "), ("2024-12","问"*1001),
                        ("2024-12","测试",["injected"]), ("2024-12","测试","expired")):
            with self.assertRaises(ValueError):
                self.agent.ask(*request)
        self.generate.assert_not_called()
