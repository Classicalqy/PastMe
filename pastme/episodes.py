"""Time-local links between user messages. A link is a search hint, never a fact."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
import re

from . import recall

# A subject or an activity alone is too weak to join independent conversations.
GENERIC = re.compile(r"非线性|学习|研究|模型|论文|实验|报告|课程|作业|问题|工作|项目|帮忙|代码|分析|方法|训练|应该|结果|能否|解释|请问|实现|不同|需要|理解|一下|这个|那个|建议|直接|详细|如何|帮我|能不|总结|使用|翻译|中文|英文")
QUESTION = re.compile(r"不确定|想知道|疑惑|纠结|拿不准|能否|到底|有没有|为什么|能不能|该不该|是不是|会不会|怎么办|怎么选|[吗呢？?🤔]")
OBSTACLE = re.compile(r"没法|不了|报错|不行|失败|没权限|没有权限|卡在|遇到|困难|没能|跑不|做不")
RESOLVED = re.compile(r"已(?:经)?(?:完成|解决|搞定|弄懂|跑通|决定|选定)|解决了|成功了|跑通了|原来如此|搞定了|弄明白了|最终选|决定了|不再纠结")
INTENTION = re.compile(r"想要|我想|准备|我打算|我计划|接下来|考虑|希望|想试")
FOLLOW = re.compile(r"^(?:那|这个|所以|但是|不过|然后|这样|还有|那如果|它|刚才|我的意思|换成|这一步|后来)")
MAX_GAP = timedelta(days=30)


def stage(m):
    if OBSTACLE.search(m.text):
        return "困难"
    if QUESTION.search(m.text):
        return "疑问"
    if RESOLVED.search(m.text):
        return "进展"
    if INTENTION.search(m.text):
        return "打算"
    return "记录"


def keys(m):
    return {w for w in recall._keywords(m.text)
            if (len(w) >= 3 or recall.ENGLISH.fullmatch(w)) and not GENERIC.search(w)
            and not w.isdigit()}


def connected(sources):
    """Every proposed step needs a path back to the first one, not just a similar pair."""
    linked = {sources[0]}
    remaining = set(sources[1:])
    tokens = {m:keys(m) for m in sources}
    while remaining:
        added = {a for a in remaining if any(a.chat==b.chat or tokens[a]&tokens[b] for b in linked)}
        if not added:
            return False
        linked.update(added)
        remaining -= added
    return True


def group(pool):
    """Bounded inverted index over the eligible prefix. Avoid quadratic all-pairs comparisons."""
    lookup = defaultdict(list)
    last = {}
    groups = []
    tokens = {}
    for m in sorted(pool, key=lambda r:r.stamp):
        words = tokens[m] = keys(m)
        nearby = last.get(m.chat)
        candidates = {i for w in words for i in lookup[w][-4:]}
        if nearby is not None:
            candidates.add(nearby)
        best, score = None, 0
        for i in sorted(candidates, reverse=True):
            members = groups[i]
            if m.stamp-members[-1].stamp > MAX_GAP:
                continue
            for other in members[-4:]:
                if m.stamp-other.stamp > MAX_GAP:
                    continue
                common = tokens[other] & words
                same = m.chat == other.chat
                following = same and m.stamp-other.stamp <= timedelta(minutes=15) and FOLLOW.search(m.text)
                # Cross-thread links require a distinctive name or overlapping phrases.
                named = any(re.fullmatch(r"[a-z][a-z0-9_+-]{2,24}", w) and
                            w not in {"the","how","what","and","with","can","from","this","for","are",
                                      "that","why","not","use","python","latex","model","data","code"}
                            for w in common)
                if not (following or (same and common) or named or
                        (len(common)>=3 and any(len(w)>=4 for w in common))):
                    continue
                value = len(common) + 4*same + 2*named + int(bool(following))
                if value>score:
                    score, best = value, i
        if best is None:
            best = len(groups)
            groups.append([])
        groups[best].append(m)
        last[m.chat] = best
        for w in words:
            if not lookup[w] or lookup[w][-1]!=best:
                lookup[w].append(best)
    return tuple(tuple(g) for g in groups if len(g)>1)


def pending(items, end, resolved=()):
    """Newest still plausible question. An old question is not proof of continued doubt."""
    closed = list(resolved)
    for m in sorted(items, key=lambda r:r.stamp, reverse=True):
        if m.stamp>=end:
            continue
        if end-m.stamp>timedelta(days=30):
            break
        kind = stage(m)
        if kind=="进展":
            closed.append(m)
        if kind not in ("疑问","困难") or len(m.text)<7 or recall.PROXY.search(m.text):
            continue
        if any(c.stamp>m.stamp and (m.chat==c.chat or keys(m)&keys(c)) for c in closed):
            continue
        return m
    return None


def milestones(items, limit=6):
    rows = sorted(set(items), key=lambda m:m.stamp)
    if len(rows)<=limit:
        return tuple(rows)
    # Keep the start and the latest state, with representative steps in between.
    keep = dict.fromkeys([rows[0],rows[-1]])
    for kind in ("进展","困难","疑问","打算"):
        for m in reversed(rows):
            if stage(m)==kind and len(keep)<limit:
                keep[m] = None
                break
    for m in reversed(rows):
        if len(keep)>=limit:
            break
        keep[m] = None
    return tuple(sorted(keep, key=lambda m:m.stamp))


@dataclass(frozen=True)
class Episode:
    topic: str
    sources: tuple
    question: recall.Item | None

    def summary(self):
        return {"方面":"连续经历","主题":self.topic,"开始依据":self.sources[0].date,
                "最近依据":self.sources[-1].date,"可能有疑问":bool(self.question)}

    def priority(self):
        return tuple(dict.fromkeys(m for m in (self.sources[-1],self.sources[0],self.question) if m))


def local(groups, selected, end):
    """Only show links whose endpoints are visible. Names stay local until approved."""
    allowed = set(selected)
    result = []
    for g in sorted(groups, key=lambda g:g[-1].stamp, reverse=True):
        rows = milestones([m for m in g if m in allowed])
        if len(rows)<2:
            continue
        # No generated claim about what actually happened.
        result.append(Episode("相关记录",rows,pending(rows,end)))
        if len(result)>=8:
            break
    return tuple(result)


def numbered(selected, groups):
    """Indices only, re-bound after every selection or renumbering."""
    mapping = {m:i for i,m in enumerate(selected,1)}
    result = []
    for g in groups:
        refs = [mapping[m] for m in g if m in mapping]
        if len(refs)>1:
            result.append(refs)
    return result


def extend(groups, eligible, hits, end, limit=2):
    """Give high-ranked hits a beginning, a turning point or a later update."""
    allowed = set(eligible)
    ranks = {m:i for i,m in enumerate(hits)}
    related = []
    for group in groups:
        rank = min((ranks[m] for m in group if m in ranks),default=None)
        if rank is None:
            continue
        rows = [m for m in group if m in allowed and m.stamp<end]
        if len(rows)>1:
            related.append((rank,rows))
    additions = []
    for _, rows in sorted(related,key=lambda pair:pair[0]):
        for m in (rows[-1], rows[0], pending(rows,end)):
            if m and m not in ranks and m not in additions:
                additions.append(m)
                break
        if len(additions)>=limit:
            break
    return tuple(additions)
