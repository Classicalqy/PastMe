"""Local, time-weighted search of eligible user excerpts for personal chat."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import log1p
import re

from . import perspective
from .persona import TOPICS
from .retrieval import terms


MAX_RECORDS = 4
OVERVIEW_RECORDS = 6
DETAIL_RECORDS = 8
HALF_LIFE = 45
LIFE = frozenset({"日常与生活", "人文与社会", "乐器与演奏", "音乐与声音", "动画与追番", "电影与剧集",
                  "摄影与修图", "文学与艺术", "游戏与联机", "运动与赛事", "旅行与交通", "吃饭与做菜"})
DAILY = re.compile(r"生活|科研[之以]外|除了科研|放松|爱好|兴趣爱好|好玩|娱乐|开心|喜欢做|业余|消遣|休闲|空闲")
CURRENT = re.compile(r"今天|那天|这天|当天|这一天|那一天|今早|今晚")
DATE = re.compile(r"(?<!\d)((?:19|20)\d\d)(?:[年./-](1[012]|0?[1-9])(?:[月./-](3[01]|[12]\d|0?[1-9])[号日]?)?)?(?!\d)")
BROAD = re.compile(r"近况|在忙|忙什么|干什么|干嘛|做什么|想什么|聊什么|聊了|琢磨什么|想问|问未来|想对|"
                   r"想说|好奇|在意|纠结|犹豫|说说自己|过得")
PREFERENCE = re.compile(r"喜欢|感兴趣|偏[好爱向]|倾向|最爱|热爱|在意|关注|想做|想研究|研究兴趣|讨厌|不想做|兴趣")
RESEARCH = re.compile(r"科研|研究|课题|学术|实验室|论文方向|research", re.I)
EXCLUDE_RESEARCH = re.compile(r"(?:除了?|抛开|不谈|不算)科研|科研[以之]外|除研究.{0,4}外")
PLANNING = re.compile(r"人生(?:的)?(?:规划|计划|目标|方向|打算)|(?:职业|生涯|学业|发展)(?:生涯)?(?:的)?(?:目标|规划|方向|选择|打算)|"
                      r"(?:未来|以后|之后|将来|毕业后|往后|下一步|今后|过几年).{0,10}(?:打算|规划|计划|想做|干什么|做什么|职业|方向|发展|想去|怎么走)|"
                      r"(?:打算|想|计划).{0,6}(?:读博|读研|就业|深造|出国|毕业|从事|成为什么|往哪)|"
                      r"有什么(?:长远|长期)?(?:规划|打算)|接下来的路|未来的路|career plan", re.I)
STORIES = re.compile(r"(?:有意思|有趣|难忘|好玩|印象深刻)(?:的)?(?:事[情儿]?|经历|回忆|故事|瞬间|插曲|吗|呢|没|[？?]|$)|"
                     r"(?:讲|说|聊).{0,6}(?:趣事|故事)|(?:还有|发生).{0,6}趣事")
MORE = re.compile(
    r"^(?:那|ok|好[的啊]?|你|可以|能不能|能|请|再|能否|可不可以|要不|就|给我|跟我|然后|不妨|关于这个){0,6}"
    r"(?:多[说讲聊谈]|再[说讲聊谈]|[讲说谈聊]多|展开|具体|详细|细[说讲聊]|说[得的]?(?:更|再)?(?:具体|详细)|"
    r"补充|举[个些一]?例|接着|继续|多来点|还有呢|还有吗|多些细节)"
    r"[得的再更点一两些下儿个多例子说讲聊谈看听吧吗呢呀啊嘛么清楚细节具体详情展开地内容]*[？?。！!~…]*$", re.I)


def elaboration(question):
    return bool(MORE.fullmatch(re.sub(r"[\s，,]", "", question)))


# These describe the meaning of a broad question. They are input to the
# local encoder only, never facts inserted into the chat prompt.
OVERVIEWS = {
    "plans": "我今后想往什么方向发展？打算升学还是工作，职业目标和人生规划，有哪些选择和顾虑？",
    "research": "我对什么研究方向感兴趣？课题、专业、实验室和导师的选择，有哪些想做和不想做的方向？",
    "stories": "我的爱好和经历，日常生活中有趣的事",
}
PATH = re.compile(r"读博|博士|硕士|读研|考研|保研|升学|深造|直博|研究生|选专业|转专业|留学|暑研|暑期科研|"
                  r"职业|生涯|毕业后|就业|工作机会|找工作|实习|创业|求职|学术界|工业界|ph\.?d|summer (?:intern|research)", re.I)
OUTLOOK = re.compile(r"(?:我|自己).{0,16}(?:以后|未来|将来|职业|人生|前途|前景|发展方向|长远|毕业后)|"
                     r"(?:未来|以后|今后|将来|毕业后|长期|长远).{0,12}(?:我|想|希望|考虑|打算|准备|方向)|"
                     r"我.{0,20}(?:不太|不确定|纠结|没定|不想|想做|倾向|偏向|更偏|转向|看好).{0,30}(?:方向|领域|专业|行业|工作|职业|学术|科研|研究)|"
                     r"我.{0,14}(?:打算|计划|准备|想要|希望|决定|倾向|想去|想做|想当|想成为|想走|想从事).{0,14}(?:工作|工程|专业|行业|读|当|成为|方向|发展|领域|老师|医生|设计师|职业|公司)")
ACADEMIC = re.compile(r"课题|科研|研究|领域|实验室|学术|导师|老师|课题组|暑研|research|ph\.?d|neuroscience", re.I)
HOBBY = re.compile(r"爱好|喜欢|感兴趣|迷上|着迷|热爱|好玩|有趣|好笑|开心|有意思")
ACTIVITY = re.compile(r"我(?:们)?(?:在|去|刚|想去|打算|准备|买|看|拍|学|试|玩|最|喜欢|前几天|最近|已经|开始|又)|今天我|昨天我|兴趣爱好")
ASSIGNMENT = re.compile(r"练一下|帮我写|翻译|润色|考试|作业|练手|练习题|学术讨论|什么意思|如何修改|哪道题|解题")
FILLER = re.compile(
    r"今天|昨天|这一天|那天|当天|最近|现在|那会儿|那时候|这时候|当时|之前|以前|过去|"
    r"在忙|在做|在干|在想|是做|忙些|忙着|想学|想做|还在|最后|后来|准备|好像|关于|回事|"
    r"怎么样|为什么|为啥|能不能|可以|什么|感觉|记得|当初|说说|我想|那你|如何|"
    r"如果|只能|未来|问题|想问|问问|除了科研|科研[以之]外|有没有|爱好|兴趣|好玩|业余|生活|娱乐|"
    r"感兴趣|喜欢|偏好|最爱|哪个|哪些|方向|科研|研究过|研究|课题|学术|还是|觉得|认为|其实|那么|这样|那个|这个|"
    r"比较|具体|你会|的话|我会|应该|告诉|还有|真的|想要|自己|对吧|是不是|选择|怎么回[他她]|怎么|一下|"
    r"领域|琢磨|平时|哪种|哪类|东西|方面|能给|一[个张家条种次点些]|第一次|特别|这么|"
    r"想让|多一|奇怪|想好|展开|详细|继续|然后|反过来|说得|那时|上周|去年|"
    r"突然|不太|打算|计划|主要|种类|怎样|哪一|做些|最想|感到|更想|从事|有关")

# Cross-language topic expansion for broad questions that don't contain the
# literal name of a subject. Reviewed labels supplement, never replace, text.
FIELDS = {
    "机器学习与模型": r"神经网络|深度学习|机器学习|强化学习|大模型|表征学习|计算机视觉|自然语言处理|"
                  r"循环网络|状态空间模型|(?<![a-z])(?:rnn|cnn|ssm|lstm|llm|transformer|attention|deep learning)s?(?![a-z])",
    "神经科学与认知": r"脑科学|神经科学|认知科学|神经元|突触|脑区|脑机接口|类脑|neuroscience|synap(?:se|tic)",
    "物理与电子": r"物理|量子|电路|半导体|光学|材料科学|天文|凝聚态|芯片|电磁|光子|力学",
    "数学与推导": r"数学|微分方程|拓扑学|动力系统|概率论|随机过程|代数几何",
    "生命与环境": r"生物学|生态学|气候|植物学|遗传学|天体|地质|海洋学|化学|分子|蛋白质",
    "人文与社科研究": r"人类学|社会学|心理学|语言学|考古|经济学|文学研究|历史学|哲学",
    "计算与工程": r"计算机|算法|机器人|自动化|控制论|硬件|工程学|计算架构|信号处理",
}
FIELD_PATTERNS = [(label, re.compile(pattern, re.I)) for label, pattern in FIELDS.items()]
RESEARCH_TAGS = frozenset(FIELDS) | {"论文与研究表达"}
OWN = re.compile(r"我(?:们|自己|个人)?(?:的|当时|一直|目前|最近|还是|其实|现在|比较|最|更|也|还|挺|很|就|正在|对|主要)*"
                 r"(?:喜欢|偏好|偏爱|讨厌|热爱|想|希望|在做|在研究|在看|在学|打算|计划|准备|倾向|选择|选了|决定|研究方向|课题|工作|项目|实验|研究|模型)|"
                 r"我(?:们)?.{0,18}(?:感兴趣|最在意|想研究|想做|专注|来研究|关注|好奇)|对.{1,24}感兴趣")
GOAL = re.compile(r"(?:想|打算|准备|希望|计划|专注|决定|更愿意|尝试|来|在做|在做的|关注).{0,6}(?:研究|做.{0,8}课题|探索|建模|验证|评估)|"
                  r"研究(?:方向|兴趣|目标|课题)|感兴趣|喜欢|偏好|最爱|热爱|讨厌")
TASK = re.compile(r"翻译|润色|改写|帮我写|写一封|申请信|套磁|推荐信|研究生|导师|期末|作业|考试|简历|怎么回复")
PROXY = re.compile(r"(?:别人|朋友|对方|老师|[他她你])(?:们)?(?:更|最|很|也)?(?:喜欢|想|感兴趣|研究方向)|假设我是|扮演")
ENGLISH = re.compile(r"[a-z][a-z0-9_+-]{1,25}", re.I)


def _fields(text):
    return {name for name, regex in FIELD_PATTERNS if regex.search(text)}


def _words(text):
    # Do not match an arbitrary two-letter substring of an English term.
    return frozenset(terms(ENGLISH.sub(" ", text)) | set(ENGLISH.findall(text.lower())))


def _keywords(text):
    return _words(FILLER.sub(" ", DATE.sub(" ", text)))


def asks_research_topic(question):
    return bool(RESEARCH.search(question) and not EXCLUDE_RESEARCH.search(question)
                and re.search(r"什么|哪|方向|领域|兴趣", question))


def mentions_detail(body, sources):
    """Reject empty generalities on open-ended questions about the person."""
    details = _keywords(body) - {"工作", "项目", "实验", "理论", "偏向", "应用", "做出", "出来", "一点", "可能"}
    return any(details & _keywords(m.text) for m in sources)


def supports_dates(text, sources, cutoff):
    for match in DATE.finditer(text):
        date = "-".join(s.zfill(2) for s in match.groups() if s)
        if date > cutoff.date().isoformat() or not any(m.date.startswith(date) or match[0] in m.text for m in sources):
            return False
    return True


def citation_dates(text, sources):
    """Spell out only standalone dates that exactly match a cited message.

    Keep the general sensitive-number filter intact, including for extra digits
    before/after the date, unknown dates and numbers embedded in identifiers.
    """
    if not isinstance(text, str):
        return text
    known = {m.date for m in sources}
    def convert(match):
        day = match[0].replace("/", "-")
        if day not in known:
            return match[0]
        year, month, date = day.split("-")
        return f"{year}年{int(month)}月{int(date)}日"
    return re.sub(r"(?<![a-zA-Z0-9_/-])(?:19|20)\d\d([-/])\d\d\1\d\d(?![a-zA-Z0-9_/-])",convert,text)


def supported_story(body, sources):
    """A hobby mentioned somewhere in a reply cannot ground a whole story.

    Treat weakly supported clauses conservatively. The UI can show the real
    excerpts instead, including when legitimate paraphrases lose too much.
    """
    facts = [_keywords(m.text) for m in sources]
    for clause in re.split(r"[，。！？；：,\n!?;:]", body):
        words = _keywords(clause)
        if len(words) >= 10 and not any(len(words & fact) >= len(words) * .08 for fact in facts):
            return False
    return mentions_detail(body, sources)


@dataclass(frozen=True)
class Item:
    stamp: datetime
    chat: str
    text: str
    labels: frozenset
    words: frozenset
    partial: bool
    stance: int
    research: bool

    @classmethod
    def from_row(cls, row, labels, text):
        tags = set(labels) | _fields(text)
        if row.topic in TOPICS:
            tags.add(TOPICS[row.topic])
        if perspective.TRAVEL.search(text):
            tags.add("旅行与交通")
        elif "旅行与交通" in tags and re.search(r"从.{0,40}出发", text):
            tags.discard("旅行与交通")
        if re.search(r"喜欢吃|想吃|爱吃|口味|美食", text):
            tags.add("吃饭与做菜")
        own = not PROXY.search(text) and OWN.search(text)
        stance = 2 if own and GOAL.search(text) else 1 if own else 0
        # A general class assignment or application request is very weak
        # evidence for a research preference, even if tagged as a paper.
        research = (bool(tags & RESEARCH_TAGS) or bool(RESEARCH.search(text))) and (
            not TASK.search(text) or stance == 2)
        return cls(row.stamp, row.chat, text, frozenset(tags), _words(text),
                   len(text) < len(row.text), stance, research)

    @property
    def date(self):
        return self.stamp.date().isoformat()

    def public(self):
        return {"date": self.date, "at": self.stamp.strftime("%H:%M"), "text": self.text,
                "partial": self.partial}


def time_weight(stamp, end, *, recent=False):
    """The recency bonus halves every 45 days. Old precise matches survive."""
    age = max(0, (end - stamp).total_seconds()) / 86400
    decay = 2 ** (-age / HALF_LIFE)
    return decay if recent else 0.30 + 0.70 * decay


def _scope(question, start):
    match = DATE.search(question)
    if match:
        return "-".join(part.zfill(2) for part in match.groups() if part)
    if CURRENT.search(question):
        return start.date().isoformat()
    if "昨天" in question or "昨晚" in question:
        return (start.date() - timedelta(days=1)).isoformat()
    if "去年" in question:
        return str(start.year-1)
    return ""


def _window(pool, start, end, question, scope, strict):
    earliest = start - timedelta(days=29) if strict and "最近" in question and not scope else None
    morning = scope and any(s in question for s in ("早上", "上午", "今早"))
    evening = scope and any(s in question for s in ("晚上", "今晚", "昨晚"))
    return [m for m in pool if m.stamp < end and (not scope or m.date.startswith(scope))
            and (not earliest or m.stamp >= earliest)
            and (not morning or m.stamp.hour < 12) and (not evening or m.stamp.hour >= 18)]


def within_dates(pool, start, end, question):
    return _window(pool, start, end, question, _scope(question, start), strict=False)


def _shortlist(scored, *, limit=MAX_RECORDS, expand=False, priority=()):
    """Downweight near-duplicates and repeated turns from the same thread."""
    if not scored:
        return ()
    best = max(s for s, _ in scored)
    threshold = .16 if expand else .30
    remaining = [(s, m) for s, m in scored if s >= best * threshold or m in priority]
    chosen = []
    while remaining and len(chosen) < limit:
        _, selected = max(remaining, key=lambda pair: (pair[1] in priority, pair[0], pair[1].stamp))
        chosen.append(selected)
        adjusted = []
        for score, m in remaining:
            if m.text == selected.text:
                continue
            overlap = len(m.words & selected.words) / max(1, len(m.words | selected.words))
            if overlap < .80:
                penalty = .88 if limit > MAX_RECORDS else .68
                adjusted.append((score * (penalty if m.chat == selected.chat else 1) * (1-overlap), m))
        remaining = adjusted
    return tuple(chosen)


def overview(question):
    if PLANNING.search(question):
        return "plans"
    if (asks_research_topic(question) and not _fields(question) and not perspective.topics(question)
            and not any(len(w) >= 3 or w.isascii() for w in _keywords(question))):
        return "research"
    if STORIES.search(question) and not (perspective.topics(question) or RESEARCH.search(question)):
        return "stories"
    return ""


def _overview_score(m, kind, similarity):
    """Distinguish self-descriptions, concrete options and incidental requests."""
    text = m.text
    if PROXY.search(text) or ASSIGNMENT.search(text):
        return 0
    if kind == "stories":
        if not (m.labels & LIFE or HOBBY.search(text)) or m.research:
            return 0
        if not ACTIVITY.search(text) and not HOBBY.search(text):
            return 0
        score = 5 + 5 * bool(ACTIVITY.search(text)) + 7 * bool(HOBBY.search(text))
    else:
        outlook = OUTLOOK.search(text)
        path = PATH.search(text)
        field = bool(m.labels & (RESEARCH_TAGS - {"论文与研究表达"}))
        academic = ACADEMIC.search(text)
        if kind == "plans":
            if outlook or (path and (m.stance or "我" in text)):
                score = 18
            elif path or (academic and "方向" in text and field):
                score = 13 if re.search(r"联系|申请|面试|选择|自己|还是", text) else 9
            elif m.stance and similarity >= .56:
                score = 7
            else:
                return 0
        elif m.research and m.stance == 2:
            score = 24 if "研究" in text else 18
        elif outlook and (academic or field or "方向" in text):
            score = 15
        elif (field or "方向" in text) and (academic or path):
            score = 13
        elif path and (academic or field):
            score = 9
        elif m.research and m.stance:
            score = 9
        elif m.research and (academic or similarity >= .48):
            score = 5
        else:
            return 0
        if "不想研究" in text or "不喜欢" in text:
            score *= .75
    return score + min(10, max(0, (similarity - .40) * 34))


def _expand(scored, candidates, previous, kind, index, end):
    """Recover context for short or ambiguous remarks inside an eligible thread."""
    anchors = [m for m in previous if m in candidates]
    if not anchors:
        return scored
    scores = {m: s for s, m in scored}
    best = max(scores.values(), default=1)
    # An answer might only cite one line of an exchange. Look on both sides
    # of relevant lines, and for the same subject in other conversations.
    context = set(anchors)
    if kind:
        ranked = sorted(scored, key=lambda pair: pair[0], reverse=True)
        context.update(m for s, m in ranked[:OVERVIEW_RECORDS] if s >= best * .65)
    related = index.related(context, candidates) if index else {}
    for m in anchors:
        scores[m] = best * .72
    for m in candidates:
        if m in anchors or ASSIGNMENT.search(m.text) or len(m.text) < 8:
            continue
        affinity = related.get(m, 0)
        if m not in context and affinity >= .64 and (m in scores or affinity >= .74):
            scores[m] = max(scores.get(m, 0), best * affinity * time_weight(m.stamp, end))
        for source in context:
            if m.chat != source.chat or abs(m.stamp-source.stamp) > timedelta(minutes=20):
                continue
            if m == source:
                continue
            if (any(len(w) >= 3 for w in _keywords(m.text) & _keywords(source.text)) or
                    (m.labels & source.labels and (affinity > .50 or m.words & source.words)) or
                    (kind in ("plans", "research") and ACADEMIC.search(m.text))):
                bonus = .82 if _fields(m.text) or PATH.search(m.text) else .54
                scores[m] = max(scores.get(m, 0), best * bonus * time_weight(m.stamp, end))
                break
    return [(s, m) for m, s in scores.items()]


def select(pool, start, end, question, *, previous=(), pending=(), ask=False, follow="", strict=False,
           index=None, expand=False, seen=(), preferred=()):
    """Rank in the dated prefix only. No evidence or statistics from future rows."""
    scope = _scope(question, start)
    candidates = _window(pool, start, end, question, scope, strict)
    if not candidates:
        return ()
    exclude = EXCLUDE_RESEARCH.search(question)
    research = not exclude and RESEARCH.search(question)
    prefer = PREFERENCE.search(question)
    life = not research and (exclude or DAILY.search(question))
    tags = perspective.topics(question) | _fields(question)
    if re.search(r"喜欢吃|吃什么|想吃|爱吃|口味|美食", question):
        tags.add("吃饭与做菜")
    # How the reply should be phrased is not its subject.
    if not strict:
        tags -= {"措辞与沟通", "翻译与润色"}
    words = _keywords(question)
    if exclude:
        tags &= LIFE
    if life and not tags:
        candidates = [m for m in candidates if LIFE.intersection(m.labels) and not m.research]
    if ask and not tags and not research:
        opened = [m for m in candidates if (m.chat, m.stamp, m.text) in pending]
        if opened:
            candidates = opened
    kind = overview(question)
    if kind == "stories":
        candidates = [m for m in candidates if m not in seen]
    # Never compute similarity statistics or look up neighbors across the
    # selected date, time, privacy filters, or earlier opt-outs.
    semantic = index.scores(OVERVIEWS.get(kind, question), candidates) if index else {}
    recent = "最近" in question and not scope
    reuse = bool(follow and not (scope or tags or life or research or recent))
    # A short answer may contain no topic at all. Search for the subject of
    # the question we just asked, without using the reply itself as evidence.
    if reuse and not any(words & m.words for m in candidates):
        words = {w for w in _keywords(follow) if len(w) >= 3 or w.isascii()}
    # Document frequency is computed for the current query in the visible
    # window only. A ubiquitous phrase cannot displace a precise match.
    counts = Counter(w for m in candidates for w in words & m.words)
    weights = {w: min(len(w), 4) ** 1.5 * log1p(len(candidates)/n) for w, n in counts.items()}
    broad = bool(ask or (BROAD.search(question) and (strict or not words)) or (scope and not words))
    specific = bool(words and not strict and not ask and not life and not broad)
    narrow_research = research and kind != "research"
    scored = []
    for m in candidates:
        similarity = semantic.get(m, 0)
        if kind:
            score = _overview_score(m, kind, similarity)
            if score:
                scored.append((score * time_weight(m.stamp, end, recent=recent), m))
            continue
        common = m.words & words
        match = m.labels & tags
        similar = similarity >= .66 and (m.stance or len(m.text) >= 12) and not ASSIGNMENT.search(m.text)
        if prefer and PROXY.search(m.text):
            continue
        if research and not m.research and not match:
            continue
        if specific and m not in previous and not similar:
            # One incidental bigram (e.g. a time of day) isn't enough for a
            # long scenario. Don't infer a specific study from its field alone.
            precise = any(len(w) >= 3 or w.isascii() for w in common)
            if not precise and len(words) >= 6 and len(common) < 2 and not (match and not research):
                continue
            if narrow_research and not common:
                continue
        if tags and not match and not similar and not any(len(w) >= 3 or w.isascii() for w in common):
            continue
        # Cap the effect of overlapping character n-grams. A long copy of the
        # question shouldn't drown out a short, explicit personal statement.
        lexical = min(24, sum(sorted((weights[w] for w in common), reverse=True)[:4]) / 3)
        signal = lexical + 5 * min(2, len(match))
        if research and m.research:
            signal += 5 + (3 if RESEARCH.search(m.text) else 0)
        if not signal and not tags and not reuse:
            if (life or broad) and (m.labels or len(m.text) >= 6):
                signal = 3
            elif prefer and not words and m.stance == 2:
                signal = 4
        if reuse and m in previous:
            signal += 10
        if signal or (words and similar and not narrow_research):
            signal += max(0, similarity - .42) * 30
        if not signal:
            continue
        if prefer or research:
            signal *= (1, 1.65, 3.6)[m.stance]
            if (len(m.text) < 14 and m.stance != 2) or TASK.search(m.text):
                signal *= .42
        scored.append((signal * time_weight(m.stamp, end, recent=recent), m))
    if expand:
        scored = _expand(scored, candidates, previous, kind, index, end)
    if preferred:
        scored = [(s*1.55 if m in preferred else s,m) for s,m in scored]
    limit = DETAIL_RECORDS if expand else OVERVIEW_RECORDS if kind and not strict else MAX_RECORDS
    result = _shortlist(scored, limit=limit, expand=expand, priority=previous[:1] if expand else ())
    # The fact-checking view shows a timeline. Chat keeps strongest first.
    return tuple(sorted(result, key=lambda m: m.stamp)) if strict else result
