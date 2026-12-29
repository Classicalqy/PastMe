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
        self.agent=PersonalAgent(Daybook(self.rows),self.answer,portrait_model=self.model)

    def load(self,**extra):
        return self.agent.query({**self.point,"action":"portrait",**extra})

    def build(self,view,notes=None,use=None,**extra):
        self.model.return_value=json.dumps({"notes":notes if notes is not None else [note()]})
        return self.agent.query({**self.point,"portraitId":view["id"],"action":"build_portrait",
                                 "use":view["use"] if use is None else use,**extra})

    def preview(self,view,**extra):
        return self.agent.query({**self.point,"mode":"voice","question":"你在写什么实验报告",
                                 "action":"profile_preview","portraitId":view["id"],**extra})

    def send(self,view,plan,use,**extra):
        return self.agent.query({**self.point,"mode":"voice","question":"你在写什么实验报告",
                                 "action":"profile","portraitId":view["id"],"use":use,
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
        for question in ("实验报告写什么","你最近在研究什么光学课题"):
            v=self.preview(result,question=question)
            self.assertIn("光学课题",str(v["background"]))
            self.assertNotIn("胶片",str(v))
            self.assertEqual(len(v["records"]),1)
        self.model.assert_called_once()
        self.answer.assert_not_called()

    def test_approved_claim_guides_preview_and_reply(self):
        s=self.build(self.load())
        v=self.preview(s)
        self.assertIn("光学",v["records"][0]["text"])
        reply=self.send(s,v,[0])
        data=message(self.answer.call_args)
        self.assertIn("光学课题",str(data["时点画像"]))
        self.assertEqual(len(data["检索原话"]),1)
        self.assertNotIn("胶片",str(data))
        self.assertEqual(reply["sources"],v["records"][:1])
        self.assertEqual(self.load(),s)
        with self.assertRaises(UnknownContext):
            self.preview(self.load(clock="12:01"),parent=reply["context"],clock="12:01")

    def test_unchecked_evidence_cannot_be_reintroduced_via_summary(self):
        s=self.build(self.load())
        self.answer.return_value=json.dumps(dict(refs=[],body="我不确定"))
        self.send(s,self.preview(s),[])
        data=message(self.answer.call_args)
        self.assertFalse(data["检索原话"])
        self.assertNotIn("光学",str(data["时点画像"]))
        self.model.assert_called_once()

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
        plan=self.preview(built)
        cleared=self.agent.query(dict(self.point,action="clear_portrait",portraitId=built["id"]))
        self.assertFalse(cleared["generated"])
        self.assertNotIn("光学课题",str(cleared))
        with self.assertRaises(ProviderError):
            self.send(built,plan,[0])
        with self.assertRaises(ProviderError):
            self.send(cleared,plan,[0])
        self.model.assert_called_once()

    def test_uncited_claims_invalid_choices_and_provider_errors_do_not_overwrite_a_good_snapshot(self):
        s=self.build(self.load())
        for n in (note(refs=[0]),note(refs=[True]),note(refs=[100]),note(area="伪造"),note(detail="密码")):
            with self.assertRaises(InvalidReply):
                self.build(s,[n])
        for n in (note(detail="登上火星"),note(detail="2026年在写光学实验报告"),note(kind="可能的倾向")):
            with self.assertRaises(ProviderError):
                self.build(s,[n])
        with self.assertRaises(ValueError):
            self.preview(s,focus=[2])
        self.model.side_effect=ProviderError(503,"api_timeout")
        with self.assertRaises(ProviderError):
            self.build(s)
        self.assertEqual(s,self.load())

    def test_cache_is_bounded_and_no_preview_sends_data(self):
        rows=[Turn(self.when-timedelta(days=i),str(i),str(i),f"我想学习光学实验报告里的第{i}种现象")
              for i in range(120)]
        self.agent=PersonalAgent(Daybook(rows),self.answer,portrait_model=self.model)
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
        self.agent=PersonalAgent(Daybook(rows),self.answer,portrait_model=self.model)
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
