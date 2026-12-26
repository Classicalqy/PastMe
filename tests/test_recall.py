"""Exercise retrieval and the final chat request with a synthetic timeline."""

from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from pastme import semantic
from pastme.agent import InvalidReply
from pastme.cloud import ProviderError
from pastme.coverage import LOCAL_TIME
from pastme.daybook import Daybook
from pastme.personal import PersonalAgent
from pastme.profile_source import Turn
from pastme.recall import HALF_LIFE, elaboration, time_weight


NOW = datetime(2026, 12, 24, 18, 30, tzinfo=LOCAL_TIME)
INTEREST = "你当时喜欢什么方向的科研"


def row(text, days=0, minutes=0, chat=None, **opts):
    stamp = NOW - timedelta(days=days, minutes=minutes)
    key = stamp.isoformat()
    return Turn(stamp, chat or "local-id-"+key, key, text, **opts)


class RecallTests(TestCase):
    def setUp(self):
        self.model = Mock()
        self.base = dict(mode="voice", date="2026-12-24", clock="18:30")
        self.rows = [
            row("我想研究不同波长的光如何影响藻类生长", 45),
            row("我更想研究珊瑚在高温时为什么会白化", 32),
            row("我最喜欢的出行方向是沿海公路", 4),
            row("这篇论文的摘要能帮我翻译一下吗", 1, topic="paper"),
            row("老师喜欢研究星体的形成", minutes=4),
            row("我想研究磁场的分布，邮箱 user@example.invalid", minutes=3),
            row("我想研究电路的噪声", minutes=2, excluded=True),
            row("我想研究经济学的理论", minutes=1, form="material"),
            row("今天早点做饭，明天再出去骑车"),
            row("我想研究流星轨迹", minutes=-1),
        ]
        self.agent = PersonalAgent(Daybook(self.rows), self.model)

    def preview(self, question=INTEREST, **opts):
        return self.agent.query({**self.base, "action":"preview", "question":question, **opts})

    def send(self, plan, question=INTEREST, use=None, **opts):
        default = list(range(len(plan["records"])))
        return self.agent.query({**self.base, "question":question, "action":"send",
                                 "preview":plan["preview"], "use":default if use is None else use, **opts})

    def packet(self):
        developer, user = self.model.call_args.args[0]
        self.assertEqual((developer["role"], user["role"]), ("developer", "user"))
        self.assertNotIn("local-id", user["content"])
        return developer["content"], json.loads(user["content"])

    def test_open_interest_gets_recent_direct_statements_then_cited_reply(self):
        v = self.preview()
        self.assertTrue(v["required"])
        self.assertIsNone(v["style"])  # Evidence works even for a tiny archive.
        self.assertEqual([q["text"] for q in v["records"]], [self.rows[i].text for i in (1,0)])
        self.assertEqual(self.preview("你最近对哪些科研问题感兴趣？")["records"], v["records"])
        prefix = PersonalAgent(Daybook(self.rows[:-1]), self.model)
        self.assertEqual(v, prefix.query(dict(self.base, action="preview", question=INTEREST)))
        self.model.assert_not_called()
        self.model.return_value = json.dumps(dict(body="我想弄懂高温到底怎么让珊瑚白化的", refs=[1]))
        result = self.send(v, use=[1,0])
        prompt, packet = self.packet()
        self.assertIn("研究对象", prompt)
        self.assertNotIn("珊瑚", prompt)
        self.assertEqual(packet["截至"], "2026-12-24 18:30 UTC+8")
        self.assertEqual(packet["来信"], INTEREST)
        self.assertEqual(packet["原话"], [dict(m, 编号=i) for i,m in enumerate(v["records"], 1)])
        self.assertEqual(result["sources"], v["records"][:1])
        self.assertEqual(result["mode"], "voice")

    def test_minutes_and_scope_matter_more_than_wall_clock(self):
        self.assertGreater(time_weight(NOW, NOW), time_weight(NOW-timedelta(minutes=1), NOW))
        self.assertAlmostEqual(time_weight(NOW-timedelta(days=HALF_LIFE), NOW), .65)
        self.assertGreater(time_weight(NOW-timedelta(days=1), NOW), time_weight(NOW-timedelta(days=2), NOW))
        self.assertEqual(self.preview(clock="18:31")["records"][0]["at"], "18:31")
        for q in ["今天你喜欢什么科研方向？", "你当时研究过行星大气吗？", "2026年12月25日你在忙什么？"]:
            self.assertEqual(self.preview(q), {"kind":"no_match"})
        self.assertEqual(self.preview("2026年11月你想做什么研究？")["records"], self.preview()["records"])
        self.model.assert_not_called()

    def test_fresh_search_on_an_answer_and_short_follow_up(self):
        rows = self.rows + [row("我在给鱼缸换过滤器，水温还是太高", 2),
                            row("我准备给胶片相机换个镜头", 3)]
        self.agent = PersonalAgent(Daybook(rows), self.model)
        self.model.return_value = json.dumps(dict(body="珊瑚白化那个，后来还在做吗？", refs=[1]))
        first = self.send(self.preview(), use=[0])
        parent = first["context"]
        follow = self.preview("那具体说说？", parent=parent)
        self.assertIn("珊瑚", str(follow["records"]))
        self.assertNotIn("藻类", str(follow["records"]))
        answer = "后来我改做胶片相机的镜头了"
        plan = self.preview(answer, parent=parent)
        self.assertEqual(plan["contextTurns"], 1)
        self.assertEqual([r["text"] for r in plan["records"]], [rows[-1].text])
        self.model.return_value = json.dumps(dict(body="从换镜头变成自己做镜头了啊", refs=[1]))
        self.send(plan, answer, parent=parent)
        instructions, packet = self.packet()
        self.assertIn("别接连发问", instructions)
        self.assertEqual(packet["来信"], answer)
        self.assertEqual(packet["上一轮对话"]["回信"], first["body"])
        self.assertNotIn("珊瑚", str(packet["原话"]))
        self.assertNotIn(answer, str(packet["原话"]))

    def test_only_selected_memories_leave_and_missing_sources_do_not_pass(self):
        v = self.preview()
        for use in ([], [False], [2], [-1], [1,1]):
            with self.assertRaises(ValueError):
                self.send(v, use=use)
        with self.assertRaises(ProviderError):
            self.send(v, question="你那时的研究兴趣是什么？")
        self.model.assert_not_called()
        self.model.return_value = json.dumps(dict(body="我想研究藻类生长", refs=[1]))
        self.assertEqual(self.send(v, use=[1])["sources"], v["records"][1:])
        _, packet = self.packet()
        self.assertNotIn("珊瑚", str(packet))
        self.assertEqual(packet["原话"][0]["编号"], 1)
        self.model.return_value = json.dumps(dict(body="我想研究藻类生长", refs=[2]))
        with self.assertRaises(InvalidReply):
            self.send(v, use=[1])
        for refs in ([], [1]):
            self.model.return_value = json.dumps(dict(body="我觉得应该是偏系统和工程应用的方向，能把东西真正做出来那种", refs=refs))
            self.assertEqual(self.send(v), {"kind":"unsupported"})

    def test_unrelated_or_sensitive_history_cannot_seed_a_preference(self):
        rows = [row("我想看一部有趣的电影", i) for i in range(10)]
        self.agent = PersonalAgent(Daybook(rows+self.rows[2:]), self.model)
        self.assertEqual(self.preview(), {"kind":"no_match"})
        self.assertEqual(self.preview("你喜欢做什么方向的科研？"), {"kind":"no_match"})
        self.model.assert_not_called()

    def test_question_with_no_common_terms_can_match_semantically(self):
        self.agent.index = Mock()
        def ranked(query, candidates):
            self.assertNotIn("流星", str(candidates))
            self.assertNotIn("电路", str(candidates))
            return {m: (.81 if "珊瑚" in m.text else .22) for m in candidates}
        self.agent.index.scores.side_effect = ranked
        q = "那时海洋生物褪色是怎么回事？"
        v = self.preview(q)
        self.assertEqual(v["retrieval"], "hybrid")
        self.assertEqual([r["text"] for r in v["records"]], [self.rows[1].text])
        self.agent.index = None
        self.assertNotEqual(self.preview(q).get("records"), v["records"])
        self.model.assert_not_called()

    def test_plans_require_evidence_even_with_enough_style_samples(self):
        q = "你当时的人生规划是什么"
        rows = [row("怎么检查一道数学题的答案", i) for i in range(10)]
        self.agent = PersonalAgent(Daybook(rows), self.model)
        self.assertEqual(self.preview(q), {"kind":"no_match"})
        rows.extend([row("以后我可能偏向工程设计，暂时还没选好专业", 5, chat="future"),
                     row("我在考虑读研还是先去工作", 4, chat="path")])
        self.agent = PersonalAgent(Daybook(rows), self.model)
        v = self.preview(q)
        self.assertTrue(v["required"])
        self.assertEqual({r["text"] for r in v["records"]}, {r.text for r in rows[-2:]})
        self.model.return_value = json.dumps(dict(body="先找到想做的事，一步步试试看吧", refs=[1]))
        self.assertEqual(self.send(v, q)["kind"], "unsupported")
        self.assertIn("三到五句", self.packet()[0])

    def test_more_follows_the_subject_and_discovers_new_evidence(self):
        for q in ("能多说一些吗", "再展开讲讲", "说具体点？", "可以详细说说吗", "举个例子"):
            self.assertTrue(elaboration(q), q)
        self.assertFalse(elaboration("还有什么有意思的事情"))
        self.assertFalse(elaboration("能多说些关于摄影的事吗"))
        rows = [row("我更想研究珊瑚礁为什么会白化", minutes=6, chat="lab"),
                row("我想研究藻类的生长条件", minutes=4, chat="other"),
                row("珊瑚礁那边的水温数据也要收集吗", minutes=2, chat="lab"),
                row("实验室明天才有新结果", minutes=-1, chat="lab")]
        self.agent = PersonalAgent(Daybook(rows), self.model)
        q = "那当时的科研方向呢"
        plan = self.preview(q)
        self.model.return_value = json.dumps(dict(body="我在想珊瑚白化的问题", refs=[1]))
        use = [next(i for i,r in enumerate(plan["records"]) if "珊瑚" in r["text"])]
        parent = self.send(plan, q, use=use)["context"]
        for more in ("能多说一些吗", "再详细点"):
            v = self.preview(more, parent=parent)
            self.assertEqual(v["expandedFrom"], q)
            self.assertTrue(v["required"])
            self.assertIn("珊瑚", str(v["records"]))
            self.assertIn("水温", str(v["records"]))
            self.assertNotIn("藻类", str(v["records"]))
            self.assertNotIn("新结果", str(v["records"]))
            parent = self.send(v, more, parent=parent)["context"]
            instructions, packet = self.packet()
            self.assertIn("四到七句", instructions)
            self.assertNotIn("通常只回一句", instructions)
            self.assertIn("上轮已引用的本轮编号", packet)

    def test_side_stories_exclude_exercises_and_cannot_invent_a_scene(self):
        rows = [row("矩阵乘法有什么有意思的性质", 1), row("我最近在学钢琴，想练四手联弹", 3),
                row("我喜欢夜跑，也对街舞很感兴趣", 4), row("这段程序的意思是什么", 2)]
        self.agent = PersonalAgent(Daybook(rows), self.model)
        q = "还有什么有意思的事情"
        plan = self.preview(q)
        self.assertEqual({r["text"] for r in plan["records"]}, {r.text for r in rows[1:3]})
        self.model.return_value = json.dumps(dict(body="我喜欢夜跑，前天我还拉了几个同学在广场办演奏会。", refs=[1,2]))
        fallback = self.send(plan, q)
        self.assertTrue(fallback["excerptsOnly"])
        self.assertNotIn("演奏会", str(fallback))
        self.assertEqual(fallback["sources"], plan["records"])
        self.model.return_value = json.dumps(dict(body="我最近在学钢琴，想练四手联弹。", refs=[1,2]))
        result = self.send(plan, q)
        self.assertFalse(result["excerptsOnly"])

    def test_local_vectors_rebuild_on_text_changes_and_only_score_visible_rows(self):
        if not semantic.MODEL.exists():
            self.skipTest("Optional offline model not installed")
        with TemporaryDirectory() as folder, patch.object(semantic, "CACHE", Path(folder) / "test.npz"):
            idx = semantic.open_local(self.agent.items)
            self.assertIsNotNone(idx)
            visible = self.agent.items[:2]
            scores = idx.scores("海水升温对礁石生物的影响", visible)
            self.assertEqual(set(scores), set(visible))
            self.assertTrue(all(-1.001 <= v <= 1.001 for v in scores.values()))
            self.assertNotIn(self.rows[1].text.encode(), semantic.CACHE.read_bytes())
            self.assertEqual(idx.vectors.shape[0], len(self.agent.items))
            idx2 = semantic.open_local(visible)
            self.assertEqual(idx2.vectors.shape[0], 2)
            self.assertEqual(scores, idx2.scores("海水升温对礁石生物的影响", visible))

    def test_user_can_send_both_types_of_context_independently(self):
        rows = [row("我觉得还是选紫色的吧", 10+i) for i in range(9)]
        self.agent = PersonalAgent(Daybook(rows+self.rows), self.model)
        v = self.preview(offerExamples=True)
        self.assertTrue(v["style"])
        self.assertTrue(v["examples"])
        self.assertFalse({m["text"] for m in v["records"]} & {s["text"] for s in v["examples"]})
        self.model.return_value = json.dumps(dict(body="想研究高温怎么影响珊瑚", refs=[1]))
        self.send(v, use=[0], offerExamples=True, useExamples=[0])
        _, packet = self.packet()
        self.assertEqual(packet["原话"], [dict(v["records"][0], 编号=1)])
        self.assertEqual(packet["参考样例"], v["examples"][:1])
        self.assertIn("风格画像", packet)
        self.assertNotIn("藻类", str(packet))
        self.send(v, use=[0], offerExamples=True)
        self.assertNotIn("参考样例", self.packet()[1])
