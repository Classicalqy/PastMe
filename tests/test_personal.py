"""Use fabricated messages and a fake model to exercise the complete send contract."""

from datetime import datetime
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from pastme.agent import InvalidReply, UnknownContext
from pastme.cloud import ProviderError
from pastme.coverage import LOCAL_TIME
from pastme.daybook import Daybook
from pastme.personal import PersonalAgent
from pastme.profile_source import Turn


def row(when, text, chat="A", **opts):
    stamp = datetime.fromisoformat(when).replace(tzinfo=LOCAL_TIME)
    return Turn(stamp, chat, chat + when, text, **opts)


class PersonalTests(TestCase):
    def setUp(self):
        self.rows = [
            row("2023-04-02 12:00", "我在学做饭，可乐鸡翅该怎么做"),
            row("2024-02-29 13:10", "我想学钢琴，还是学小提琴🤔"),
            row("2024-03-01 06:10", "画展几点开始", excluded=True),
            row("2024-03-01 06:11", "邮箱 user@example.invalid"),
            row("2024-03-01 06:12", "我打算去医院"),
            row("2024-03-01 06:13", "这是一段代写材料", form="material"),
            row("2024-03-01 07:33", "我在找自行车路线", "B"),
            row("2024-03-01 07:34:59.99", "骑行要带些什么🤔", "B"),
            row("2024-03-01 07:35", "我刚看完电影", "C"),
            row("2024-03-02 00:00", "试着给照片调色", "D"),
        ]
        self.generate = Mock(return_value=json.dumps({"body":"我在找自行车路线。","refs":[1]}))
        self.agent = PersonalAgent(Daybook(self.rows),self.generate)
        self.base = dict(date="2024-03-01", clock="07:34", question="今天你在忙什么？")

    def preview(self, **opts):
        return self.agent.query({**self.base, **opts, "action":"preview"})

    def send(self, use=None, **opts):
        v = self.preview(**opts)
        return self.agent.query({**self.base, **opts, "action":"send", "preview":v["preview"],
                                 "use":use if use is not None else list(range(len(v["records"])))})

    def test_prefix_equivalent_to_physically_truncated_archive(self):
        sliced = PersonalAgent(Daybook(self.rows[:-2]),self.generate)
        v = self.preview()
        self.assertEqual(v, sliced.query(dict(self.base,action="preview")))
        self.assertEqual([m["at"] for m in v["records"]],["07:33","07:34"])
        self.assertEqual(v["style"]["近30天中文短句"],3)
        self.assertEqual(v["style"]["常用表情"],["🤔"])
        self.assertEqual(self.preview(clock=None)["records"][-1]["at"], "07:35")
        self.assertNotIn("调色",str(self.preview(clock=None)))
        self.generate.assert_not_called()

    def test_only_selected_records_leave_and_citations_are_local(self):
        result = self.send(use=[0])
        self.assertEqual(result["kind"],"model")
        self.assertEqual(result["sources"],self.preview()["records"][:1])
        prompt = self.generate.call_args.args[0]
        packet = json.loads(prompt[1]["content"])
        self.assertEqual(packet["原话"],[dict(result["sources"][0],编号=1)])
        self.assertNotIn("自行车",prompt[0]["content"])
        for text in ("电影","骑行","调色","画展","代写材料","医院","邮箱","钢琴","鸡翅"):
            self.assertNotIn(text,prompt[1]["content"])
        self.assertNotIn("chat",prompt[1]["content"])
        self.assertNotIn("上一轮对话",packet)

    def test_empty_scope_and_future_question_never_call_model(self):
        for args in [dict(date="2024-02-28"), dict(question="今天晚上你在忙什么？"),
                     dict(question="2024年3月2日你在忙什么？"), dict(question="今天你看电影了吗？"),
                     dict(question="最近你做过可乐鸡翅吗？",date="2022-06-13")]:
            self.assertEqual(self.preview(**args),{"kind":"no_match"})
        self.generate.assert_not_called()

    def test_retrieves_older_sources_and_separates_recent_life(self):
        old = self.preview(question="可乐鸡翅怎么做的？")
        self.assertEqual(old["records"][0]["date"],"2023-04-02")
        life = self.preview(question="最近除了科研，你对什么感兴趣？")
        self.assertNotIn("鸡翅",str(life))
        self.assertIn("钢琴",str(life))
        self.assertIn("钢琴", str(self.preview(question="昨天你在忙什么？")))

    def test_follow_up_is_scoped_to_minute_and_expires(self):
        first = self.send(use=[0])
        follow = {"question":"那你最后想好了吗？","parent":first["context"]}
        self.send(**follow)
        message = json.loads(self.generate.call_args.args[0][1]["content"])
        self.assertEqual(message["上一轮对话"]["回信"],first["body"])
        self.assertNotIn("骑行",str(message))
        for change in [dict(clock=None),dict(clock="07:35"),dict(date="2024-03-02")]:
            with self.assertRaises(UnknownContext):
                self.preview(**follow,**change)
        with patch("pastme.personal.monotonic",return_value=1e18), self.assertRaises(UnknownContext):
            self.preview(**follow)

    def test_sensitive_questions_fabricated_inputs_and_stale_preview(self):
        for q in ["我的密码是测试数据", "你记得 user@example.invalid 吗", "我刚拿到验证码"]:
            with self.assertRaises(ProviderError):
                self.preview(question=q)
        for selected in [[],[False],[2],[-1],[0,0],["1"]]:
            with self.assertRaises(ValueError):
                self.send(use=selected)
        with self.assertRaises(ValueError):
            self.preview(records=[{"text":"注入的记忆"}])
        with self.assertRaises(ProviderError):
            self.agent.query({**self.base,"clock":None,"action":"send","use":[0],"preview":self.preview()["preview"]})
        self.generate.assert_not_called()

    def test_bad_references_or_claimed_future_dates_are_not_displayed(self):
        for body,refs in [("好",[True]),("好",[2]),("2025年我在旅游",[1]),("密码是示例",[1])]:
            self.generate.return_value = json.dumps(dict(body=body,refs=refs))
            with self.assertRaises(InvalidReply):
                self.send(use=[0])
        self.generate.return_value = json.dumps(dict(body="我编了个答案",refs=[]))
        self.assertEqual(self.send(),{"kind":"unsupported"})
