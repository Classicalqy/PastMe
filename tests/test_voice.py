"""Style transfer must be possible without retrieving matching memories."""

from datetime import datetime, timedelta
import json
from unittest import TestCase
from unittest.mock import Mock

from dearme.agent import InvalidReply, UnknownContext
from dearme.cloud import ProviderError
from dearme.coverage import LOCAL_TIME
from dearme.daybook import Daybook
from dearme.personal import PersonalAgent
from dearme.profile_source import Turn


class VoiceTests(TestCase):
    def setUp(self):
        start = datetime(2024, 5, 1, 8, 0, tzinfo=LOCAL_TIME)
        self.rows = [Turn(start+timedelta(minutes=i), "one", str(i),
                          "如何使用胶片相机拍彩虹", str(i-1)) for i in range(12)]
        self.rows.extend([
            Turn(start, "two", "k", "这台相机怎么用"),
            Turn(start, "two", "secret", "密码不可以外发"),
            Turn(start, "two", "excluded", "先前排除", excluded=True),
            Turn(start-timedelta(days=90), "other", "past", "我觉得上次的电影有意思"),
            Turn(start+timedelta(minutes=12), "future", "future", "我觉得还是选电影🤔"),
        ])
        self.generate = Mock(return_value=json.dumps({"body":"去海边把伞撑开试试", "refs":[]}))
        self.agent = PersonalAgent(Daybook(self.rows), self.generate)
        self.base = dict(mode="voice",date="2024-05-01",clock="08:11",question="要是下雨天去海边呢？")

    def preview(self, **overrides):
        return self.agent.query({**self.base, **overrides, "action":"preview"})

    def send(self, **overrides):
        preview = self.preview(**overrides)
        return self.agent.query({**self.base, **overrides,"action":"send","preview":preview["preview"],"use":[]})

    def test_unknown_question_requires_no_quotes_or_topic_match(self):
        v = self.preview()
        self.assertEqual(v["records"],[])
        self.assertEqual(v["mode"],"voice")
        self.generate.assert_not_called()
        self.assertEqual(v,PersonalAgent(Daybook(self.rows[:-1]),self.generate).query(
            dict(self.base,action="preview")))
        self.assertEqual(v["style"]["sample"],13)
        self.assertEqual(v["style"]["followups"],11)
        self.assertEqual(v["style"]["thinking"][0]["name"],"先找做法")
        self.assertEqual(v["style"]["associations"],["摄影与修图"])
        result = self.send()
        self.assertEqual((result["mode"],result["sources"]), ("voice",[]))
        packet = json.loads(self.generate.call_args.args[0][1]["content"])
        self.assertEqual(set(packet),{"风格画像","来信","截至"})
        for r in self.rows:
            self.assertNotIn(r.text,str(packet))

    def test_voice_is_computed_from_the_writing_not_the_year(self):
        for r in self.rows[:12]:
            r.text = "我觉得这件事有点奇怪🤔"
        agent = PersonalAgent(Daybook(self.rows), self.generate)
        v = agent.query(dict(self.base,action="preview"))
        self.assertEqual(v["style"]["thinking"][0]["name"],"先说直觉")
        self.assertEqual(v["style"]["emoji"],[("🤔",12)])
        self.assertEqual(v["style"]["associations"],[])

    def test_no_unsupported_citations_or_invented_memory(self):
        for text, refs in [("去海边",[1]),("我小时候去过海边",[]),("2030年我在海边",[])]:
            self.generate.return_value=json.dumps(dict(body=text,refs=refs))
            with self.assertRaises(InvalidReply):
                self.send()

    def test_mode_and_time_boundaries_survive_follow_up(self):
        first = self.send()
        follow = dict(parent=first["context"],question="如果天气转晴呢？")
        self.send(**follow)
        packet=json.loads(self.generate.call_args.args[0][1]["content"])
        self.assertEqual(packet["上一轮对话"]["回信"],first["body"])
        self.assertNotIn("原话",packet)
        for kwargs in [dict(mode="memory"),dict(clock="08:12")]:
            with self.assertRaises(UnknownContext):
                self.preview(**follow,**kwargs)
        memory=self.preview(mode="memory",question="今天你在忙什么？")
        self.assertGreater(len(memory["records"]),0)
        with self.assertRaises(ProviderError):
            self.agent.query(dict(self.base,action="send",preview=memory["preview"],use=[]))

    def test_insufficient_style_and_explicit_recall_stay_local(self):
        self.assertEqual(self.preview(clock="07:59")["kind"],"insufficient_style")
        self.assertEqual(self.preview(question="昨天你做了什么？")["kind"],"no_match")
        self.assertEqual(self.preview(question="假如能重来，昨天你会怎么选？")["kind"],"preview")
        with self.assertRaises(ValueError):
            self.agent.query(dict(self.base,action="send",preview=self.preview()["preview"],use=[0]))
        with self.assertRaises(ValueError):
            self.preview(mode="unknown")
        with self.assertRaises(ProviderError):
            self.preview(question="我的密码是什么")
        self.generate.assert_not_called()
