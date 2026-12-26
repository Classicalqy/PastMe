"""Small, auditable lexical retriever for the labelled, fictional exhibit."""

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Memory:
    day: str
    text: str
    title: str
    topic: str


# These are intent hints, never event names from a particular year.
TOPICS = (
    ("未来", r"未来|以后|愿望|希望|想问|给.*自己|明年|期待"),
    ("选择", r"犹豫|选择|纠结|担心|取舍|害怕|困惑|迷茫|决定|焦虑|后悔"),
    ("生活", r"生活|放松|开心|高兴|难忘|日常|休息|爱好|周末|快乐|喜欢做|过得"),
    ("研究", r"好奇|研究|最近在忙|忙什么|方向|搞懂|弄明白|问题|物理|实验|学习|探索"),
)
DATE = re.compile(r"(20\d{2})(?:[年./-](1[012]|0?[1-9])月?)?年?")
COMMON = re.compile(
    r"最近|那时候|那时|这段时间|现在|当时|上次|今天|昨天|有没有|是不是|会不会|"
    r"记不记得|还记得|记得|做过|去过|说说|关于|为什么|什么|怎样|怎么|如何|"
    r"那件事|这件事|觉得|感觉|知道|自己|想问|想要|想起|喜欢|一个|可以|能不能|[你我的了呢吗么呀啊]|[^a-z0-9一-龥]"
)


def terms(text):
    return {word[i:i+n] for word in COMMON.split(text.lower())
            for n in (2, 3, 4) for i in range(len(word)-n+1)}


def retrieve(records: tuple[Memory, ...], question: str, previous=()) -> tuple[Memory, ...]:
    """Use visible text first. Treat a missing specific event as missing evidence."""
    date = DATE.search(question)
    scope = ""
    if date:
        scope = date[1] + ("-" + date[2].zfill(2) if date[2] else "")
    pool = [r for r in reversed(records) if r.day.startswith(scope)]
    q = DATE.sub("", question)
    topic = next((t for t, pattern in TOPICS if re.search(pattern, q)), None)
    # An open question about recent interests should not match the word
    # "question" in a much older quote by accident.
    specific = q
    for _, pattern in TOPICS:
        specific = re.sub(pattern, " ", specific)
    query = terms(specific)
    matches = []
    for r in pool:
        overlap = query & terms(r.title + " " + r.text)
        if overlap:
            matches.append((sum(len(s)**2 for s in overlap), r))
    if matches:
        matches.sort(key=lambda pair: -pair[0])
        return tuple(r for score, r in matches[:3] if score*2 >= matches[0][0])
    if re.search(r"用.{2,}做|记得|关于|参加过|养过|去过|买过|见过|做过|发生过", q) and query:
        return ()
    if previous and (not topic or re.search(r"这件|那件|后来|刚才|那你|为此|这个|它|接着|上面", q)):
        return tuple(r for r in pool if r.day in previous)
    if topic:
        return tuple(r for r in pool if r.topic == topic)[:2]
    if date or re.search(r"最近|近况|聊聊|你好|在吗|嗨|是谁|说说|介绍|建议|想对|想说|怎么样|还好吗|最在意|最重要|怎么想|变化|长大|热爱|梦想|难过|压力|勇气|遗憾|坚持|放弃|感受|值得", q):
        return tuple(pool[:3])
    return ()
