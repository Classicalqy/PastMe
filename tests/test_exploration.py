"""No API calls. Synthetic records exercise the same preview and model boundaries as the UI."""

from datetime import datetime, timedelta
from itertools import product
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from pastme import exploration as ex, openai_api
from pastme.agent import InvalidReply, UnknownContext
from pastme.cloud import ProviderError
from pastme.coverage import LOCAL_TIME
from pastme.daybook import Daybook
from pastme.personal import PersonalAgent
from pastme.profile_source import Turn


def query(text, days=30, around=0):
    return dict(query=text, days=days, around=around)


def fact(topic="光学", detail="我在写光学实验报告", refs=(1,), relevant=True):
    return dict(topic=topic, detail=detail, kind="明确表达", refs=list(refs), relevant=relevant)


def packet(call):
    return json.loads(call.args[0][1]["content"])


class ExplorationTests(TestCase):
    def setUp(self):
        self.when = datetime(2025, 6, 10, 12, 0, tzinfo=LOCAL_TIME)
        records = [
            (0, "A", "我在写光学实验报告，想解释干涉条纹"),
            (-4, "A", "换了薄膜以后条纹的间距会怎么变"),
            (-20, "B", "我想周末去学小提琴"),
            (-30, "C", "我在处理胶片照片"),
            (-31, "A", "验证码是保密内容"),
            (-32, "A", "这条材料不能在记忆里出现"),
            (-33, "A", "这条记录选择排除"),
            (-50000, "A", "我以前在写力学实验报告"),
            (1, "A", "我其实没有上过光学课"),
        ]
        self.book = Daybook([Turn(self.when + timedelta(minutes=d), c, str(i), text,
                                  excluded=i==6, **({"form":"material"} if i==5 else {}))
                             for i,(d,c,text) in enumerate(records)])
        self.model = Mock()
        self.reply = Mock(return_value=json.dumps(dict(body="我在写光学实验报告，想搞清楚干涉条纹。", refs=[1])))
        self.agent = PersonalAgent(self.book, self.reply, explore=self.model)
        self.req = dict(mode="voice",date="2025-06-10",clock="12:00",question="这学期在忙些什么？")

    def plan(self, *probes, limit=12, **overrides):
        self.model.return_value = json.dumps(dict(limit=limit,searches=list(probes or [query("实验报告")])))
        return self.agent.query({**self.req, "action":"explore", **overrides})

    def compose(self, view, use=None, profile=None, extra=(), **overrides):
        data = dict(profile=profile if profile is not None else [fact()])
        if not view["exploration"]["added"]:
            data.update(searches=list(extra), limit=4 if extra else 0)
        self.model.return_value = json.dumps(data)
        return self.agent.query({**self.req,"action":"compose","preview":view["preview"],
                                 "use":list(range(len(view["records"]))) if use is None else use,**overrides})

    def test_no_cloud_on_preview_and_no_excerpts_in_planning(self):
        self.agent.query(dict(self.req, action="preview"))
        self.model.assert_not_called()
        self.reply.assert_not_called()
        view = self.plan(query("实验报告"),query("小提琴"))
        self.assertEqual(list(packet(self.model.call_args)), ["截至","来信"])
        self.assertEqual(len(view["records"]),2)
        self.assertIn("光学", view["records"][0]["text"])
        self.assertNotIn("力学",str(view))
        ans = self.compose(view,use=[0])
        self.assertEqual(len(ans["profile"]),1)
        self.assertEqual(ans["profile"][0]["sources"],view["records"][:1])
        self.assertEqual(packet(self.reply.call_args)["当时的画像"][0]["refs"],[1])
        self.assertNotIn("周末",str(self.model.call_args))
        self.assertNotIn("周末",str(self.reply.call_args))
        self.assertEqual(self.model.call_count,2)
        self.reply.assert_called_once()

    def test_model_sets_each_round_size_and_only_relevant_quotes_reach_the_writer(self):
        objects = "透镜 棱镜 薄膜 光栅 玻璃 液体 光纤 晶体 光源 滤片".split()
        measures = "色散 吸收 光谱 反射 亮度 强度 透射 偏振".split()
        rows = [Turn(self.when-timedelta(minutes=i), str(i), str(i),
                     f"我在写光学实验报告，想测量{obj}表面{measure}系数的变化")
                for i,(obj,measure) in enumerate(product(objects, measures))]
        rows.append(Turn(self.when+timedelta(minutes=1), "later", "later", "我在写光学实验报告，测量新的数据"))
        agent = PersonalAgent(Daybook(rows), self.reply, explore=self.model)
        snapshot = agent.query(dict(action="portrait", date=self.req["date"], clock=self.req["clock"]))
        self.reply.return_value = json.dumps(dict(body="我在写光学实验报告。",refs=[1]))
        for first, added in [(1,0), (23,3), (48,16)]:
            with self.subTest(first=first,added=added):
                self.model.reset_mock()
                plan = dict(focus=[],limit=first,searches=[query("光学实验报告")])
                review = dict(profile=[fact()],limit=added,searches=[query("测量")] if added else [])
                calls = [plan,review]
                if added:
                    calls.append(dict(profile=[fact(refs=[first+added])]))
                self.model.side_effect = [json.dumps(data) for data in calls]
                result = agent.query(dict(self.req,action="answer",portraitId=snapshot["id"]))
                evidence = result["evidence"]
                self.assertEqual(result["exploration"]["limits"],[first,added] if added else [first])
                self.assertEqual(result["exploration"]["added"],added)
                self.assertEqual(len(evidence),first+added)
                self.assertEqual(len({r["text"] for r in evidence}),first+added)
                self.assertNotIn("新的数据",str(evidence))
                self.assertEqual(len(packet(self.model.call_args_list[1])["原话"]),first)
                self.assertEqual(len(packet(self.model.call_args)["原话"]),first+added)
                self.assertEqual(result["sources"],evidence[-1:])
                self.assertEqual(len(packet(self.reply.call_args)["原话"]),1)
                self.assertEqual(self.model.call_count,len(calls))

    def test_review_mode_enforces_one_shared_limit_across_queries_and_skips_unchecked_quotes(self):
        view = self.plan(query("实验报告"),query("小提琴"),query("胶片"),limit=2)
        self.assertEqual(view["exploration"]["limits"],[2])
        self.assertEqual(len(view["records"]),2)
        self.model.return_value = json.dumps(dict(profile=[fact()],limit=1,
            searches=[query("小提琴"),query("薄膜"),query("胶片")]))
        more = self.agent.query(dict(self.req,action="compose",preview=view["preview"],use=[0]))
        self.assertEqual(more["exploration"]["limits"],[2,1])
        self.assertEqual(more["exploration"]["added"],1)
        self.assertEqual(len(more["records"]),2)
        self.assertNotIn(view["records"][1],more["records"])
        self.assertNotIn("小提琴",str(packet(self.model.call_args)))
        self.reply.assert_not_called()

    def test_model_cannot_override_local_ceilings_or_use_an_invalid_limit(self):
        for limit in [0, -1, True, 3.5, "8", None, 49]:
            with self.subTest(limit=limit), self.assertRaises(InvalidReply):
                self.plan(limit=limit)
        view = self.plan(limit=1)
        for limit in [-1, True, 1.1, "1", None, 17]:
            self.model.return_value = json.dumps(dict(profile=[fact()],searches=[query("薄膜")],limit=limit))
            with self.subTest(limit=limit), self.assertRaises(InvalidReply):
                self.agent.query(dict(self.req,action="compose",preview=view["preview"],use=[0]))
        self.reply.assert_not_called()

    def test_automatic_reply_can_cite_both_an_assignment_and_a_question(self):
        snapshot=self.agent.query(dict(action="portrait",date=self.req["date"],clock=self.req["clock"]))
        self.model.side_effect=[
            json.dumps(dict(focus=[],limit=12,searches=[query("实验报告"),query("薄膜"),query("胶片")])),
            json.dumps(dict(profile=[fact(),dict(fact("薄膜","问过换了薄膜以后条纹的间距会怎么变",[2]),
                                               kind="提问线索"),
                                    fact("摄影","我在处理胶片照片",[3],False)], limit=0,searches=[])),
        ]
        self.reply.return_value=json.dumps(dict(body="我在写光学实验报告，还问过换了薄膜以后条纹间距会怎么变。",refs=[1,2]))
        answer=self.agent.query(dict(self.req,action="answer",portraitId=snapshot["id"]))
        self.assertEqual(len(answer["evidence"]),3)
        self.assertEqual(answer["sources"],answer["evidence"][:2])
        outbound=packet(self.reply.call_args)
        self.assertNotIn("胶片",str(outbound))
        self.assertEqual([item["kind"] for item in outbound["当时的画像"]],["明确表达","提问线索"])
        self.assertEqual(len(answer["exploration"]["rounds"]),1)
        self.assertEqual(self.model.call_count,2)
        self.reply.assert_called_once()

    def test_automatic_reply_stops_without_support_or_when_snapshot_changes(self):
        point=dict(date=self.req["date"],clock=self.req["clock"])
        snapshot=self.agent.query(dict(point,action="portrait"))
        req=dict(self.req,action="answer",portraitId=snapshot["id"])
        plan=json.dumps(dict(focus=[],limit=12,searches=[query("实验报告")]))
        self.model.side_effect=[plan,json.dumps(dict(profile=[],limit=0,searches=[]))]
        self.assertEqual(self.agent.query(req),{"kind":"unsupported"})
        def change_snapshot(*args,**kwargs):
            self.agent.query(dict(point,action="clear_portrait",portraitId=snapshot["id"]))
            return plan
        self.model.side_effect=change_snapshot
        with self.assertRaises(ProviderError) as error:
            self.agent.query(req)
        self.assertEqual(error.exception.code,"stale_portrait")
        self.reply.assert_not_called()
        self.assertFalse(self.agent.contexts)

    def start_chat(self):
        view = self.agent.query(dict(action="portrait",date=self.req["date"],clock=self.req["clock"]))
        req = dict(self.req,action="answer",portraitId=view["id"])
        self.model.side_effect = [
            json.dumps(dict(focus=[],limit=12,searches=[query("实验报告")])),
            json.dumps(dict(profile=[fact()],limit=0,searches=[])),
        ]
        first = self.agent.query(req)
        self.assertEqual(len(first["sources"]),1)
        self.model.reset_mock(side_effect=True)
        self.reply.reset_mock()
        return dict(req,parent=first["context"])

    def test_good_news_and_encouragement_need_no_search_then_details_resume_the_topic(self):
        req = self.start_chat()
        news = "你知道你后来这篇报告能拿到一等奖吗！"
        self.reply.return_value = json.dumps(dict(body="啊，真的能拿一等奖？🤔",refs=[]))
        second = self.agent.query(dict(req,question=news))
        self.assertTrue(second["dialogueOnly"])
        self.assertEqual(second["sources"],[])
        self.assertNotIn("exploration",second)
        self.assertNotIn("evidence",second)
        self.assertIn("光学",packet(self.reply.call_args)["上一轮对话"]["回信"])
        self.reply.return_value = json.dumps(dict(body="哈哈好啊",refs=[]))
        third = self.agent.query(dict(req,parent=second["context"],question="哈哈哈加油"))
        self.assertTrue(third["dialogueOnly"])
        self.assertEqual(third["sources"],[])
        self.assertNotEqual(third["context"],second["context"])
        self.model.assert_not_called()
        self.assertEqual(self.reply.call_count,2)
        for call in self.reply.call_args_list:
            self.assertFalse({"原话","时点画像","当时的画像","近期疑问编号"} & set(packet(call)))
        self.assertEqual(packet(self.reply.call_args)["上一轮对话"],{"来信":news,"回信":second["body"]})
        self.assertEqual(packet(self.reply.call_args)["较早对话"][0]["来信"],req["question"])
        self.model.side_effect = [
            json.dumps(dict(focus=[],limit=12,searches=[query("实验报告")])),
            json.dumps(dict(profile=[fact()],limit=0,searches=[])),
        ]
        self.reply.return_value = json.dumps(dict(body="我在写光学实验报告，想解释干涉条纹。",refs=[1]))
        fourth = self.agent.query(dict(req,parent=third["context"],question="能多说一些吗"))
        self.assertEqual(packet(self.model.call_args_list[0])["要展开的原问题"],req["question"])
        self.assertEqual(packet(self.reply.call_args)["上轮已引用的本轮编号"],[1])
        self.assertEqual(len(fourth["sources"]),1)
        self.assertNotIn("一等奖",str(fourth["evidence"]))

    def test_ambiguous_followup_can_be_classified_by_planner_without_new_evidence(self):
        req = self.start_chat()
        self.model.return_value = json.dumps(dict(focus=[],limit=0,searches=[]))
        self.reply.return_value = json.dumps(dict(body="那我就放心了",refs=[]))
        reply = self.agent.query(dict(req,question="这事已经解决啦，放心吧"))
        self.assertTrue(reply["dialogueOnly"])
        self.assertNotIn("原话",packet(self.reply.call_args))
        self.model.assert_called_once()
        self.reply.assert_called_once()

    def test_dialogue_does_not_bypass_fact_checks_or_context_boundaries(self):
        req = self.start_chat()
        for text in ("哈哈加油，那你当时研究的是什么？","你知道后来项目获奖了吗？",
                     "告诉你，后来得奖了。你还记得那次实验吗？","举个例子"):
            self.model.side_effect = [json.dumps(dict(focus=[],limit=12,searches=[query("实验报告")])),
                                      json.dumps(dict(profile=[],limit=0,searches=[]))]
            self.assertEqual(self.agent.query(dict(req,question=text)),{"kind":"unsupported"})
        self.assertEqual(self.model.call_count,8)
        self.model.return_value = json.dumps(dict(focus=[],limit=0,searches=[]))
        self.model.side_effect = None
        with self.assertRaises(InvalidReply):
            self.agent.query(dict(req,question="那你当时在做什么？"))
        with self.assertRaises(UnknownContext):
            self.agent.query(dict(req,question="谢谢",parent="wrong"))
        with self.assertRaises(ProviderError):
            self.agent.query(dict(req,question="加油",portraitId="stale"))
        with self.assertRaises(ProviderError):
            self.agent.query(dict(req,question="告诉你，后来改了密码"))
        self.reply.assert_not_called()
        for body, refs in [("哈哈好",[1]),("我记得上次就拿过奖",[]),("我在2027年获奖",[])]:
            self.reply.return_value = json.dumps(dict(body=body,refs=refs))
            with self.assertRaises(InvalidReply):
                self.agent.query(dict(req,question="加油！"))
        self.assertEqual(len(self.agent.contexts),1)

    def test_autonomous_second_search_waits_for_review_and_keeps_time_and_omissions(self):
        view = self.plan(query("实验报告"),query("小提琴"))
        more = self.compose(view, [0], extra=[query("条纹间距",around=1),query("小提琴")])
        self.assertEqual(more["kind"],"preview")
        self.assertEqual(more["exploration"]["added"],1)
        self.assertEqual(len(more["records"]),2)
        self.assertIn("薄膜",more["records"][0]["text"])
        for word in ["没有上过","验证码","选择排除","材料不能","周末","胶片"]:
            self.assertNotIn(word,str(more["records"]))
        self.assertNotIn("薄膜",str(self.model.call_args))
        self.reply.assert_not_called()
        answer = self.compose(more,use=[1])
        self.assertEqual(answer["sources"],view["records"][:1])
        self.assertNotIn("薄膜",str(self.model.call_args))
        self.assertNotIn("薄膜",str(self.reply.call_args))
        self.assertEqual(self.model.call_count,3)
        self.reply.assert_called_once()
        follow = self.plan(query("小提琴"),query("薄膜"),question="举个例子",parent=answer["context"])
        self.assertNotIn("周末",str(follow["records"]))
        self.assertNotIn("薄膜",str(follow["records"]))

    def test_empty_conversation_search_reuses_model_query_across_threads(self):
        view = self.plan(query("小提琴"))
        more = self.compose(view,profile=[],extra=[query("实验报告",around=1)])
        self.assertIn("光学",more["records"][0]["text"])
        self.assertFalse(more["exploration"]["rounds"][1][0]["nearby"])
        self.reply.assert_not_called()
        answer = self.compose(more)
        self.assertEqual(answer["kind"],"model")
        self.assertEqual(answer["sources"],more["records"][:1])

    def test_profile_is_broader_than_the_answer_and_rechecked_on_followup(self):
        view = self.plan(query("小提琴"),query("实验报告"))
        profile = [fact("爱好","我想周末去学小提琴",relevant=False),fact(refs=[2])]
        ans = self.compose(view,profile=profile)
        self.assertEqual(len(ans["profile"]),2)
        self.assertNotIn("小提琴",str(packet(self.reply.call_args)))
        self.assertEqual(ans["sources"],view["records"][1:])
        self.assertEqual(packet(self.reply.call_args)["当时的画像"][0]["refs"],[1])
        follow = dict(question="举个例子",parent=ans["context"])
        more = self.plan(query("胶片"),**follow)
        planning = packet(self.model.call_args)
        self.assertIn("上一轮对话",planning)
        self.assertNotIn("小提琴",str(planning))
        self.assertIn("小提琴",str(more["records"]))
        self.assertEqual(more["expandedFrom"], self.req["question"])
        use = [i for i,m in enumerate(more["records"]) if "光学" in m["text"]]
        self.compose(more,use=use,**follow)
        self.assertEqual(len(packet(self.model.call_args)["上轮画像"]),1)
        self.assertNotIn("小提琴",str(packet(self.model.call_args)))
        with self.assertRaises(UnknownContext):
            self.plan(clock="12:01",**follow)

    def test_preview_binding_expiry_and_invalid_actions(self):
        v = self.plan()
        for mutation in [dict(clock="12:01"),dict(question="换个问题"),dict(preview="missing")]:
            with self.assertRaises(ProviderError) as err:
                self.compose(v, **mutation)
            self.assertEqual(err.exception.code,"stale_preview")
        for mutation in [dict(use=[]),dict(use=[True]),dict(use=[0,0]),dict(use=[1]),
                         dict(mode="memory"),dict(offerExamples=True),dict(profileFromBrowser=[])]:
            with self.assertRaises(ValueError):
                self.compose(v,**mutation)
        with patch("pastme.personal.monotonic", return_value=1e18), self.assertRaises(ProviderError):
            self.compose(v)
        with self.assertRaises(ProviderError):
            self.plan(question="我的密码是什么")
        self.assertEqual(self.plan(date="2020-01-01"),{"kind":"no_match"})
        self.assertEqual(self.plan(question="2025年6月11日做了什么"),{"kind":"no_match"})
        self.model.assert_called_once()
        self.reply.assert_not_called()

    def test_no_fabricated_or_irrelevant_evidence_in_answers(self):
        view = self.plan()
        for row in [fact(refs=[True]),fact(refs=[2]),fact(refs=[]),fact(detail="我的密码"),
                    dict(fact(),kind="已经证实"),dict(fact(),relevant="yes")]:
            with self.assertRaises(InvalidReply):
                self.compose(view,profile=[row])
        for row in [fact(detail="我在拍摄海豚"),fact(detail="2026年在写光学实验报告"),fact(relevant=False)]:
            self.assertEqual(self.compose(view,profile=[row]),{"kind":"unsupported"})
        self.reply.assert_not_called()
        self.reply.return_value = json.dumps(dict(body="我当时应该在做些有意思的事",refs=[1]))
        self.assertEqual(self.compose(view),{"kind":"unsupported"})

    def test_untrusted_search_output_does_not_grant_access(self):
        for searches in [[query("实验",around=1)], [query("访问 https://invalid")], [query("实验",days=-1)],
                         [query("实验",days=True)], [query("实验")]*7, [dict(query("实验"),path="x")]]:
            with self.assertRaises(InvalidReply):
                self.plan(*searches)
        self.reply.assert_not_called()

    def test_semantic_search_without_word_match_and_bounded_candidates(self):
        items = [m for m in self.agent.items if m.stamp<=self.when]
        index = Mock()
        index.scores.side_effect = lambda _,pool:{m:.82 if "报告" in m.text else .30 for m in pool}
        found = ex.retrieve([ex.Search("画布",0)],items,self.when+timedelta(minutes=1),index,1)
        self.assertEqual(len(found),1)
        self.assertIn("光学",found[0].text)
        self.assertNotIn("画布",found[0].text)
        self.assertEqual(len(ex.retrieve([ex.Search("实验报告",0)],items,
                                         self.when+timedelta(minutes=1),None,10)),2)

    @patch("pastme.openai_api.read_key",return_value="offline")
    @patch("pastme.cloud.chat")
    def test_model_transport_uses_its_own_strict_schema(self, chat, _key):
        from functools import partial
        self.agent.explore = partial(openai_api.structured,openai_api.MODELS[0])
        chat.return_value = json.dumps(dict(limit=5,searches=[query("实验报告")]))
        self.plan()
        body = chat.call_args.args[1]
        self.assertFalse(body["store"])
        self.assertEqual(body["response_format"]["json_schema"]["name"],"plan_search")
        self.assertTrue(body["response_format"]["json_schema"]["strict"])
        schema = body["response_format"]["json_schema"]["schema"]
        self.assertIn("limit",schema["required"])
        self.assertEqual(schema["properties"]["limit"],dict(type="integer",minimum=1,maximum=48))
        self.assertNotIn("自然回应来信",str(body["messages"]))
        self.assertNotIn("光学",str(body["messages"]))
