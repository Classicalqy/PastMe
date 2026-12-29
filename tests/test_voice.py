"""Style transfer must be possible without retrieving matching memories."""

from datetime import datetime, timedelta
import json
from unittest import TestCase
from unittest.mock import Mock

from pastme import voice
from pastme.agent import InvalidReply, UnknownContext
from pastme.cloud import ProviderError
from pastme.coverage import LOCAL_TIME
from pastme.daybook import Daybook
from pastme.personal import PersonalAgent
from pastme.profile_source import Turn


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

    def request(self, **overrides):
        args={**self.base, **overrides}
        snap=self.agent.query(dict(date=args["date"],clock=args["clock"],action="portrait"))
        return dict(args,portraitId=snap["id"])

    def preview(self, **overrides):
        args=self.request(**overrides)
        return self.agent.query(dict(args,action="preview" if args["mode"]=="memory" else "profile_preview"))

    def send(self, **overrides):
        preview=self.preview(**overrides)
        return self.agent.query(dict(self.request(**overrides),action="profile",preview=preview["preview"],use=[]))

    def test_unknown_question_requires_no_quotes_or_topic_match(self):
        v = self.preview()
        self.assertEqual(v["records"],[])
        self.assertEqual(v["mode"],"voice")
        self.generate.assert_not_called()
        self.assertNotIn("选电影",str(v))
        style=voice.describe(self.rows[:12]+[self.rows[12]])
        self.assertEqual(style["sample"],13)
        self.assertEqual(style["followups"],11)
        self.assertEqual(style["thinking"][0]["name"],"先找做法")
        self.assertIn("说话习惯",str(v["background"]))
        result = self.send()
        self.assertEqual((result["mode"],result["sources"]), ("voice",[]))
        packet = json.loads(self.generate.call_args.args[0][1]["content"])
        self.assertEqual(set(packet),{"时点画像","来信","截至","表达样例","检索原话","情境"})
        for r in self.rows:
            self.assertNotIn(r.text,str(packet))

    def test_voice_is_computed_from_the_writing_not_the_year(self):
        for r in self.rows[:12]:
            r.text = "我觉得这件事有点奇怪🤔"
        style=voice.describe(self.rows[:12])
        self.assertEqual(style["thinking"][0]["name"],"先说直觉")
        self.assertEqual(style["emoji"],[("🤔",12)])

    def test_cannot_cite_unselected_evidence(self):
        self.generate.return_value=json.dumps(dict(body="去海边",refs=[1]))
        with self.assertRaises(InvalidReply):
            self.send()

    def test_mode_and_time_boundaries_survive_follow_up(self):
        first = self.send()
        follow = dict(parent=first["context"],question="如果天气转晴呢？")
        self.send(**follow)
        packet=json.loads(self.generate.call_args.args[0][1]["content"])
        self.assertEqual(packet["上一轮对话"]["回信"],first["body"])
        self.assertEqual(packet["检索原话"],[])
        for kwargs in [dict(mode="memory"),dict(clock="08:12")]:
            with self.assertRaises(UnknownContext):
                self.preview(**follow,**kwargs)
        memory=self.preview(mode="memory",question="今天你在忙什么？")
        self.assertGreater(len(memory["records"]),0)
        with self.assertRaises(ProviderError):
            self.agent.query(dict(self.request(),action="profile",preview=memory["preview"],use=[]))

    def test_sparse_profile_and_explicit_recall_stay_local(self):
        self.assertEqual(self.preview(clock="07:59")["kind"],"preview")
        self.assertEqual(self.preview(mode="memory",question="昨天你做了什么？")["kind"],"no_match")
        self.assertEqual(self.preview(question="假如能重来，昨天你会怎么选？")["kind"],"preview")
        with self.assertRaises(ValueError):
            self.agent.query(dict(self.request(),action="profile",preview=self.preview()["preview"],use=[0]))
        with self.assertRaises(ValueError):
            self.preview(mode="unknown")
        with self.assertRaises(ProviderError):
            self.preview(question="我的密码是什么")
        self.generate.assert_not_called()
