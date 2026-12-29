"""Tests for question-independent portraits using only fabricated user messages."""

from collections import Counter
from datetime import datetime, timedelta
import json
from unittest import TestCase
from unittest.mock import Mock

from pastme.agent import InvalidReply, UnknownContext
from pastme.cloud import ProviderError
from pastme.coverage import LOCAL_TIME
from pastme.daybook import Daybook
from pastme.personal import PersonalAgent
from pastme.profile_source import Turn


def message(call):
    return json.loads(call.args[0][1]["content"])


def note(**overrides):
    return {"area":"学习与知识","topic":"光学课题","detail":"最近在写光学实验报告",
            "kind":"明确表达","refs":[1],**overrides}


class PortraitTests(TestCase):
    def setUp(self):
        self.when = datetime(2025,6,10,12,0,59,tzinfo=LOCAL_TIME)
        self.point = dict(date="2025-06-10",clock="12:00")
        self.rows = [
            Turn(self.when,"A","1","我在写光学实验报告，想解释薄膜的干涉条纹"),
            Turn(self.when-timedelta(days=67),"B","2","我很喜欢用胶片相机拍海边的风景"),
            Turn(self.when-timedelta(days=405),"C","3","我毕业之后想做工业设计"),
            Turn(self.when+timedelta(seconds=1),"A","4","我已经完成了声学实验报告"),
            Turn(self.when-timedelta(days=1),"D","5","密钥不可以发出去"),
            Turn(self.when-timedelta(days=2),"E","6","我的教材与课程作业",excluded=True),
            Turn(self.when-timedelta(days=2),"F","7","喜欢喝红茶",form="material"),
        ]
        self.model=Mock()
        self.answer=Mock(return_value=json.dumps(dict(refs=[1],body="我在写光学实验报告。")))
        self.agent=PersonalAgent(Daybook(self.rows),self.answer,explore=self.model)

    def load(self,**extra):
        return self.agent.query({**self.point,"action":"portrait",**extra})

    def build(self,view,notes=None,use=None,**extra):
        self.model.return_value=json.dumps({"notes":notes if notes is not None else [note()]})
        return self.agent.query({**self.point,"portraitId":view["id"],"action":"build_portrait",
                                 "use":view["use"] if use is None else use,**extra})

    def explore(self,view,focus=(1,),**extra):
        self.model.return_value=json.dumps({"focus":list(focus),
            "limit":8,"searches":[dict(query="胶片相机",days=100,around=0)]})
        return self.agent.query({**self.point,"mode":"voice","question":"你最近在学什么",
                                 "action":"explore","portraitId":view["id"],**extra})

    def compose(self,view,plan,use,**extra):
        self.model.return_value=json.dumps({"profile":[dict(topic="光学",detail="在写光学实验报告",
                                                kind="明确表达",refs=[1],relevant=True)],"limit":0,"searches":[]})
        return self.agent.query({**self.point,"mode":"voice","question":"你最近在学什么",
                                 "action":"compose","portraitId":view["id"],"use":use,
                                 "preview":plan["preview"],**extra})

    def test_local_selection_before_any_question_includes_history_and_never_the_future(self):
        s=self.load()
        self.assertEqual(s["total"],3)
        self.assertEqual(s["days"],3)
        self.assertFalse(s["generated"])
        self.assertIn("工业设计",str(s))
        self.assertIn("光学",str(s))
        for text in ("声学","密钥","教材","红茶"):
            self.assertNotIn(text,str(s))
        self.assertEqual(self.load(),s)
        self.assertNotEqual(self.load(clock="12:01")["id"],s["id"])
        self.assertNotIn("光学",str(self.load(clock="11:59")))
        self.assertEqual(self.load(date="2020-01-01")["records"],[])
        self.model.assert_not_called()
        self.answer.assert_not_called()

    def test_model_receives_only_approved_rows_and_its_result_is_reused(self):
        s=self.load()
        i=next(i for i,m in enumerate(s["records"]) if "光学" in m["text"])
        result=self.build(s,use=[i])
        self.assertEqual(self.model.call_args.kwargs["response_format"]["json_schema"]["name"],"dated_portrait")
        outbound=message(self.model.call_args)
        self.assertEqual(set(outbound),{"原话","截至"})
        self.assertEqual(len(outbound["原话"]),1)
        self.assertNotIn("相机",str(outbound))
        self.assertTrue(result["generated"])
        self.assertEqual(result["notes"][0]["refs"],[i])
        self.assertEqual(self.load(),result)
        self.model.assert_called_once()
        with self.assertRaises(ProviderError):
            self.build(s)
        for question in ("你最近在学什么","你最近在研究什么"):
            v=self.explore(result,question=question)
            self.assertIn("光学课题",str(message(self.model.call_args)["时点画像"]))
            self.assertNotIn("薄膜",str(message(self.model.call_args)))
            self.assertNotIn("胶片",str(v["records"]))
            self.assertEqual(len(v["records"]),1)
        self.assertEqual(self.model.call_count,3)
        self.answer.assert_not_called()

    def test_approved_claim_guides_search_verification_and_answer_with_no_direct_match(self):
        s=self.build(self.load())
        v=self.explore(s)
        self.assertIn("光学",v["records"][0]["text"])
        self.assertIn("胶片",v["records"][1]["text"])
        self.assertNotIn("原话",message(self.model.call_args))
        reply=self.compose(s,v,[0])
        for call in (self.model.call_args,self.answer.call_args):
            data=message(call)
            self.assertEqual(data["时点画像"][0]["依据编号"],[1])
            self.assertEqual(len(data["原话"]),1)
            self.assertNotIn("胶片",str(data))
        self.assertEqual(reply["sources"],v["records"][:1])
        self.assertEqual(self.load(),s)
        with self.assertRaises(UnknownContext):
            self.explore(self.load(clock="12:01"),parent=reply["context"],clock="12:01")

    def test_unchecked_evidence_cannot_be_reintroduced_via_summary(self):
        s=self.build(self.load())
        v=self.explore(s)
        self.assertEqual(self.compose(s,v,[1]),{"kind":"unsupported"})
        self.assertNotIn("时点画像",message(self.model.call_args))
        self.assertNotIn("光学",str(message(self.model.call_args)))
        self.answer.assert_not_called()

    def test_wrong_time_forged_input_and_stale_snapshot_fail_before_an_api_call(self):
        s=self.load()
        for change in (dict(clock="12:01"),dict(portraitId="made-up")):
            with self.assertRaises(ProviderError):
                self.build(s,**change)
        for change in (dict(use=[]),dict(use=[True]),dict(use=[0,0]),dict(use=[-1]),
                       dict(question="你在做什么"),dict(profile="伪造画像")):
            with self.assertRaises(ValueError):
                self.build(s,**change)
        self.model.assert_not_called()
        built=self.build(s)
        plan=self.explore(built)
        cleared=self.agent.query(dict(self.point,action="clear_portrait",portraitId=built["id"]))
        self.assertFalse(cleared["generated"])
        self.assertNotIn("光学课题",str(cleared))
        with self.assertRaises(ProviderError):
            self.compose(built,plan,[0])
        with self.assertRaises(ProviderError):
            self.compose(cleared,plan,[0])
        self.assertEqual(self.model.call_count,2)

    def test_uncited_claims_invalid_choices_and_provider_errors_do_not_overwrite_a_good_snapshot(self):
        s=self.build(self.load())
        for n in (note(refs=[0]),note(refs=[True]),note(refs=[100]),note(area="伪造"),note(detail="密码")):
            with self.assertRaises(InvalidReply):
                self.build(s,[n])
        for n in (note(detail="登上火星"),note(detail="2026年在写光学实验报告"),note(kind="可能的倾向")):
            with self.assertRaises(ProviderError):
                self.build(s,[n])
        with self.assertRaises(InvalidReply):
            self.explore(s,focus=[2])
        self.model.side_effect=ProviderError(503,"api_timeout")
        with self.assertRaises(ProviderError):
            self.build(s)
        self.assertEqual(s,self.load())

    def test_cache_is_bounded_and_no_preview_sends_data(self):
        rows=[Turn(self.when-timedelta(days=i),str(i),str(i),f"我想学习光学实验报告里的第{i}种现象")
              for i in range(120)]
        self.agent=PersonalAgent(Daybook(rows),self.answer,explore=self.model)
        self.assertEqual(len(self.load()["records"]),120)
        for i in range(35):
            self.load(clock=f"11:{i:02d}")
        self.assertLessEqual(len(self.agent.portraits.cache),32)
        self.model.assert_not_called()

    def test_large_portrait_covers_multiple_periods_and_keeps_late_references(self):
        subjects = ["薄膜","光栅","折射","镜片","衍射","干涉","反射","光纤","色散","透镜"]
        rows = []
        for i in range(600):
            a,b,c = (subjects[(i//n)%10] for n in (1,10,100))
            age = (5,70,365)[i%3]
            rows.append(Turn(self.when-timedelta(days=age,minutes=i),str(i),str(i),
                             f"我在学光学，想对比{a}和{b}，{c}这部分怎么理解"))
        self.agent=PersonalAgent(Daybook(rows),self.answer,explore=self.model)
        view=self.load()
        self.assertEqual(len(view["records"]),384)
        self.assertEqual(len({m["text"] for m in view["records"]}),384)
        dates=Counter(m["date"] for m in view["records"])
        for age in (5,70,365):
            self.assertGreaterEqual(dates[(self.when-timedelta(days=age)).date().isoformat()],80)
        self.model.assert_not_called()
        notes=[note(topic=f"光学记录{i}",detail=view["records"][i]["text"],refs=[i+1])
               for i in range(352,384)]
        built=self.build(view,notes)
        self.model.assert_called_once()
        self.assertEqual(len(message(self.model.call_args)["原话"]),384)
        self.assertEqual(len(built["notes"]),32)
        self.assertEqual(built["notes"][-1]["refs"],[383])

    def test_answer_rechecks_portrait_references_when_new_evidence_is_prepended(self):
        s=self.build(self.load())
        request=dict(self.point,mode="voice",question="你最近在学什么",action="answer",portraitId=s["id"])
        self.model.reset_mock()
        self.model.side_effect=[
            json.dumps(dict(focus=[1],limit=8,searches=[dict(query="光学",days=3,around=0)])),
            json.dumps(dict(profile=[],limit=4,searches=[dict(query="胶片相机",days=100,around=0)])),
            json.dumps(dict(profile=[dict(topic="光学",detail="在写光学实验报告",kind="明确表达",
                                          refs=[2],relevant=True)])),
        ]
        reply=self.agent.query(request)
        self.assertEqual(reply["kind"],"model")
        self.assertEqual(len(reply["exploration"]["rounds"]),2)
        self.assertEqual(reply["exploration"]["added"],1)
        self.assertIn("胶片",reply["evidence"][0]["text"])
        self.assertEqual(reply["sources"],reply["evidence"][1:])
        self.assertFalse(self.agent.searches)
        planning,review,deeper=map(message,self.model.call_args_list)
        self.assertNotIn("原话",planning)
        self.assertEqual(review["时点画像"][0]["依据编号"],[1])
        self.assertEqual(deeper["时点画像"][0]["依据编号"],[2])
        self.assertEqual(message(self.answer.call_args)["时点画像"][0]["依据编号"],[1])
        self.assertNotIn("胶片",str(message(self.answer.call_args)))
        self.answer.assert_called_once()

    def test_auto_answer_respects_exclusions_and_cannot_take_client_evidence(self):
        self.rows.append(Turn(self.when,"other","8","我在写个人简历，想提到光学实验报告"))
        self.agent=PersonalAgent(Daybook(self.rows),self.answer,explore=self.model)
        draft=self.load()
        i=next(i for i,m in enumerate(draft["records"]) if "光学" in m["text"])
        s=self.build(draft,use=[i])
        request=dict(self.point,mode="voice",question="你最近在学什么",action="answer",portraitId=s["id"])
        self.model.reset_mock()
        for extra in (dict(use=[0]),dict(preview="abc"),dict(mode="memory"),dict(offerExamples=True),
                      dict(question="我的密码"),dict(clock="12:01"),dict(portraitId="unknown")):
            with self.assertRaises((ValueError,ProviderError)):
                self.agent.query({**request,**extra})
        self.model.assert_not_called()
        self.model.side_effect=[
            json.dumps(dict(focus=[1],limit=8,searches=[dict(query=q,days=0,around=0) for q in ("光学","胶片相机")])),
            json.dumps(dict(profile=[dict(topic="光学",detail="在写光学实验报告",kind="明确表达",
                                          refs=[1],relevant=True)],limit=0,searches=[])),
        ]*2
        reply=self.agent.query(request)
        self.assertEqual(reply["evidence"],[s["records"][i]])
        self.assertEqual(self.model.call_count,2)
        follow=self.agent.query(dict(request,parent=reply["context"],question="能展开说说吗"))
        self.assertEqual(follow["kind"],"model")
        self.assertEqual(message(self.model.call_args_list[2])["上一轮对话"]["回信"],reply["body"])
        for call in self.model.call_args_list+self.answer.call_args_list:
            data=message(call)
            for text in ("声学","简历","密钥","我很喜欢","工业设计"):
                self.assertNotIn(text,str(data.get("原话",[])))

    def test_rejects_bad_claims_individually_before_building_the_snapshot(self):
        s=self.build(self.load(),[note(refs=[42]),note(detail="密码"),note(),note(detail="2028年学习光学")])
        self.assertEqual(len(s["notes"]),1)
        self.assertEqual(s["discarded"],3)
        self.assertNotIn("密码",str(s))
        self.assertNotIn("2028年",str(s))

    def test_only_known_cited_iso_dates_are_distinguished_from_long_numbers(self):
        from pastme.personal import blocked,decode
        rows=tuple(m for m in self.agent.items if "光学" in m.text)
        self.assertTrue(blocked("2025-06-10"))
        s=self.build(self.load(),[note(detail="2025-06-10 在写光学实验报告")])
        self.assertIn("2025年6月10日",s["notes"][0]["detail"])
        for value in ("2025-06-10", "2025/06/10"):
            self.assertIn("6月10日",decode(json.dumps(dict(refs=[1],body=value+" 在写光学实验报告")),
                                          rows,self.when)[0])
        for value in ("2025-06-11","2025-06-09","123456789","12025-06-10","2025-06-10-1",
                      "2025-06-10 联系 123456789"):
            with self.assertRaises(InvalidReply):
                decode(json.dumps(dict(refs=[1],body=value+" 在写光学实验报告")),rows,self.when)
