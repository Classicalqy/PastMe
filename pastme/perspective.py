"""Time-local signals for personal chat. Default hints use a closed vocabulary.

Source turns stay attached to the signals for ranking and optional local review.
Never use a model reply, an assistant message, or a later turn as evidence.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
import re

from .daybook import MATCH
from .persona import paired
from .profile_source import Turn


DECISION_DAYS = 180
STATE_DAYS = 7
TRAVEL = re.compile(r"高铁|行程|航班|机票|火车|慢车|快车|晚到|早到|换乘|直达|转车|赶车|路费|车票|出行|转机|坐车|路上|打车|地铁")
CHOICE = re.compile(r"选|更想|宁愿|优先|倾向|宁可|哪个好|纠结|愿意|在意|取舍|还是|更喜欢")
REPORTED = re.compile(r"(?:他|她|别人|对方|朋友|同学|老师|你)(?:们)?(?:说|想|喜欢|觉得|认为|决定|选)|[“「『\"]|如果我是|扮演")
STANCE = re.compile(
    r"我(?:还是|其实|个人|比较|更|会|宁可|宁愿|就|想|最后|决定|打算|倾向于?)*"
    r"(?:比较|更|最|还是)?(?:喜欢|想要?|在意|看重|希望|愿意|倾向于?|宁愿|宁可|优先|选|买|坐|要|决定|偏好|觉得|认为)|"
    r"(?:那|就|算了，?)?还是(?:选|买|坐|用|要|去|想)|^(?:选|买|坐|就选|优先|宁愿|宁可|倾向于?)")
REJECT = re.compile(r"我(?:还是|其实|个人|很|比较|真的)?(?:不太|更不|不|没那么)(?:喜欢|想|愿意|要|选|买|坐|希望)|我(?:讨厌|不考虑|放弃)|^(?:不要|不用|不需要|不想)")
UNCERTAIN = re.compile(r"怎么选|选哪|还是说|是不是|要不要|是否|该不该|能不能|可不可以|为什么|[?？]|[吗呢]$|哪个好")
CONDITIONS = (
    ("赶时间时", r"(?<!不)赶时间|赶不上|来不及|时间紧|早八|第二天.{0,4}(?:考试|上课|开会)"),
    ("不赶时间时", r"不赶时间|时间充裕|不着急|时间足够"),
    ("预算有限时", r"预算有限|预算不够|没钱|经费有限"),
    ("有空时", r"有空|有时间|放假|周末"),
    ("刚入门时", r"刚开始|新手|初学|入门"),
    ("只能选一项时", r"只能选|只选一|二选一"),
)

# Only the object of a stated preference is matched. A price mentioned in
# another clause, or a reason for rejecting an option, is not a positive vote.
TRADEOFFS = (
    ("出行取舍", "省钱", r"便宜|省钱|省下|省点钱|省路费|少花|价格低|低价|性价比|省.{1,4}块"),
    ("出行取舍", "省时间", r"早到|快点的|省时间|快的|快车|节省时间|时间短|速度快|早点到|少花时间"),
    ("出行取舍", "少换乘", r"直达|不转车|不换乘|少换乘|少折腾|不转机"),
    ("出行取舍", "保证休息", r"睡个?好觉|睡眠|睡一觉|多睡|休息好|保证休息"),
    ("表达详略", "简短直接", r"简短|简洁|精简|短一点|简练|言简意赅|简单点"),
    ("表达详略", "展开细节", r"详细|具体一点|展开说|完整.{0,3}过程|每一步|细节"),
    ("表达详略", "只给结论", r"只.{0,3}(?:答案|结果|结论)|直接.{0,3}(?:结果|答案|结论)"),
    ("交流语气", "自然随意", r"随意|口语|自然点|自然一|轻松点"),
    ("交流语气", "正式严谨", r"正式|书面|严谨"),
    ("学习方式", "动手验证", r"动手|自己搭|自己做|亲手|先试|跑一下|做实验|实际操作|自己实现"),
    ("学习方式", "先弄清原理", r"理论|原理|先理解|先推导|先弄明白|数学推导"),
    ("学习方式", "结合例子理解", r"举.{0,3}例|举例|具体的?例子|实例"),
    ("学习方式", "直观理解", r"直观|直觉|几何意义|形象|通俗"),
    ("方案取舍", "降低复杂度", r"简单点|简单的|更简单|简化|方便|省事"),
    ("方案取舍", "控制改动范围", r"最小改|尽量少改|只改|改动.{0,3}小"),
    ("方案取舍", "保持原有做法", r"保持原|保留原|沿用|维持原|不改动|不改现"),
    ("休闲方式", "独处", r"一个人|独处|自己待|自己呆"),
    ("休闲方式", "结伴", r"和朋友|跟朋友|大家一起|找人一起|结伴"),
)
INTERESTS = (
    ("摄影", r"摄影|拍照|拍照片"), ("电影", r"看电影|电影"), ("动画", r"看番|动画|动漫"),
    ("弹琴", r"弹琴|弹钢琴|弹吉他"), ("阅读", r"看书|读书|看小说"), ("音乐", r"听歌|听音乐"),
    ("旅行", r"旅游|旅行"), ("骑行", r"骑行|骑车"), ("运动", r"跑步|打球|运动"),
    ("游戏", r"玩游戏|打游戏"), ("做饭", r"做菜|做饭|烘焙"),
    ("写作", r"写作|写诗|写小说"), ("画画", r"画画|绘画|素描"),
    ("散步", r"散步|逛街|出去走"), ("编程", r"编程|写代码"),
)
HABITS = (
    ("拿反例检验说法", r"反例|那为什么不|反过来|不成立|矛盾|不一定|但是.{0,8}(?:不对|不应该|为什么)"),
    ("改动一个条件再试", r"那如果|如果.{1,24}(?:呢|会怎样|会不会)|换成.{1,15}呢|那假如|假设.{1,18}呢"),
    ("用自己的话复述确认", r"也就是说|所以.{0,12}是不是|可以理解为|相当于|你的意思"),
    ("先问清理由或依据", r"为什么|为啥|怎么证明|怎么推导|依据是什么|有证据|有出处"),
    ("不合适就改主意", r"算了|还是换|我改主意|换一个|换一部|我想了想|还是不要|我觉得不太"),
    ("做选择前先比具体差别", r"有什么(?:区别|不同)|区别在哪|哪个更|相比之下|差多少|相比.{1,14}呢"),
    ("先排除不想要的选项", r"^我?(?:不想|不要|不用|不需要|不考虑)|先排除|排除掉"),
    ("先给出自己的猜测再核对", r"我(?:感觉|猜|认为|觉得).{1,36}(?:对吗|[?？]|是不是|应该|可能|好像)"),
    ("不确定时先补一个限制", r"^(?:那|但是|不过)?(?:只需要|只要|只考虑|只用|尽量|最好|能否只|只想)"),
)


def topics(text):
    labels = {name for name, pattern in MATCH if pattern.search(text)}
    if TRAVEL.search(text):
        labels.add("旅行与交通")
    return labels


@dataclass(frozen=True)
class Decision:
    row: Turn
    axis: str
    option: str
    positive: bool
    condition: str

    @property
    def cue(self):
        if self.positive:
            return "偏向" + self.option
        return "不倾向" + {"省钱": "低价选项", "省时间": "更快的选项"}.get(self.option, self.option)


def decision(row, preceding=None):
    """Read the final stance, including corrections. Abstain on questions."""
    text = row.text.strip()
    if REPORTED.search(text) or UNCERTAIN.search(text):
        return None
    condition = ""
    if re.search(r"如果|假如|要是|假设|只要|除非|的时候|的话", text):
        condition = next((name for name, pattern in reversed(CONDITIONS)
                          if re.search(pattern, text)), "特定条件下")
    # A later explicit decision in the same message supersedes the first.
    clauses = re.split(r"[，,。！!；;\n]|但是|不过|算了", text)
    for i in range(len(clauses)-1, -1, -1):
        clause = clauses[i].strip()
        reject = REJECT.search(clause)
        stance = reject or STANCE.search(clause) or re.match(r"最好|希望|尽量|想要|请尽量", clause)
        if not stance or re.search(r"不是|不能说|觉得.{0,3}不|没说|未必", clause):
            continue
        obj = clause[stance.end():].removeprefix("还是")
        if re.search(r"还是|或者|不如|不[买选坐用要]|不太|不喜欢|不想|不便宜|不省|不快", obj):
            continue
        # Keep an explicit benefit attached to a choice even when it comes
        # after the comma. Merely accepting a cost ('多花钱也行') is weaker.
        if not reject and i+1 < len(clauses):
            reason = re.match(r"(?:因为|这样|为了|能|可以|能多|能省)?(省下|省钱|省时间|少花时间|少换乘|不换乘|多睡)", clauses[i+1])
            if reason:
                obj += reason[1]
        # Prefer the first criterion, e.g. '选便宜的，晚到也行'.
        matches = []
        for axis, option, pattern in TRADEOFFS:
            m = re.search(pattern, obj)
            if m:
                if axis == "出行取舍" and not TRAVEL.search(text) and not (
                        preceding and TRAVEL.search(preceding.text)):
                    axis = "花费与时间"
                matches.append((m.start(), -len(m[0]), axis, option))
        if matches:
            _, _, axis, option = min(matches)
            return Decision(row, axis, option, not reject, condition)
        if re.search(r"喜欢|偏好|讨厌", stance[0]):
            for option, pattern in INTERESTS:
                if re.search(pattern, obj):
                    return Decision(row, "兴趣", option, not reject, condition)
    return None


def decisions(sample):
    previous = {}
    for row, _ in sample:
        before = previous.get(row.previous)
        before = before if before and paired(before, row) else None
        previous[row.key] = row
        choice = decision(row, before)
        if choice:
            yield choice


def preferences(choices, question):
    """At most one vote per conversation and criterion, with dissent visible."""
    groups = defaultdict(dict)
    for c in choices:
        key = (c.axis, c.condition, c.option if c.axis == "兴趣" else "")
        groups[key][c.row.chat] = c
    query = topics(question)
    interests = {option for option, pattern in INTERESTS if re.search(pattern, question)}
    broad = re.search(r"有空|周末|休息|喜欢|闲|放松|想干|做什么|干嘛|兴趣", question)
    relevant = {
        "出行取舍": "旅行与交通" in query,
        "花费与时间": re.search(r"贵|钱|便宜|预算|时间|价格|小时", question),
        "学习方式": re.search(r"学|实践|择校|实验|研究|暑研|实习|理论|原理|动手|选课", question),
        "表达详略": re.search(r"写|回复|措辞|怎么回|怎么说|讲解|介绍", question),
        "交流语气": re.search(r"说|朋友|回[复他她]|交流|语气|写信", question),
        "方案取舍": re.search(r"方案|代码|改|设计|做法|功能|实现|项目|工具", question),
        "休闲方式": broad,
    }
    ranked = []
    for (axis, condition, interest), by_chat in groups.items():
        direct = interest in interests if interest else bool(relevant[axis])
        if not direct and not (broad and axis == "兴趣"):
            continue
        # Do not silently turn a conditional decision into a general rule.
        if condition and not any(name == condition and re.search(pattern, question)
                                 for name, pattern in CONDITIONS):
            continue
        values = list(by_chat.values())
        votes = defaultdict(list)
        for c in values:
            votes[c.option, c.positive].append(c)
        group = max(votes.values(), key=lambda g: (len(g), max(c.row.stamp for c in g)))
        latest = max(group, key=lambda c: c.row.stamp)
        alternative = [c for c in values if (c.option, c.positive) != (latest.option, latest.positive)]
        n, other = len(group), len(alternative)
        strength = "有分歧" if other else "多次" if n >= 2 else "单次"
        signal = dict(topic=axis, cue=latest.cue, condition=condition, count=n, counter=other,
                      strength=strength, last=latest.row.day)
        if alternative:
            different = max(alternative, key=lambda c: c.row.stamp)
            signal["alternative"] = different.cue
        ranked.append(((bool(condition), direct, n-other, latest.row.stamp), signal, latest.row))
    ranked.sort(key=lambda r: r[0], reverse=True)
    return [(signal, row) for _, signal, row in ranked[:3]]


def habits(sample):
    """Require a real linked follow-up and independent conversations."""
    rows = {r.key: r for r, _ in sample}
    linked = [r for r, _ in sample if r.previous in rows and paired(rows[r.previous], r)
              and not REPORTED.search(r.text)]
    found = []
    for cue, pattern in HABITS:
        chats = {r.chat for r in linked if re.search(pattern, r.text)}
        if len(chats) >= 2:
            found.append(dict(cue=cue, count=len(chats)))
    return sorted(found, key=lambda entry: -entry["count"])[:2]


# Broad domains from the daybook are not precise enough to distinguish e.g.
# an experiment that has just finished from a new question about its result.
FOCUS = (
    ("输入顺序与模型表现", r"打乱.{0,8}(?:顺序|序列)|时间顺序|序列顺序"),
    ("记忆机制", r"记忆能力|记忆任务|怎么记住|需要记忆|能量景观"),
    ("测量误差", r"温漂|仪器漂移|测量误差|随机噪声"),
    ("实验对照", r"对照实验|做对照|安排对照|控制变量|消融实验"),
    ("模型评估", r"准确率|测试集|验证集|泛化|评估指标|性能对比"),
    ("模型训练", r"学习率|训练|梯度|损失函数|收敛|过拟合"),
    ("调试", r"排查|调试|报错|出错|故障|不稳定"),
    ("论文修改", r"审稿|修改论文|改稿|投稿|返修|rebuttal"),
    ("口头报告", r"组会|汇报|答辩|演讲"),
    ("课程选择", r"选课|选哪门|退课"),
    ("实习选择", r"暑研|实习"),
    ("行程安排", r"行程|路线|换乘|转车|机票|高铁|航班|车票"),
    ("照片处理", r"曝光|调色|修图|照片"),
    ("乐器入门", r"学.{0,3}(?:吉他|钢琴|小提琴|乐器)|乐器.{0,4}好学"),
    ("影片选择", r"看哪部|选片|电影推荐|推荐.{0,4}电影"),
    ("措辞", r"措辞|怎么回|语气|礼貌|委婉"),
)
UNSURE = re.compile(r"纠结|犹豫|不确定|没想好|没想明白|没弄懂|不明白|还不知道|没决定|搞不懂|"
                    r"没解决|没搞定|没搞懂|没看懂|想不通|不知道.{0,4}(?:该|选|怎么)|卡在|拿不准|困惑|弄不清")
CURIOUS = re.compile(r"我想知道|好奇|想搞清|想弄清|要不要|选哪个|怎么选|还是.{1,12}[呢吗？?]|真的.{1,18}吗")
RESOLVED = re.compile(r"(?<!没)(?<!不)(?:解决了|搞定了|想好[了啦]|弄懂了|决定了|选好了|想明白了|搞明白了|"
                      r"弄明白了|明白了|弄清楚了|做完了|跑完了|完成了|成功了|放弃了)|"
                      r"^我?(?:已经|最终|还是|最后)?(?:决定|选了|改成|就选|取消了)|不纠结了|不做了")
IN_PROGRESS = re.compile(r"^(?:我|这两天|最近|目前|现在|今天|刚才)*(?:正在|在(?:忙|学|找|选|算|试|写|读|改|看|想|做|调|跑|准备|整理|研究|设计|复习)|刚开始)")
INTENT = re.compile(r"^(?:我|这两天|最近|目前|现在|今天|明天|周末|接下来|下周)*(?:想[去试看买学做]|打算|准备|计划|考虑|要去|想要)")
ASK_FUTURE = re.compile(r"想问|问问未来|问未来|好奇|有什么.{0,5}(?:没想|没解决|疑问|困惑)|还在纠结")
FOLLOW_UP = re.compile(r"为什么|怎么|如何|哪个|有没有|能否|能不能|是不是|区别|如果|意味着|多少|什么|吗$|呢$|[?？]")


@dataclass(frozen=True)
class Moment:
    row: Turn
    kind: str
    topic: str
    focus: str

    def hint(self, start):
        return dict(kind=self.kind, topic=self.topic, focus=self.focus,
                    daysAgo=(start.date() - self.row.stamp.date()).days)


def moment_kind(text):
    if REPORTED.search(text):
        return None
    if re.search(r"不(?:再)?(?:纠结|犹豫|困惑)了", text) and not UNCERTAIN.search(text):
        return "完结"
    if UNSURE.search(text):
        return "未决"
    if CURIOUS.search(text):
        return "疑问"
    if RESOLVED.search(text) and not UNCERTAIN.search(text):
        return "完结"
    if IN_PROGRESS.search(text):
        return "在做"
    if INTENT.search(text):
        return "计划"
    return None


def moments(sample):
    """Replay in chronological order. A question alone never proves it stayed open."""
    active = {}
    previous = {}
    for row, labels in sample:
        kind = moment_kind(row.text)
        focus = next((name for name, pattern in FOCUS if re.search(pattern, row.text, re.I)), "")
        topic = labels[0] if labels else ""
        before = previous.get(row.previous)
        if before and paired(before.row, row) and row.stamp - before.row.stamp <= timedelta(minutes=45):
            if not topic and not focus:
                topic, focus = before.topic, before.focus
            if (not kind and ((topic and topic == before.topic) or (focus and focus == before.focus))
                    and FOLLOW_UP.search(row.text) and not REPORTED.search(row.text)):
                kind = "追问"
        previous[row.key] = Moment(row, kind or "", topic, focus)
        if not kind:
            continue
        candidates = [s for s in active.values() if s.row.chat == row.chat]
        # With no new subject, only continue an adjacent or unambiguous thread.
        same = [s for s in candidates if
                (focus and focus == s.focus) or (topic and topic == s.topic and not (s.focus and focus))
                or (not topic and not focus and (paired(s.row, row) or len(candidates) == 1))]
        last = max(same, key=lambda s: s.row.stamp, default=None)
        if kind == "完结":
            for s in same:
                del active[s.row.key]
            continue
        if last:
            topic, focus = topic or last.topic, focus or last.focus
            if kind == "追问" and last.kind != "追问":
                continue
            if kind in ("未决", "疑问") or last.kind == kind or last.kind in ("计划", "追问"):
                del active[last.row.key]
        if not topic and not focus:
            if CHOICE.search(row.text):
                focus = "选择与取舍"
            elif kind in ("未决", "疑问"):
                focus = "原因" if re.search(r"为什么|原因|原理", row.text) else "尚无明确话题"
            else:
                continue
        active[row.key] = Moment(row, kind, topic, focus)
    return list(active.values())


def recent(sample, start):
    return moments([(r, labels) for r, labels in sample if r.stamp >= start - timedelta(days=STATE_DAYS-1)])


def relevant_state(active, question):
    labels = topics(question)
    focus = {name for name, pattern in FOCUS if re.search(pattern, question, re.I)}
    broad = ASK_FUTURE.search(question) or re.search(r"有空|空闲|突然|周末|放假|最近|想做什么|未来|后来|告诉你|近况", question)
    ranked = []
    for s in active:
        match = s.topic in labels or s.focus in focus
        if not match and (labels or focus) and not broad:
            continue
        priority = {"未决": 4, "疑问": 3, "在做": 2, "计划": 1, "追问": 0}[s.kind]
        ranked.append(((match, priority, s.row.stamp), s))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    chosen = []
    for _, s in ranked:
        if not any((s.topic, s.focus) == (prev.topic, prev.focus) for prev in chosen):
            chosen.append(s)
        if len(chosen) == 2:
            break
    return chosen
