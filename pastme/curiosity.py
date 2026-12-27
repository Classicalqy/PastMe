"""Track one conversation's questions, without turning answers from the future into memories."""

from dataclasses import dataclass, replace
import re

from . import episodes, recall

ASK = re.compile(r"[？?]|吗[！!。…]*$|后来.{0,18}(?:怎样|怎么|有没有|到底|还在|结果|了吗|呢)|最后.{0,12}(?:怎么样|成功|呢)")
ACK = re.compile(r"^(?:对|是的|就是|没有|没错|嗯|后来|最后|其实|确实|有的|不是|当然)")
CONFIRM = re.compile(r"(?:对|就是|确实|没错|是|嗯|没有|不是|当然)(?:就是|你说的|现在|写的|[对是这那个篇件事样啦的啊嗯呀了，、。！!～~\s])*")
CHEER = re.compile(r"加油|哈哈|谢谢|晚安|拜拜|再见|辛苦")
NEWS = re.compile(r"后来|以后|最终|好消息|坏消息|竟然|居然|结果|最后|未来")
ASKING = re.compile(r"你想问|想知道什么|有什么想问|问我|你.{0,5}好奇|问未来")
UPDATE = re.compile(r"^(?:对[啊呀的，,]*|嗯[，,]*|是[的啊，,]*|其实|后来|最终|最后|已经|解决|搞定|没能|结果)")


def answered(question, history):
    """A direct answer about an outcome is not a request to retrieve that outcome."""
    if not history or not ASK.search(history[-1].body):
        return False
    if CONFIRM.fullmatch(question.strip()):
        return True
    return bool((history[-1].asked_now or re.search(r"好了|搞定了|成功了|解决了|没成功|没做成|失败了",question))
                and UPDATE.search(question) and
                not re.search(r"[?？吗呢]|记得|当时|那时|以前|能否|会不会|怎么|为什么|多少|什么|说说|讲讲|具体|展开|举例|哪|想问",question))


@dataclass(frozen=True)
class Asked:
    topic: recall.Item
    sent: float
    answered: bool = False


def issue_words(m):
    # "The paper is ready to submit, can I correct the blue edges?" carries
    # two subjects. Asking which paper it is does not answer the optics question.
    clauses = re.split(r"[。，；,;！\n]",m.text)
    for i in range(len(clauses)-1,-1,-1):
        clause = clauses[i]
        if episodes.QUESTION.search(clause) or episodes.OBSTACLE.search(clause):
            words = recall._keywords(clause)
            if i and not re.search(r"我在|我刚|正在|准备|打算|投稿|已经|完成",clauses[i-1]):
                words |= recall._keywords(clauses[i-1])
            if any(len(w)>=3 or w.isascii() for w in words):
                return words
    return recall._keywords(m.text)


def asks_about(text, issue):
    if re.search(r"(?:是|哪|指|说的).{0,8}(?:这|那|哪)(?:篇|个|件|一篇).{0,12}吗",text):
        return False
    return bool(issue_words(issue)&recall._keywords(text))


def sentences(body):
    return [s for s in re.split(r"(?<=[。！!？?\n])",body) if s.strip()]


def is_question(s):
    return bool(ASK.search(s) and not re.fullmatch(r"[\s啊哦嗯咦真假的吗呀哇，,？?]+",s))


def related(a, b):
    if a==b:
        return True
    common = issue_words(a)&issue_words(b)
    return bool(common and (a.chat==b.chat or len(common)>=2 or any(w.isascii() for w in common)))


def candidates(selected, snapshot, end, history):
    """Question candidates can only refer to the current user-authorized evidence."""
    used = history[-1].asked if history else ()
    available = set(selected)
    ranked = []
    groups = ()
    if snapshot:
        groups = snapshot.threads
        for event in snapshot.events:
            if event.question in available:
                ranked.append(event.question)
    closed = [m for m in selected if episodes.stage(m)=="进展"]
    for m in sorted(selected,key=lambda m:m.stamp,reverse=True):
        if snapshot and any(m in event.sources for event in snapshot.events):
            continue
        if episodes.pending([m],end,closed):
            ranked.append(m)
    for m in dict.fromkeys(ranked):
        if any(related(m,q.topic) for q in used):
            continue
        # An earlier difficulty that has a later resolution is not an open question.
        if any(m in g and any(c.stamp>m.stamp and episodes.stage(c)=="进展" for c in g) for g in groups):
            continue
        yield m


def prompt(packet, history, selected, snapshot, end, *, social=False, expand=False):
    """Social turns may refer to a previously aired topic but cannot expose another excerpt."""
    question = packet["来信"]
    invited = ASKING.search(question) or "邀请提问" in packet.get("意图",())
    asked = history[-1].asked if history else ()
    if asked:
        packet["本次对话已追问"] = {"已答":sum(a.answered for a in asked),"问过":len(asked)}
        if not social:
            packet["不要再问的编号"] = [i for i,m in enumerate(selected,1) if any(related(m,q.topic) for q in asked)]
    if expand or (not invited and (CHEER.search(question) or
            any(t.asked_now for t in history[-2:]))):
        return None
    if social:
        if not (NEWS.search(question) or "分享消息" in packet.get("意图",()) or
                (history and ASK.search(history[-1].body) and
                 (ACK.search(question) or "回答反问" in packet.get("意图",())))):
            return None
        # Keep the link internal. Even on a social turn do not send any new source text.
        active = next((t for t in reversed(history) if not t.dialogue_only),None)
        if not active:
            return None
        selected = [m for m in active.sources if recall.mentions_detail(active.body,[m])]
        for m in candidates(selected,snapshot,end,history):
            words = issue_words(m)&recall._keywords(active.body)
            if words:
                # Choose the sentence the user has already seen, not a raw internal record.
                lines = re.split(r"[。\n！]",active.body)
                line = max(lines,key=lambda s:len(recall._keywords(s)&words))
                packet["想问未来"] = {"上文提到":line[:160]}
                return m
        return None
    issue = next(candidates(selected,snapshot,end,history),None)
    if issue:
        packet["想问未来"] = {"疑问原话编号":selected.index(issue)+1,"日期":issue.date}
    return issue


def track(history, question, body, candidates, intents, now, max_age):
    prior = history[-1].asked if history else ()
    asked = [q for q in prior if now-q.sent<max_age]
    if asked and history and history[-1].asked_now and ("回答反问" in intents or
            ACK.search(question) or (not ASK.search(question) and not CHEER.search(question)
                                    and recall.mentions_detail(question,[asked[-1].topic]))):
        asked[-1] = replace(asked[-1],answered=True)
    for last in reversed(sentences(body)):
        if not is_question(last):
            continue
        for issue in candidates:
            refers_back = len(candidates)==1 and re.search(r"(?:这|那)个?问题|这件事|那件事|后来呢",last)
            if (asks_about(last,issue) or refers_back) and not any(related(issue,q.topic) for q in asked):
                return tuple([*asked,Asked(issue,now)][-12:]),True
    return tuple(asked),False


def trim_questions(body,history,cheer=False):
    """A social reply can ask one new question. Remove echoes of an earlier one."""
    asked = history[-1].asked if history else ()
    kept = []
    asking = False
    for s in sentences(body):
        if is_question(s):
            if asking:
                break
            if any(asks_about(s,a.topic) for a in asked):
                continue
            asking = True
        kept.append(s)
    body = "".join(kept).strip()
    if cheer and history:
        # Acknowledgements sometimes grow a repeated project summary after a comma.
        words = set().union(*(recall._keywords(t.body) for t in history))
        for match in re.finditer(r"[，,。！!]",body):
            if match.start()<2:
                continue
            tail = recall._keywords(body[match.end():])
            if any(len(w)>=3 or w.isascii() for w in words&tail):
                return body[:match.start()]+"！"
    return body


GUIDE = """
若提供「想问未来」，这只是当时曾关心、现在可能想知道结果的一件事。结合这封来信决定是否顺口问一句，最好具体到其中一个细节。对方邀你问时优先用它。每轮最多一个问题。刚听到好消息可以先确认对方说的是哪件事，等对方确认再问「想问未来」里那个具体困难后来怎样了。不要说事情肯定尚未解决。对方已回答的、标记为「不要再问的编号」的内容都别再问，鼓励、道谢只需接一句。"""
