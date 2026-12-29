"""End-to-end personal chat with a small, entirely fictional archive."""

from datetime import datetime, timedelta
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from pastme import episodes, grounding, openai_api
from pastme.agent import InvalidReply
from pastme.coverage import LOCAL_TIME
from pastme.daybook import Daybook
from pastme.personal import PersonalAgent, decode
from pastme.profile_source import Turn

NOW = datetime(2025,5,28,20,0,tzinfo=LOCAL_TIME)
SCOPE = "我在写微型望远镜的论文，比较不同镜头的成像质量"
COLOR = "微型望远镜图像边缘偏蓝，能不能用软件校正？"
DONE = "微型望远镜图像边缘偏蓝的问题已经解决了"
REPORT = "我想在实验报告里写一段非线性物理的感想"
CHOOSE = "选新项目我比较在意能不能亲手搭仪器"
AGAIN = "暑研我宁愿亲手搭仪器，也不想只看课题热不热门"
OTHER = "如果只有两周的话，我就用现成仪器，先省时间"
POINT = {"date":"2025-05-28","clock":"20:00"}


def record(text, day, chat):
    return Turn(NOW+timedelta(days=day),chat,str(day),text)


def search(q, **kw):
    return json.dumps(dict(limit=10,searches=[dict(query=q,days=0,around=0)],focus=[]) | kw)


def answer(*parts):
    return json.dumps(dict(parts=[dict(kind=k,text=t,evidence=[dict(ref=i,quote=q) for i,q in es])
                                  for k,t,es in parts]))


def facet(topic, detail, refs):
    return dict(topic=topic,detail=detail,refs=refs,kind="明确表达",relevant=True)


def packet(call):
    return json.loads(call.args[0][1]["content"])


class ContinuityTests(TestCase):
    def setUp(self):
        self.rows = [record(SCOPE,-12,"a"),record(COLOR,-1,"b"),record(REPORT,-3,"c"),
                     record(CHOOSE,-21,"d"),record(AGAIN,-18,"e"),record(OTHER,-14,"f"),
                     record(DONE,1,"b")]
        self.writer,self.planner = Mock(),Mock()
        self.agent=PersonalAgent(Daybook(self.rows),self.writer,explore=self.planner)
        self.s=self.agent.query(dict(POINT,action="portrait"))
        self.indices={r["text"]:i for i,r in enumerate(self.s["records"])}
        self.items={m.text:m for m in self.agent.items}

    def build(self, omit=(), bad=False):
        use=[i for i in self.s["use"] if self.s["records"][i]["text"] not in omit]
        refs={self.s["records"][n]["text"]:i for i,n in enumerate(use,1)}
        topic="微型望远镜成像"
        event=dict(topic=topic,refs=[refs.get(COLOR,999),refs[SCOPE]],open=refs.get(COLOR,999))
        support=[refs[CHOOSE],refs[AGAIN]]
        choice=dict(dimension="决策方式",when="选课题时",criterion="比较在意能否亲手搭仪器",
                    refs=support,counter=[refs.get(OTHER,999)])
        if bad:
            choice["refs"][1]=choice["refs"][0]
            event["open"]=refs[CHOOSE]
        self.planner.return_value=json.dumps(dict(
            notes=[dict(area="研究与项目",topic=topic,detail="在写微型望远镜的论文",kind="明确表达",refs=[refs[SCOPE]])],
            events=[event],choices=[choice]))
        self.s=self.agent.query(dict(POINT,action="build_portrait",portraitId=self.s["id"],use=use))
        return self.s

    def ask(self,q,parent=None):
        return self.agent.query(dict(POINT,action="answer",mode="voice",question=q,
                                     portraitId=self.s["id"],parent=parent))

    def start(self):
        self.planner.side_effect=[search("微型望远镜",intents=["回忆事实"]),
            json.dumps(dict(profile=[facet("望远镜","图像边缘偏蓝，问过软件校正",[1,2])],limit=0,searches=[]))]
        self.writer.return_value=answer(("事实","我还在琢磨微型望远镜图像边缘偏蓝能不能用软件校正",
                                        [(1,"微型望远镜"),(2,"微型望远镜")]))
        v=self.ask("你最近在做什么？")
        self.assertEqual(v["kind"],"model")
        self.writer.reset_mock()
        self.planner.reset_mock(side_effect=True)
        return v

    def test_episode_order_resolution_and_unchecked_links(self):
        s=self.build()
        self.assertNotIn(DONE,str(s))
        self.assertNotIn(DONE,str(packet(self.planner.call_args)))
        self.assertIn("可能关联",packet(self.planner.call_args))
        self.assertEqual(len(s["events"]),1)
        e=s["events"][0]
        self.assertEqual([step["ref"] for step in e["steps"]],[self.indices[SCOPE],self.indices[COLOR]])
        self.assertEqual(e["open"],self.indices[COLOR])
        self.assertEqual(s["choices"][0]["counter"],[self.indices[OTHER]])
        self.assertEqual(episodes.pending([self.items[COLOR],self.items[DONE]],NOW),self.items[COLOR])
        self.assertIsNone(episodes.pending([self.items[COLOR],self.items[DONE]],NOW+timedelta(days=2)))
        cleared=self.agent.query(dict(POINT,action="clear_portrait",portraitId=s["id"]))
        self.assertFalse(cleared["choices"])
        self.assertNotIn("微型望远镜成像",str(cleared["events"]))

    def test_local_search_restores_an_earlier_step_without_shared_query_words(self):
        self.planner.return_value=search("软件校正")
        v=self.agent.query(dict(POINT,action="explore",mode="voice",question="怎么校正？",portraitId=self.s["id"]))
        self.assertEqual([r["text"] for r in v["records"]],[COLOR,SCOPE])
        self.assertNotIn("原话",packet(self.planner.call_args))
        self.assertEqual(episodes.group([self.items[REPORT],self.items[SCOPE]]),())
        alt=record("非线性神经元模型要怎么训练",-2,"z")
        items=PersonalAgent(Daybook([alt,self.rows[2]]),self.writer).items
        self.assertEqual(episodes.group(items),())

    def test_one_requested_quote_includes_portrait_and_history_in_the_limit(self):
        s=self.build()
        self.planner.reset_mock()
        self.planner.return_value=search("实验报告",limit=1,focus=[1,2])
        plan=self.agent.query(dict(POINT,action="explore",mode="voice",question="我在写什么？",portraitId=s["id"]))
        self.assertEqual(plan["exploration"]["limits"],[1])
        self.assertEqual([r["text"] for r in plan["records"]],[SCOPE])
        parent=self.start()["context"]
        self.planner.return_value=search("非线性物理",limit=1,intents=["延续话题"])
        follow=self.agent.query(dict(POINT,action="explore",mode="voice",question="实验报告呢？",
                                     portraitId=s["id"],parent=parent))
        self.assertEqual([r["text"] for r in follow["records"]],[REPORT])

    def test_excluded_endpoints_and_invalid_decisions_do_not_leave(self):
        s=self.build(omit=[COLOR,OTHER])
        self.assertEqual(s["events"],[])
        self.assertEqual(s["choices"],[])
        self.assertNotIn(COLOR,str(packet(self.planner.call_args)))
        self.planner.return_value=search("微型望远镜")
        plan=self.agent.query(dict(POINT,action="explore",mode="voice",question="科研进展",portraitId=s["id"]))
        self.assertNotIn(COLOR,str(plan))
        self.assertNotIn(OTHER,str(plan))

    def test_duplicate_refs_do_not_establish_a_pattern(self):
        self.assertFalse(self.build(bad=True)["choices"])

    def test_conditional_choice_carries_counterexample_through_the_final_reply(self):
        self.build()
        def plan(prompt, **kwargs):
            if kwargs["response_format"]["json_schema"]["name"]=="plan_from_portrait":
                cards=json.loads(prompt[1]["content"])["时点画像"]
                focus=next(n["编号"] for n in cards if n.get("有例外"))
                return search("项目",focus=[focus],intents=["假设选择"])
            docs=json.loads(prompt[1]["content"])["原话"]
            indices=[m["编号"] for m in docs if m["text"] in (CHOOSE,AGAIN,OTHER)]
            return json.dumps(dict(profile=[facet("选课题","亲手搭仪器，时间紧就用现成仪器",indices)],limit=0,searches=[]))
        self.planner.side_effect=plan
        self.writer.return_value=answer(("推测","我会先考虑能不能亲手搭仪器",[(1,"亲手搭仪器"),(2,"亲手搭仪器")]),
                                        ("推测","要是只有两周，我会用现成仪器",[(3,"用现成仪器")]))
        v=self.ask("如果是新的项目你会怎么选？")
        self.assertEqual(len(v["sources"]),3)
        self.assertEqual(v["body"],"我会先考虑能不能亲手搭仪器。要是只有两周，我会用现成仪器")
        self.assertEqual(packet(self.writer.call_args)["时点画像"][0]["例外编号"],[3])
        self.assertEqual(v["statements"][-1]["refs"],[2])

    def test_punctuation_and_answer_to_followup_keep_the_future_out_of_memory(self):
        p=self.start()["context"]
        for suffix in ("吗！","吗？","吗?","吗"):
            self.writer.return_value=json.dumps(dict(body="啊，真的是这篇吗？"))
            r=self.ask("你知道你后来文章能发到期刊上"+suffix,p)
            self.assertTrue(r["dialogueOnly"])
            self.assertEqual(r["sources"],[])
        self.writer.return_value=json.dumps(dict(body="那后来图像边缘偏蓝是怎么解决的？"))
        asked=self.ask("对啊就是这篇",r["context"])
        self.assertIn("想问未来",packet(self.writer.call_args))
        self.writer.return_value=json.dumps(dict(body="太好了！那后来图像边缘偏蓝是怎么解决的？"))
        got=self.ask("后来用软件校正好了",asked["context"])
        self.assertEqual(got["body"],"太好了！")
        self.assertNotIn("想问未来",packet(self.writer.call_args))
        self.planner.assert_not_called()
        self.assertTrue(next(reversed(self.agent.contexts.values()))[-1].asked[-1].answered)
        self.assertNotIn("后来用软件校正好了",str(self.agent.query(dict(POINT,action="portrait"))))
        for call in self.writer.call_args_list:
            self.assertNotIn("原话",packet(call))
        self.writer.return_value=json.dumps(dict(body="真的啊"))
        self.ask("你知道你后来文章能发到期刊上吗？",p)
        self.assertIn("想问未来",packet(self.writer.call_args))  # independent branch

    def test_mixed_news_retrieves_only_past_evidence(self):
        parent=self.start()["context"]
        self.planner.side_effect=[search("非线性物理",intents=["分享消息","回忆事实","更换话题"]),
            json.dumps(dict(profile=[facet("报告","想写非线性物理的感想",[1])],limit=0,searches=[]))]
        self.writer.return_value=answer(("回应","啊，太好了！",[]),
            ("事实","我当时想在报告里写非线性物理的感想",[(1,"非线性物理")]))
        v=self.ask("后来2027年论文发表了！当时实验报告想写什么？",parent)
        self.assertEqual(v["sources"][0]["text"],REPORT)
        self.assertNotIn("2027",str(v["evidence"]))
        self.assertNotIn("望远镜",str(v["evidence"]))
        self.assertIn("分享消息",packet(self.writer.call_args)["意图"])
        self.assertEqual(v["statements"][0]["refs"],[])

    def test_explicit_intents_and_unsafe_routing(self):
        p=self.start()["context"]
        self.planner.return_value=json.dumps(dict(focus=[],limit=0,searches=[],intents=["回答反问"]))
        self.writer.return_value=json.dumps(dict(body="原来这样啊"))
        self.assertTrue(self.ask("这件事其实告一段落啦",p)["dialogueOnly"])
        self.planner.return_value=search("作业",intents=["invented"])
        with self.assertRaises(InvalidReply):
            self.ask("那作业呢",p)

    def test_confirmation_and_reported_result_are_not_separate_history_lookups(self):
        parent=self.start()["context"]
        self.writer.side_effect=[json.dumps(dict(body=s)) for s in (
            "啊，真的吗？我还在琢磨微型望远镜的图像边缘偏蓝能不能用软件校正呢。",
            "那后来图像边缘偏蓝是怎么处理的？",
            "太好啦！",
            "哈哈，收到，微型望远镜图像边缘偏蓝解决了。")]
        for question in ("你知道你后来论文能发表吗？","对，就是这篇","后来用软件校正好了","哈哈哈加油"):
            v=self.ask(question,parent)
            self.assertTrue(v["dialogueOnly"])
            parent=v["context"]
        self.assertIn("想问未来",packet(self.writer.call_args_list[1]))
        self.assertNotIn("想问未来",packet(self.writer.call_args_list[2]))
        self.assertNotIn("偏蓝",v["body"])
        self.planner.assert_not_called()

    def test_sharing_a_result_with_continuation_intent_stays_in_dialogue(self):
        p=self.start()["context"]
        self.planner.return_value=search("镜片",intents=["分享消息","延续话题"])
        self.writer.return_value=json.dumps(dict(body="啊，太好了"))
        result=self.ask("偏蓝这件事后来顺利搞定啦",p)
        self.assertTrue(result["dialogueOnly"])
        self.assertNotIn("原话",packet(self.writer.call_args))
        self.planner.assert_called_once()

    def test_first_message_can_be_a_pure_greeting(self):
        self.writer.return_value=json.dumps(dict(body="哈哈，谢谢你"))
        v=self.ask("哈哈哈加油")
        self.assertTrue(v["opening"] and v["dialogueOnly"])
        self.assertFalse(v["sources"])
        self.planner.assert_not_called()

    def test_unsupported_claims_never_survive_a_valid_citation(self):
        selected=[self.items[REPORT]]
        for line in ["我这学期选了非线性物理，每周三下午上课","我选了非线性物理",
                     "我在学非线性物理","非线性物理是林教授教的",
                     "我已经完成了非线性物理实验报告","非线性物理实验报告得了98分",
                     "实验报告和神经网络有关，用了LSTM"]:
            self.assertIsNone(decode(json.dumps(dict(body=line,refs=[1])),selected,NOW))
            bad=answer(("事实",line,[(1,"非线性物理")]))
            self.assertIsNone(decode(bad,selected,NOW))
        self.assertIsNone(decode(answer(("事实","我在写非线性物理实验报告",[(1,"杜撰的片段")])),selected,NOW))
        with self.assertRaises(InvalidReply):
            decode(answer(("事实","非线性物理",[(2,"物理")])),selected,NOW)
        good="我想在实验报告里写非线性物理的感想"
        value=answer(("事实",good,[(1,"非线性物理")]),("事实","每周三还有一节非线性物理",[(1,"非线性物理")]))
        self.assertEqual(decode(value,selected,NOW)[0],good)
        self.assertIsNone(decode(answer(("回应","我选了这门课",[])),selected,NOW))
        self.assertTrue(grounding.supported("我不确定有没有选非线性物理这门课",selected))

    def test_question_or_negative_preference_cannot_become_a_fact(self):
        for text in ["我真的不想研究光学成像","如果我想研究光学成像应该怎么做？"]:
            item=PersonalAgent(Daybook([record(text,-1,"A")]),self.writer).items[0]
            self.assertFalse(grounding.supported("我想研究光学成像",[item]))

    @patch("pastme.openai_api.read_key",return_value="offline")
    @patch("pastme.cloud.chat")
    def test_real_transport_contract_separates_social_turns(self,cloud,key):
        for data,name in [({"来信":"好"},"personal_dialogue"),({"原话":[]},"personal_statements")]:
            openai_api.personal_completion(openai_api.MODELS[0],[{},{"content":json.dumps(data)}])
            schema=cloud.call_args.args[1]["response_format"]["json_schema"]
            self.assertTrue(schema["strict"])
            self.assertEqual(schema["name"],name)
