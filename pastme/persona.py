"""Descriptive style measures and source-checked private readings, no network."""

from collections import Counter
from datetime import date, timedelta
from hashlib import sha256
import re
from statistics import median

from .coverage import end_exclusive

TOPICS = {
    "ml": "机器学习与模型", "code": "编程与数据处理", "sys": "系统与开发环境",
    "math": "数学与推导", "physics": "物理与电子", "brain": "神经科学与认知",
    "paper": "论文与研究表达", "path": "升学、职业与沟通", "doc": "语言与文档",
    "arts": "人文与社会", "daily": "日常与生活",
}
THEMES = {"study": "学习与实践", "life": "个人背景", "values": "兴趣与取舍",
          "plans": "计划与决定", "affect": "感受与反思"}

# Each entry counts at most once per turn. Multiple indicators may overlap.
THINK = {
    "meaning": ("问含义", "什么意思|是什么|什么是|是啥|什么叫|含义|指的是|定义"),
    "how": ("问做法", "如何|怎么|怎样"),
    "why": ("追问原理", "为什么|为何|原因|原理|怎么理解|如何理解|怎么解释|如何解释"),
    "condition": ("改变条件", "如果|假设|假如|若是|假定|倘若"),
    "compare": ("比较与联系", "区别|差别|差异|有什么不同|相比|对比|关系|联系|一样吗|比起来"),
    "derive": ("要求推导或依据", "推导|证明|推出来|依据|证据|出处|论证|验证"),
    "opinion": ("征求判断", "你觉得|你认为|你同意|怎么样|如何评价|合适吗|合理吗|怎么看|有何建议|什么建议|有什么建议|哪个更|哪个好"),
    "rephrase": ("复述或推出结论", "也就是|你的意思|换句话|可以理解|所以|相当于|是不是说|能否理解"),
    "limits": ("限定回答方式", "不要|不用|只要|只需要|仅仅|只用|只需|不需要|避免|尽量|简短|简洁|太长|再短|精简|换一|不想"),
}
SPEAK = {
    "how_open": ("以「如何」开头", "^如何"),
    "why_open": ("以「为什么」开头", "^为什么"),
    "article": ("以「这篇」开头", "^这篇"),
    "stance": ("先说自己的感受", "^(我觉得|我感觉|感觉)"),
    "self": ("出现「我」字", "我"),
    "latin": ("汉字中夹拉丁字母", "[A-Za-z]{2,}"),
    "question": ("末尾写问号", "[?？]$"),
    "bare": ("直接以文字或数字收尾", "[一-鿿a-zA-Z0-9]$"),
}
PATTERNS = {k: re.compile(v[1]) for k, v in {**THINK, **SPEAK}.items()}
TIME_LIMIT = timedelta(hours=24)


def paired(before, after):
    return (before.key == after.previous and before.chat == after.chat
            and timedelta(0) <= after.stamp - before.stamp <= TIME_LIMIT)


def describe(rows):
    by_key = {r.key: r for r in rows}
    follow = {r.key for r in rows if r.previous in by_key and paired(by_key[r.previous], r)}
    hits = {}
    for k, regex in PATTERNS.items():
        matches = [r for r in rows if regex.search(r.text)]
        hits[k] = dict(n=len(matches), chats=len({r.chat for r in matches}),
                       days=len({r.day for r in matches}),
                       follow=sum(r.key in follow for r in matches))
    return dict(n=len(rows), days=len({r.day for r in rows}), chats=len({r.chat for r in rows}),
                length=median([len(r.text) for r in rows]) if rows else None,
                follow=len(follow), hits=hits)


def topics(rows):
    counted = [r for r in rows if r.topic in TOPICS]
    counts = Counter(r.topic for r in counted)
    return dict(n=len(counted), total=len(rows), items=[
        dict(label=TOPICS[key], n=n, chats=len({r.chat for r in counted if r.topic == key}))
        for key, n in counts.most_common(4)
    ])


def fingerprint(rows):
    # Bind a private editorial layer to the exact historical prefix used to write it.
    digest = sha256()
    for r in rows:
        digest.update(repr((r.row, r.key, r.chat, r.stamp.isoformat(), r.previous, r.text,
                            r.tier, r.theme, r.topic, r.form, r.excluded)).encode("utf8"))
    return digest.hexdigest()


def reading(note, history, sample):
    """Only emit approved spans and small ordinal references, never raw threads."""
    if note["fingerprint"] != fingerprint(history):
        raise ValueError("Different archive or annotations")
    allowed = {r.row: r for r in sample}
    facts = {r.row: r for r in history if r.tier == "A" and r.usable}
    entries = []
    for item in note["facts"]:
        r = facts[item["row"]]
        entries.append(dict(day=r.day, ref=r.row, theme=THEMES[r.theme], body=item["body"]))
    blocks = []
    for item in note["blocks"]:
        if item["kind"] not in ("think", "speak"):
            raise ValueError("Bad section")
        previous = None
        quotes = []
        for number, quote in item["quotes"]:
            r = allowed[number]
            if not quote.strip() or len(quote) > 80 or quote not in r.text:
                raise ValueError("Quote does not match source")
            if item.get("chain") and previous and not paired(previous, r):
                raise ValueError("Not adjacent user turns")
            quotes.append(dict(day=r.day, ref=r.row, text=quote, partial=quote != r.text))
            previous = r
        blocks.append(dict(kind=item["kind"], title=item["title"], body=item["body"],
                           chain=bool(item.get("chain")), quotes=quotes))
    if note["cover"] not in {q["ref"] for b in blocks for q in b["quotes"]}:
        raise ValueError("Cover quote missing")
    return dict(facts=entries, blocks=blocks, cover=note["cover"], **{k: note[k] for k in
                ("headline", "intro", "imitation", "caution", "interests")})


def build(rows, cutoff, previous=None, note=None):
    """All counts and quotes depend only on the selected historical prefix."""
    end = end_exclusive(cutoff)
    start = end_exclusive(previous) if previous else None
    if start and start >= end:
        raise ValueError("Non-increasing dates")
    history = [r for r in rows if r.stamp < end]
    period = [r for r in history if not start or r.stamp >= start]
    usable = [r for r in period if r.usable]
    sample = [r for r in usable if r.style]
    first = min((r.day for r in period), default=None)
    last = max((r.day for r in history), default=None)
    # Calendar window anchored to the cutoff, including a partial final month.
    recent_start = end.date() - timedelta(days=90)
    recent = [r for r in history if date.fromisoformat(r.day) >= recent_start and r.usable]
    tech = [r for r in sample if r.topic in {"math", "physics", "code", "ml", "sys"}]
    def scope(data):
        return dict(n=len(data), A=sum(r.tier == "A" and r.usable for r in data),
                    B=sum(r.tier == "B" and r.usable for r in data))
    return dict(
        cutoff=cutoff, previous=previous, first=first, last=last, total=scope(history),
        period=scope(period), eligible=len(usable), stage=describe(sample),
        cumulative=describe([r for r in history if r.style]),
        recent=describe([r for r in recent if r.style]), recent_start=str(recent_start),
        topics=topics(usable), latest=topics(recent),
        checks={"short": describe([r for r in sample if len(r.text) <= 80]),
                "tech": describe(tech)},
        reading=reading(note, history, sample) if note else None,
    )
