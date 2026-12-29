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


def answer(*parts):
    return json.dumps(dict(parts=[dict(kind=k,text=t,evidence=[dict(ref=i,quote=q) for i,q in es])
                                  for k,t,es in parts]))


def packet(call):
    return json.loads(call.args[0][1]["content"])


class ContinuityTests(TestCase):
    def setUp(self):
        self.rows = [record(SCOPE,-12,"a"),record(COLOR,-1,"b"),record(REPORT,-3,"c"),
                     record(CHOOSE,-21,"d"),record(AGAIN,-18,"e"),record(OTHER,-14,"f"),
                     record(DONE,1,"b")]
        self.writer,self.builder = Mock(),Mock()
        self.agent=PersonalAgent(Daybook(self.rows),self.writer,portrait_model=self.builder)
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
        self.builder.return_value=json.dumps(dict(
            notes=[dict(area="研究与项目",topic=topic,detail="在写微型望远镜的论文",kind="明确表达",refs=[refs[SCOPE]])],
            events=[event],choices=[choice]))
        self.s=self.agent.query(dict(POINT,action="build_portrait",portraitId=self.s["id"],use=use))
        return self.s

    def ask(self,q,parent=None):
        return self.agent.query(dict(POINT,action="profile",mode="voice",question=q,
                                     portraitId=self.s["id"],parent=parent))

    def test_episode_order_resolution_and_unchecked_links(self):
        s=self.build()
        self.assertNotIn(DONE,str(s))
        self.assertNotIn(DONE,str(packet(self.builder.call_args)))
        self.assertIn("可能关联",packet(self.builder.call_args))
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

    def test_unrelated_projects_are_separate_episodes(self):
        self.assertEqual(episodes.group([self.items[REPORT],self.items[SCOPE]]),())
        alt=record("非线性神经元模型要怎么训练",-2,"z")
        items=PersonalAgent(Daybook([alt,self.rows[2]]),self.writer).items
        self.assertEqual(episodes.group(items),())

    def test_excluded_endpoints_and_invalid_decisions_do_not_leave(self):
        s=self.build(omit=[COLOR,OTHER])
        self.assertEqual(s["events"],[])
        self.assertEqual(s["choices"],[])
        self.assertNotIn(COLOR,str(packet(self.builder.call_args)))
        plan=self.agent.query(dict(POINT,action="profile_preview",mode="voice",question="科研进展",portraitId=s["id"]))
        self.assertNotIn(COLOR,str(plan))
        self.assertNotIn(OTHER,str(plan))

    def test_duplicate_refs_do_not_establish_a_pattern(self):
        self.assertFalse(self.build(bad=True)["choices"])

    def test_conditional_choice_carries_counterexample_through_the_final_reply(self):
        self.build()
        self.writer.return_value=json.dumps(dict(body="只有两周的话，我想用现成仪器",refs=[]))
        self.ask("如果只有两周，你会选择什么仪器？")
        data=packet(self.writer.call_args)
        self.assertIn("曾有不同选择",str(data["时点画像"]))
        self.assertTrue({CHOOSE,AGAIN,OTHER}.issubset(m["text"] for m in data["检索原话"]))
        self.builder.assert_called_once()

    def test_future_update_does_not_change_the_dated_snapshot(self):
        snapshot=self.build()
        self.writer.return_value=json.dumps(dict(body="后来解决了吗？",refs=[1]))
        first=self.ask("你在研究什么望远镜？")
        self.writer.return_value=json.dumps(dict(body="太好了！",refs=[]))
        self.ask("后来用软件校正好了",first["context"])
        self.assertNotIn("校正好了",str(packet(self.writer.call_args)["检索原话"]))
        self.assertEqual(self.agent.query(dict(POINT,action="portrait")),snapshot)
        self.builder.assert_called_once()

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
    def test_real_transport_distinguishes_chat_and_strict_recall(self,cloud,key):
        for data,name in [({"来信":"好","检索原话":[]},"past_me_reply"),({"原话":[]},"personal_statements")]:
            openai_api.personal_completion(openai_api.MODELS[0],[{},{"content":json.dumps(data)}])
            schema=cloud.call_args.args[1]["response_format"]["json_schema"]
            self.assertTrue(schema["strict"])
            self.assertEqual(schema["name"],name)
