"""Direct retrieval uses only synthetic memories and fake completions here."""
from datetime import datetime
from functools import partial
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from pastme import cloud, openai_api, providers, rag
from pastme.agent import InvalidReply, UnknownContext
from pastme.coverage import LOCAL_TIME
from pastme.daybook import Daybook
from pastme.personal import PersonalAgent
from pastme.profile_source import Turn


def row(when, text, chat="A"):
    t = datetime.fromisoformat("2024-03-"+when).replace(tzinfo=LOCAL_TIME)
    return Turn(t, chat, chat+when, text)


class FactualRetrievalTests(TestCase):
    def setUp(self):
        self.rows = [
            row("02 16:05", "我昨天想试试手工咖啡"),
            row("03 08:05", "我想周末去看星星"),
            row("03 08:06", "望远镜密码不要传"),
            row("03 08:07", "望远镜写进我的简历"),
            row("03 08:08", "我想观测月球", "B"),
            row("03 08:09:59", "我想买这个望远镜"),
            row("03 08:10", "后来我买了蓝色望远镜"),
        ]
        self.writer = Mock(return_value='{"body":"我还在看望远镜呢","refs":[1]}')
        self.builder = Mock(side_effect=AssertionError("unexpected model call"))
        self.agent = PersonalAgent(Daybook(self.rows), self.writer, portrait_model=self.builder)
        self.req = dict(date="2024-03-03", clock="08:09", question="今天想买什么望远镜？",
                        mode="voice", action="profile")

    def ask(self, **changes):
        return self.send(self.agent, changes)

    def send(self,agent,changes=None):
        args = {**self.req, **(changes or {})}
        snapshot = agent.query(dict(action="portrait",date=args["date"],clock=args["clock"]))
        args.setdefault("portraitId",snapshot["id"])
        return agent.query(args)

    def packet(self):
        return json.loads(self.writer.call_args.args[0][1]["content"])

    def test_citations_are_bound_to_local_records(self):
        result = self.ask()
        self.writer.assert_called_once()
        self.builder.assert_not_called()
        self.assertEqual(result["engine"], "profile")
        self.assertEqual(result["retrieval"], "lexical")
        self.assertEqual(result["sources"], result["evidence"][:1])
        self.assertEqual([m["at"] for m in result["evidence"]], ["08:09","08:05"])
        sent = self.packet()
        self.assertEqual(set(sent), {"截至","来信","检索原话","情境","表达样例","时点画像"})
        self.assertEqual(sent["检索原话"], [dict(r,编号=i) for i,r in enumerate(result["evidence"],1)])
        self.assertNotIn("买了蓝色",str(sent))
        sliced=PersonalAgent(Daybook(self.rows[:-1]),self.writer)
        self.assertEqual(result["evidence"], self.send(sliced)["evidence"])

    def test_one_semantic_lookup_scoped_before_scoring_and_top_eight_preserved(self):
        rows = [row(f"03 07:{i:02d}", f"想拍这个天体第{i}张照片",str(i)) for i in range(18)]
        index = Mock()
        index.scores.return_value = {}
        agent = PersonalAgent(Daybook(rows), self.writer, index_factory=lambda items:index)
        result = self.send(agent, dict(clock="07:13",question="今天想拍什么天体？"))
        direct=[c for c in index.scores.call_args_list if c.args[0]=="今天想拍什么天体？"]
        self.assertTrue(direct)
        self.assertEqual(len(direct[0].args[1]),14)
        self.assertTrue(all(m.stamp.minute<=13 for c in index.scores.call_args_list for m in c.args[1]))
        self.assertEqual(len(result["evidence"]),rag.LIMIT)
        self.assertEqual(result["retrieval"],"hybrid")
        self.writer.assert_called_once()

    def test_local_review_rechecks_request_and_remembers_omissions(self):
        plan = self.ask(action="profile_preview")
        self.writer.assert_not_called()
        for changes in [dict(question="今天想买望远镜？"),dict(clock="08:08")]:
            with self.assertRaisesRegex(cloud.ProviderError,"stale_preview"):
                self.ask(preview=plan["preview"],use=[0],**changes)
        for bad in (dict(preview=plan["preview"]),dict(use=[]),
                    dict(preview=plan["preview"],use=[False]),dict(preview=plan["preview"],use=[2]),
                    dict(portraitId=""),dict(offerExamples=True),dict(mode="memory")):
            with self.assertRaises(ValueError):
                self.ask(**bad)
        self.writer.assert_not_called()
        first = self.ask(preview=plan["preview"],use=[0])
        self.assertEqual(first["evidence"],plan["records"][:1])
        self.assertNotIn("星星",str(self.packet()))
        self.ask(parent=first["context"],question="能多说一些吗？")
        self.assertEqual(self.packet()["展开话题"],self.req["question"])
        self.assertNotIn("星星",str(self.packet()))
        self.assertEqual(self.packet()["上一轮对话"]["回信"],first["body"])
        self.assertEqual(self.writer.call_count,2)

    def test_time_and_engine_bound_handles_and_four_turn_window(self):
        handle = self.ask()["context"]
        for changes in [dict(clock="08:10"),dict(mode="memory",action="preview")]:
            with self.assertRaises(UnknownContext):
                self.ask(parent=handle, **changes)
        self.writer.return_value='{"body":"嗯嗯","refs":[]}'
        for _ in range(5):
            handle = self.ask(question="哈哈哈加油",parent=handle)["context"]
        packet = self.packet()
        self.assertEqual(packet["检索原话"],[])
        self.assertEqual(len(packet["较早对话"]),3)
        self.assertNotIn("望远镜",str(packet))
        self.assertEqual(self.ask(action="profile_preview")["contextTurns"],0)

    def test_elaboration_uses_recent_topic_citations_without_searching_generated_text(self):
        rows = [row("02 07:01","今天想选一幅水彩画"),
                row("03 07:02","我在做光学测试，用的是 XZQ 设备"),
                row("03 07:03","XZQ 的反射镜还没对齐"),
                row("03 08:10","XZQ 已经完全修好了")]
        index = Mock()
        index.scores.return_value = {}
        agent = PersonalAgent(Daybook(rows), self.writer, index_factory=lambda _:index)
        self.writer.return_value='{"body":"我在画画","refs":[1]}'
        first=self.send(agent,dict(question="昨天画什么水彩画？"))
        self.writer.return_value='{"body":"在研究光学，可能在校准仪器","refs":[1]}'
        second=self.send(agent,dict(question="光学测试呢？",parent=first["context"]))
        self.writer.return_value='{"body":"反射镜还没对齐","refs":[2]}'
        follow=self.send(agent,dict(question="举个例子",parent=second["context"]))
        probe=next(c.args[0] for c in index.scores.call_args_list if c.args[0].startswith("光学测试呢？ "))
        self.assertIn("XZQ",probe)
        self.assertNotIn("校准仪器",probe)
        self.assertNotIn("水彩画",probe)
        self.assertEqual(self.packet()["本轮中已经引用过的编号"],[1])
        self.assertEqual(follow["sources"][0]["at"],"07:03")
        self.assertNotIn("修好了",str(self.packet()))

    def test_predicted_choices_can_be_uncited_even_if_evidence_was_retrieved(self):
        self.writer.return_value = '{"body":"我会选 A","refs":[]}'
        for q in ("望远镜选 A 还是 B？", "假如只能选一个，你怎么接话？", "哈哈加油！"):
            answer=self.ask(question=q)
            self.assertEqual((answer["kind"],answer["body"],answer["sources"]),("model","我会选 A",[]))
        self.assertEqual(self.writer.call_count,3)
        self.assertEqual(self.packet()["检索原话"],[])

    def test_invalid_output_never_becomes_context(self):
        for bad in ["broken",{},{"body":" ","refs":[]},{"body":"我看过","refs":[3]},
                    {"body":"看看","refs":[True]},{"body":"我的密码","refs":[1]},
                    {"body":"收到","refs":[0]},{"body":"□","refs":[]}]:
            self.writer.return_value = json.dumps(bad)
            with self.assertRaises(InvalidReply):
                self.ask()
        self.assertFalse(self.agent.contexts)
        with self.assertRaisesRegex(cloud.ProviderError,"sensitive_input"):
            self.ask(question="我以前的密码")
        self.assertEqual(self.writer.call_count,8)

    def test_all_providers_use_one_simple_reply_contract(self):
        for provider in ("openai","deepseek","qwen"):
            config=providers.configure(provider)
            writer=partial(openai_api.personal_completion,config)
            agent=PersonalAgent(Daybook(self.rows),writer)
            with patch.object(cloud,"chat",return_value='{"body":"我想买望远镜","refs":[1]}') as send, \
                    patch.object(openai_api,"read_key",return_value="test"):
                answer=self.send(agent)
            send.assert_called_once()
            data=send.call_args.args[1]
            self.assertTrue(answer["sources"])
            if provider=="openai":
                self.assertEqual(data["response_format"],openai_api.REPLY_FORMAT)
            else:
                self.assertIn("refs",data["messages"][0]["content"])
                self.assertEqual(data["messages"][0]["role"],"system")
