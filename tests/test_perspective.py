"""End-to-end checks with independent, synthetic histories and a local spy."""

from datetime import datetime, timedelta
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from pastme import perspective, phrasing, profile_rag
from pastme.agent import UnknownContext
from pastme.cloud import ProviderError
from pastme.coverage import LOCAL_TIME
from pastme.daybook import Daybook
from pastme.personal import MAX_AGE, MAX_TURNS, PersonalAgent, _sample, conversation_focus
from pastme.profile_source import Turn


NOW = datetime(2025, 12, 14, 15, tzinfo=LOCAL_TIME)
TRIP = "直达车贵一百，转车晚到一小时，你会怎么选？"


def turn(text, minute, chat="A", **kwargs):
    return Turn(NOW+timedelta(minutes=minute), chat, f"{chat}{minute}", text, **kwargs)


def padded(*rows):
    return [turn("解释一下函数的定义", i-20000, "neutral") for i in range(8)] + list(rows)


def sample(rows, at=NOW):
    start=at.replace(hour=0,minute=0)
    return _sample(Daybook(rows),start,at+timedelta(minutes=1),perspective.DECISION_DAYS)


def preferences(rows, question=TRIP):
    decisions=perspective.decisions(sample(rows))
    return [p for p,_ in perspective.preferences(decisions, question)]


def recent(rows, question, at=NOW):
    start=at.replace(hour=0,minute=0)
    moments=perspective.recent(sample(rows, at),start)
    return [m.hint(start) for m in perspective.relevant_state(moments,question)]


class ChoiceTests(TestCase):
    def test_same_style_opposite_choices_reach_profile(self):
        cases = [
            ("这两班高铁哪个比较合适", "如果到站时间差两个小时呢",
             "我觉得还是买便宜那班高铁，晚到两小时没事", "我觉得还是买早到那班高铁，多花两百块没事"),
            ("这两班航班有什么区别", "如果都可以带行李呢",
             "那还是选便宜的航班吧，我可以晚点到", "那还是选早到的航班吧，我可以多花钱"),
            ("去海边有哪些交通方式", "汽车和火车要坐多久",
             "坐慢车吧，省下这笔钱", "坐快车吧，多花点也行"),
        ]
        for side, expected in [(2, "偏向省钱"), (3, "偏向省时间")]:
            rows = []
            for i, case in enumerate(cases):
                for j, line in enumerate([*case[:2], case[side]]):
                    t = (i-3)*1440+j
                    rows.append(turn(line, t, str(i), previous=f"{i}{t-1}" if j else None))
            signals=profile_rag.signals(sample(rows),NOW.replace(hour=0),TRIP,None)
            self.assertIn(expected,str(signals))
            self.assertEqual(preferences(rows)[0]["count"],3)
            self.assertFalse(any(r.text in str(signals) for r in rows))

    def test_context_conflict_and_no_foreknowledge(self):
        rows = padded(turn("这两班高铁差几个小时", -9),
                      turn("我还是选便宜的", -8, previous="A-9"),
                      turn("还是选便宜的高铁", -7),
                      turn("我更喜欢早到的高铁", 0, "B"))
        v = preferences(rows)
        self.assertEqual(v, preferences([*rows, turn("我选便宜的高铁", 1, "future")]))
        cue = v[0]
        self.assertEqual((cue["count"], cue["counter"], cue["strength"]), (1, 1, "有分歧"))
        self.assertEqual(preferences(rows, "你会怎么回复朋友"), [])
        self.assertEqual(preferences(rows[:-2])[0]["topic"], "出行取舍")

    def test_abstains_and_respects_conditions_and_rejections(self):
        rows = padded(turn("我喜欢便宜的高铁吗", -10), turn("朋友说我喜欢便宜的高铁", -9),
                      turn("我选便宜的高铁", -8, excluded=True),
                      turn("我选便宜的高铁", -7, form="material"),
                      turn("我选便宜的高铁，密码忘了", -6),
                      turn("我选便宜的高铁", -181*1440),
                      turn("如果赶时间，我会选早到的高铁", -5))
        self.assertEqual(preferences(rows), [])
        cue = preferences(rows, "如果赶时间，怎么选高铁")[0]
        self.assertEqual(cue["condition"], "赶时间时")
        rows.append(turn("我不想坐便宜的高铁", -1))
        self.assertEqual(preferences(rows)[0]["cue"], "不倾向低价选项")

    def test_requires_linked_habits_in_separate_chats(self):
        rows = padded(turn("我为什么要这样选", -8))
        for chat in ("a", "b"):
            rows += [turn("这两个选项差别在哪", -6, chat),
                     turn("那如果反过来呢", -5, chat, previous=chat+"-6")]
        habits = perspective.habits(sample(rows))
        self.assertEqual(habits[0]["count"], 2)
        self.assertEqual(perspective.habits(sample(rows[:-1])), [])


class MomentTests(TestCase):
    def test_linked_questions_signal_attention_not_an_unresolved_problem(self):
        rows = padded(turn("这个实验有什么注意事项", -4), turn("为什么这样做呢", -2, previous="A-4"))
        v = recent(rows, "如果有空你想做什么")
        self.assertEqual(v[0]["kind"], "追问")
        self.assertEqual(v[0]["topic"], "物理与电子")
        self.assertNotIn("为什么这样做呢", str(v))
        rows.append(turn("我明白了", 0, previous="A-2"))
        self.assertFalse(recent(rows, "如果有空你想做什么"))

    def test_replay_at_minute_and_expiry(self):
        rows = padded(turn("我在做一个实验", -8),
                      turn("打乱顺序以后准确率不变，我还没想明白", -5, previous="A-8"),
                      turn("我已经想明白了", 1, previous="A-5"),
                      turn("准备去看电影", -4, "B"),
                      turn("我不确定选哪门课", -7*1440, "old"))
        q = "你想问未来的我什么？"
        state = recent(rows,q)
        self.assertEqual(state,recent([r for r in rows if r.stamp<=NOW],q))
        self.assertEqual(state[0]["kind"], "未决")
        self.assertEqual(state[0]["focus"], "输入顺序与模型表现")
        self.assertNotIn("课程选择", str(state))
        self.assertNotIn("准确率不变", str(state))
        after = recent(rows,q,NOW+timedelta(minutes=1))
        self.assertNotIn("未决", str(after))
        self.assertEqual({s["kind"] for s in after}, {"计划", "在做"})

    def test_recall_prioritizes_open_thread_without_exporting_other_text(self):
        rows = [turn("课程没选好，我还在纠结选课", -4),
                turn("我计划看电影", -3, "B"), turn("我还不确定去哪里旅行", -2, "C"),
                turn("我已经决定了", -1, "C", previous="C-2"),
                turn("我还没想好怎么改论文", 0, "D")]
        model = Mock(return_value='{"refs":[1],"body":"课后来选好了吗"}')
        agent = PersonalAgent(Daybook(rows), model)
        args = dict(date="2025-12-14", clock="15:00", mode="memory", question="你想问未来的我什么？")
        v = agent.query(dict(args, action="preview"))
        self.assertEqual(v["openIndices"], [0,1])
        self.assertEqual([r["text"] for r in v["records"]], [rows[0].text,rows[-1].text])
        agent.query(dict(args, action="send", preview=v["preview"], use=[0]))
        packet = json.loads(model.call_args.args[0][1]["content"])
        self.assertEqual(packet["近期疑问编号"], [1])
        self.assertNotIn("改论文", str(packet))

    def test_topic_label_does_not_hide_better_match(self):
        rows = [turn("这段序列打乱以后准确率几乎没变，需要记忆吗", -30),
                turn("我在学一个模型", -2, "B")]
        agent = PersonalAgent(Daybook(rows), Mock())
        v = agent.query(dict(date="2025-12-14", mode="memory", action="preview",
                             question="后来我们做的那个记忆模型，准确率还挺高的。"))
        self.assertIn(rows[0].text, str(v["records"]))


class PhrasingTests(TestCase):
    def setUp(self):
        self.rows = padded(turn("我觉得还是选紫色的吧", -7),
                           turn("好吧我也想吃菠萝😂", -6, "B"),
                           turn("但是墨绿色真的不行吗🤔", -5, "C"),
                           turn("我觉得skyline很好看", -4, "D"),
                           turn("我觉得这个密码很不错", -3, "E"),
                           turn("我觉得那个好看", -2, "F", excluded=True),
                           turn("请帮我选择下周的蛋糕", -1, "G"),
                           turn("我觉得海蓝色也可以", 1, "H"))
    def test_selects_by_intent_and_uses_closed_vocabulary(self):
        rows=sample(self.rows)
        patterns = [p for p,_ in phrasing.select(rows,TRIP)]
        self.assertEqual(patterns[0], dict(scene="取舍", pattern="我觉得还是□吧"))
        for q, kind in [("朋友问蛋糕，怎么回他", "接话"), ("这真的合理吗", "质疑")]:
            self.assertEqual(phrasing.select(rows,q)[0][0]["scene"], kind)
        for word in ("墨绿", "紫色", "skyline", "菠萝", "密码", "海蓝色", "好看", "蛋糕"):
            self.assertNotIn(word, str(patterns))


class DialogueTests(TestCase):
    def setUp(self):
        self.model = Mock()
        self.rows = padded(turn("我还没想明白，打乱顺序准确率真的会掉吗", -9),
                           turn("好吧那我觉得看电影也可以😂", -5, "B"))
        self.agent = PersonalAgent(Daybook(self.rows), self.model)
        point = dict(date="2025-12-14", clock="15:00")
        snap = self.agent.query(dict(point,action="portrait"))
        self.base = dict(point, mode="voice", portraitId=snap["id"])

    def respond(self, question, body, parent=None, mode="voice"):
        args = dict(self.base, question=question, parent=parent, mode=mode)
        memory = mode == "memory"
        v = self.agent.query(dict(args, action="preview" if memory else "profile_preview"))
        self.assertEqual(v["kind"], "preview")
        self.model.return_value = json.dumps(dict(body=body, refs=[1] if memory else []))
        send = dict(args, action="send" if memory else "profile", preview=v["preview"], use=[0] if memory else [])
        result = self.agent.query(send)
        prompt = self.model.call_args.args[0]
        return result["context"], v, json.loads(prompt[1]["content"]), prompt[0]["content"]

    def test_scoped_multiturn_context_is_bounded_and_can_branch(self):
        parent = None
        for i in range(MAX_TURNS+3):
            parent, v, packet, _ = self.respond(f"来信第{i}轮", f"回答第{i}轮", parent)
            if i == 0:
                first = parent
            self.assertEqual(packet["表达样例"],[])
            self.assertEqual(v["contextTurns"], min(i, MAX_TURNS))
            turns = packet.get("较早对话", []) + ([packet["上一轮对话"]] if i else [])
            self.assertEqual([t["来信"] for t in turns],
                             [f"来信第{j}轮" for j in range(max(0,i-MAX_TURNS),i)])
        _, fork, packet, _ = self.respond("换个话题吧", "好", first)
        self.assertEqual(fork["contextTurns"], 1)
        self.assertNotIn("回答第1轮", str(packet))
        _, fresh, _, _ = self.respond("重新聊吧", "好")
        self.assertEqual(fresh["contextTurns"], 0)

    def test_future_revelations_remain_dialogue_and_short_answers_continue(self):
        p, v, packet, instruction = self.respond("你想问未来的我什么？", "顺序打乱以后呢？", mode="memory")
        self.assertIn("对方邀你提问", instruction)
        self.assertEqual(packet["近期疑问编号"], [1])
        p, _, reply, instruction = self.respond("后来换了任务", "那就说得通了", p, mode="memory")
        self.assertIn("别接连发问", instruction)
        self.assertEqual(packet["原话"], reply["原话"])
        _, _, follow, _ = self.respond("那你现在怎么想", "还拿不准", p, mode="memory")
        self.assertEqual(follow["上一轮对话"]["来信"], "后来换了任务")
        self.assertNotIn("换了任务", str(follow["原话"]))
        self.assertNotIn("换了任务", str(follow["风格统计"]))
        _, _, _, instruction = self.respond("告诉你，后来这个实验成功了", "换了什么条件吗")
        self.assertIn("未来消息", instruction)

    def test_old_turns_expire_even_with_newer_parent(self):
        with patch("pastme.personal.monotonic", return_value=10):
            p, *_ = self.respond("旧问题", "旧回答")
        with patch("pastme.personal.monotonic", return_value=60):
            last, *_ = self.respond("新问题", "新回答", p)
        args = dict(self.base, question="继续", action="profile_preview", parent=last)
        with patch("pastme.personal.monotonic", return_value=100):
            v = self.agent.query(args)
        with patch("pastme.personal.monotonic", return_value=10+MAX_AGE):
            with self.assertRaises(ProviderError):
                self.agent.query(dict(args, action="profile", preview=v["preview"], use=[]))
            _, fresh, packet, _ = self.respond("继续", "嗯", last)
            self.assertEqual(fresh["contextTurns"], 1)
            self.assertNotIn("旧回答", str(packet))
            with self.assertRaises(UnknownContext):
                self.agent.query(dict(args, parent=p))

    def test_new_constraint_applies_to_original_choice_after_an_intervening_turn(self):
        p, *_ = self.respond(TRIP, "便宜的吧")
        p, *_ = self.respond("为什么会这么选？", "不急啊", p)
        history=next(reversed(self.agent.contexts.values()))
        focus=conversation_focus("其实第二天早上有考试",history,False)
        self.assertIn(TRIP,focus)
        self.assertEqual(conversation_focus("聊聊电影吧",history,False),"聊聊电影吧")
