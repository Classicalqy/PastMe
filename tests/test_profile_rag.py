"""Only synthetic archives and model responses are used here."""
from datetime import datetime, timedelta
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from pastme import profile_rag, rag
from pastme.agent import InvalidReply, UnknownContext
from pastme.cloud import ProviderError
from pastme.coverage import LOCAL_TIME
from pastme.daybook import Daybook
from pastme.personal import PersonalAgent
from pastme.profile_source import Turn
from pastme.recall import Item


class ProfileChatTests(TestCase):
    def setUp(self):
        self.now = datetime(2025,6,10,12,0,59,tzinfo=LOCAL_TIME)
        self.point = dict(date="2025-06-10",clock="12:00")
        self.question = "换一种观测方案，你会怎么选？"
        self.rows = [
            Turn(self.now, "A", "a", "我在测试望远镜的稳定性"),
            Turn(self.now-timedelta(days=41), "B", "b", "我的目标是拍到月食最暗的几分钟"),
            Turn(self.now-timedelta(days=3), "C", "c", "我更喜欢靠窗的座位"),
            Turn(self.now-timedelta(days=2), "D", "d", "我选便宜一点的火车票"),
            Turn(self.now-timedelta(days=1), "E", "e", "我的密码在抽屉里"),
            Turn(self.now+timedelta(seconds=1), "A", "f", "月食拍摄已经成功了"),
        ]
        self.writer = Mock(return_value='{"body":"我会先试试稳定性","refs":[]}')
        self.builder = Mock()
        self.agent = PersonalAgent(Daybook(self.rows), self.writer, portrait_model=self.builder)
        self.local = self.agent.query(dict(self.point,action="portrait"))

    def build(self, skip=()):
        def position(word):
            return next(i for i,m in enumerate(self.local["records"]) if word in m["text"])
        use = [i for i in self.local["use"] if i not in {position(w) for w in skip}]
        notes = []
        for marker,area,topic,detail in [
            ("稳定性","研究与项目","观测方案","在测试望远镜的稳定性"),
            ("月食","规划与选择","观测目标","想拍到月食最暗的几分钟"),
            ("靠窗","兴趣与日常","座位偏好","更喜欢靠窗的座位")]:
            if position(marker) in use:
                notes.append(dict(area=area,topic=topic,detail=detail,kind="明确表达",
                                  refs=[1+use.index(position(marker))]))
        self.builder.return_value = json.dumps(dict(notes=notes,events=[],choices=[]))
        self.built = self.agent.query(dict(self.point,action="build_portrait",portraitId=self.local["id"],use=use))
        self.assertEqual(len(self.built["notes"]),len(notes))
        self.builder.side_effect=AssertionError("unexpected planner or additional portrait")
        return self.built

    def ask(self, **overrides):
        args=dict(self.point,mode="voice",question=self.question,action="profile",
                  portraitId=getattr(self,"built",self.local)["id"])
        return self.agent.query({**args,**overrides})

    def packet(self):
        return json.loads(self.writer.call_args.args[0][1]["content"])

    def test_one_snapshot_one_call_per_turn_no_planner_and_full_profile_influence(self):
        view=self.build()
        result=self.ask(question="你在测试望远镜的什么？")
        sent=self.packet()
        self.assertEqual((result["engine"],result["portraitId"]),("profile",view["id"]))
        self.assertIn("望远镜",str(sent["检索原话"]))
        # A goal from a different conversation survives even when the original
        # question contains none of its terms.
        self.assertIn("月食",str(sent["时点画像"]))
        self.assertEqual(sent["时点画像"],result["background"])
        self.assertTrue(all(set(h)=={"area","topic","detail","kind","date"} for h in result["background"]))
        self.assertTrue(all(m["date"]+m["at"]<="2025-06-1012:00" for m in result["evidence"]+result["examples"]))
        self.assertNotIn("成功了",str(sent))
        self.assertNotIn("密码",str(sent))
        self.assertNotIn(view["id"],str(sent))
        self.assertNotIn("原话",sent)
        self.assertTrue(self.ask(parent=result["context"],question="那下一步呢？")["body"])
        self.assertEqual(self.packet()["上一轮对话"]["回信"],result["body"])
        self.assertEqual(self.agent.query(dict(self.point,action="portrait")),view)
        self.assertEqual(self.writer.call_count,2)
        self.builder.assert_called_once()

    def test_profile_adds_a_goal_quote_while_preserving_the_best_direct_hits(self):
        self.build()
        self.writer.return_value='{"body":"我想拍到月食","refs":[1]}'
        with patch.object(rag,"retrieve",return_value=()):
            r=self.ask(question="下一步的目标是什么？")
        self.assertIn("月食",r["sources"][0]["text"])
        self.assertEqual(r["sources"],r["evidence"][:1])
        self.assertNotIn("靠窗",str(r["evidence"]))
        self.assertEqual(self.packet()["检索原话"][0]["编号"],1)
        self.assertNotIn("编号",str(self.packet()["时点画像"]))
        self.assertTrue(all("编号" not in e for e in self.packet()["表达样例"]))
        direct=tuple(Item.from_row(
            Turn(self.now,str(i),str(i),"望远镜参数对比"+str(i)),(),"望远镜参数对比"+str(i)) for i in range(8))
        with patch.object(rag,"retrieve",return_value=direct):
            r=self.ask(question="下一步的目标是什么？")
        self.assertEqual(r["evidence"][:5],[m.public() for m in direct[:5]])
        self.assertEqual(len(r["evidence"]),8)
        self.assertIn("月食",str(r["evidence"]))

    def test_social_and_hypothetical_turns_do_not_require_any_facts(self):
        self.build()
        r=self.ask(question="哈哈哈加油")
        self.assertEqual(r["evidence"],[])
        self.assertNotIn("月食",str(self.packet()))
        self.assertEqual(r["sources"],[])
        self.assertEqual(r["kind"],"model")
        with patch.object(rag,"retrieve",return_value=()):
            r=self.ask(question="今天晚上如果只能选一个，你怎么选？")
        self.assertEqual(r["evidence"],[])
        self.assertTrue(r["examples"])
        self.assertTrue(r["background"])
        self.assertEqual(self.writer.call_count,2)

    def test_local_previews_are_bound_to_engine_and_snapshot_and_never_bill(self):
        self.assertTrue(self.ask(action="profile_preview")["background"])
        self.writer.assert_not_called()
        self.builder.assert_not_called()
        for bad in (dict(portraitId=None),dict(mode="memory"),dict(offerExamples=True),
                    dict(background=[]),dict(useExamples=[]),dict(action="dual"),dict(action="rag")):
            with self.assertRaises(ValueError):
                self.ask(**bad)
        view=self.build()
        args=dict(self.point,mode="voice",question=self.question)
        strict = self.agent.query(dict(args,mode="memory",action="preview",question="今天在忙什么？"))
        with self.assertRaisesRegex(ProviderError,"stale_preview"):
            self.ask(preview=strict["preview"],use=[])
        with self.assertRaisesRegex(ProviderError,"stale_portrait"):
            self.ask(clock="11:59")
        plan=self.ask(action="profile_preview")
        with self.assertRaisesRegex(ProviderError,"stale_preview"):
            self.ask(preview=plan["preview"],use=[],question="换个问题")
        self.agent.query(dict(self.point,action="clear_portrait",portraitId=view["id"]))
        with self.assertRaisesRegex(ProviderError,"stale_portrait"):
            self.ask(preview=plan["preview"],use=[])
        self.writer.assert_not_called()

    def test_declined_memory_or_example_drops_dependent_background_and_stays_out_of_followups(self):
        self.build()
        q="下一步的目标怎么选？"
        plan=self.ask(action="profile_preview",question=q)
        self.assertIn("月食",str(plan["records"]))
        self.assertIn("靠窗",str(plan["examples"]))
        self.assertTrue(any("月食" in h["detail"] and h["records"] for h in plan["background"]))
        self.assertTrue(any("靠窗" in h["detail"] and h["examples"] for h in plan["background"]))
        r=self.ask(question=q,preview=plan["preview"],use=[],useExamples=[])
        self.assertFalse(r["examples"] or r["evidence"])
        self.assertNotIn("月食",str(self.packet()))
        self.assertNotIn("靠窗",str(self.packet()))
        self.ask(parent=r["context"],question="再多说一些")
        for word in ("月食","靠窗"):
            self.assertNotIn(word,str(self.packet()))

    def test_portrait_exclusions_apply_to_all_three_channels(self):
        self.build(skip=("靠窗","月食"))
        r=self.ask()
        for word in ("靠窗","月食"):
            self.assertNotIn(word,str(r))
            self.assertNotIn(word,str(self.packet()))

    def test_retired_chat_routes_rejected_before_any_model_call(self):
        for action in ("dual","dual_preview","rag","rag_preview","answer","explore","compose",
                       "preview","send","full","full_preview"):
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.ask(action=action)
        self.writer.assert_not_called()
        self.builder.assert_not_called()

    def test_no_citing_background_and_strict_recall_cannot_reuse_parent(self):
        self.build()
        self.writer.return_value='{"body":"不能把画像的条目当引用","refs":[1]}'
        with self.assertRaises(InvalidReply):
            self.ask(question="哈哈")
        self.writer.return_value='{"body":"好呀","refs":[]}'
        handle=self.ask()["context"]
        with self.assertRaises(UnknownContext):
            self.ask(action="preview",mode="memory",parent=handle)
        self.assertEqual(self.writer.call_count,2)

    def test_clear_during_generation_invalidates_reply_and_context(self):
        snapshot=self.build()
        def clear(_messages):
            self.agent.query(dict(self.point, action="clear_portrait", portraitId=snapshot["id"]))
            return '{"body":"我会先试试稳定性","refs":[]}'
        self.writer.side_effect=clear
        with self.assertRaisesRegex(ProviderError,"stale_portrait"):
            self.ask()
        self.assertFalse(self.agent.contexts)

    def test_local_mode_uses_real_samples_and_survives_sparse_records(self):
        r=self.ask()
        self.assertTrue(r["examples"])
        self.assertLessEqual(len(r["examples"]),5)
        self.assertLessEqual(len(r["background"]),profile_rag.MAX_HINTS)
        self.assertTrue(all(h["kind"]=="本机归类" for h in r["background"]))
        self.assertEqual(self.packet()["时点画像"],r["background"])
        self.assertNotIn("月食最暗",str(r["background"]))
        self.builder.assert_not_called()
        point=dict(date="1999-05-06",clock=None)
        view=self.agent.query(dict(point,action="portrait"))
        r=self.ask(**point,portraitId=view["id"])
        self.assertEqual((r["background"],r["examples"],r["evidence"]),([],[],[]))
        self.assertEqual(r["kind"],"model")
