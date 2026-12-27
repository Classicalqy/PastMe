"""Per-statement evidence for personal replies. No cloud verifier or second generation."""

from dataclasses import dataclass, replace
import re
import unicodedata

from . import recall, voice
from .agent import InvalidReply

KINDS = ("事实","推测","回应","追问")
INSTRUCTIONS = """
最终按 parts 输出自然聊天。每段 text 直接拼在一起就是完整回信，保留标点和必要换行，不输出编号或标签。一个独立事实一段，最多 10 段。
事实只写有本轮原话支持的陈述，尤其注意否定、时间、主语、是否已完成。问过、考虑过不能写成做过。实验报告不能推出选课或课表。把对未来消息的反应单列为回应，别把刚听到的结果写入事实。每段结束加上标点，整段回信最后可省略句号。
推测写清不确定性（比如「可能」「我会」「要是」），历史细节同样必须有据。回应只表达当下感受、接话或设想，不能夹带历史断言。追问只能是向未来的自己的问句。
每项 evidence 由 ref 和 quote 组成。ref 是本轮「原话」编号，quote 从对应原话连续逐字摘出 3 到 32 字的关键依据，不改写、省略或拼接。每段最多引用 3 条。事实必须附依据，有历史依据的推测、追问也要附。纯回应或无原话的假想不附。不能以画像、上文、来信、检索词或别的段落给事实作证。无原话时禁止事实。需要历史依据但确实没有时返回空 parts。"""
EVIDENCE = {"type":"object","additionalProperties":False,"required":["ref","quote"],
            "properties":{"ref":{"type":"integer"},"quote":{"type":"string"}}}
PART = {"type":"object","additionalProperties":False,"required":["kind","text","evidence"],
        "properties":{"kind":{"type":"string","enum":list(KINDS)},"text":{"type":"string"},
                      "evidence":{"type":"array","items":EVIDENCE,"maxItems":3}}}
FORMAT = {"type":"json_schema","json_schema":{"name":"personal_statements","strict":True,
          "schema":{"type":"object","additionalProperties":False,"required":["parts"],
                    "properties":{"parts":{"type":"array","items":PART,"maxItems":10}}}}}

# These details often survive a topical-overlap check even if the quote never said them.
SPECIFIC = re.compile(r"(?:每)?(?:周|星期|礼拜)[一二三四五六日天]|(?:凌晨|上午|中午|下午|晚上|傍晚)|"
                      r"[一二三四五六七八九十两百千]+(?:点钟|小时|学分|万元|个月|学期)|"
                      r"(?:[\u4e00-\u9fff]教授|[\u4e00-\u9fff]老师)|"
                      r"\d+(?:[.:]\d+)?(?:万|亿|%|分|元|点|次|天|小时)?|[a-z][a-z0-9_+-]{1,25}",re.I)
ASSERTIONS = (
    (r"(?:选了|选过|我.{0,5}(?:在上|上了|上过|修了|修过)|选修|在修|正在修|我.{0,8}的课(?:叫|是))|上课|这门课(?:是我|我有|我上)",
     r"选了|选过|在上|上了|上过|修了|修过|选修|在修|正在修|课表|上课|我的.{0,12}课"),
    (r"我(?:们)?(?:最近|正在|这学期|有|还|确实|也|之前|在|开始|已经){1,4}学(?:了|过|的是)?(?!校|期|分)",r"在学|学过|学了|我学|上课|复习|在修|选修"),
    (r"已(?:经)?.{0,8}(?:做完|解决|完成|搞定|跑通)|完成了|做完了|解决了|跑通了|搞定了|弄好了|修好了|校正好了|成功了", r"做完|解决了|完成|搞定|跑通|弄好了|修好了|校正好了|成功了"),
    (r"录取了|被录取|拿到.{0,5}录取|收到了.{0,5}offer", r"录取|拿到.{0,6}offer|收到.{0,6}offer"),
    (r"被接收|发表了|被录用|中了.{0,10}(?:论文|会|[A-Z])|发了.{0,6}论文", r"接收|发表|录用|中了|发了.{0,6}论文"),
    (r"获奖了|得奖了|拿了.{0,6}奖", r"获奖|得奖|拿了.{0,6}奖"),
    (r"决定了|我(?:已经|最后)?决定|我选定",r"决定|最后选|选定"),
    (r"我(?:很|非常|最|特别|一直|比较|挺)?(?:喜欢|热爱|讨厌|偏爱)",r"喜欢|热爱|讨厌|偏爱|感兴趣"),
    (r"我(?:还|就|现在|真的|更|一直|还是|特别|很|不|不太|不再){0,6}想(?:去|做|研究|学|读|选|留学)",r"想|希望|打算|倾向|准备|喜欢|决定"),
)
ASSERTIONS = tuple((re.compile(a),re.compile(b)) for a,b in ASSERTIONS)
NEGATIVE = re.compile(r"没(?:有)?|不会|并不|不想|不太|不喜欢|不打算|不愿意|不要|不准备|不考虑|从未")
UNCERTAIN = re.compile(r"可能|大概|猜|估计|好像|也许|应该|或许|似乎|更倾向|不确定|拿不准|如果|假如|要是|我会|换成|我想我|我更想|我觉得|我得看|说不准|多半|未必|我还会")
QUESTION = re.compile(r"是否|能否|会不会|能不能|怎么|如何|有没有|是不是|要不要|为什么|[吗呢?？]")
HISTORY = re.compile(r"我(?:们)?(?:最近|那时|之前|现在|当时|这几天|前几天|昨天|今天|这学期|还|刚|又|已经|一直){0,3}"
                     r"(?:在(?:学|写|做|用|看|跑|找|研究|准备|处理|弄)|上过|上了|学过|学了|做过|做了|去过|去了|写了|"
                     r"选了|参加|买了|遇到|拿到|喜欢|用过|一直|有个|有一|是个|是一名|开了|修了|问过|试过|打算|准备|计划)")
CLAUSE = re.compile(r"[。！？；\n，,;!?]")
HEDGE = re.compile(r"问过|问了|在问|想问|想知道|好奇|在想|纠结|在考虑|打听|能不能|想弄清|不确定|是不是|有没有|没法确认|说不准|没说过|不能确定|不敢说|记不清|没提过|不记得|没法确定")


def normalize(text):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",text)).casefold()


def supported(text, sources):
    """Veto unsupported precision and changes of modality, even in a partly supported sentence."""
    cited = [m.text for m in sources]
    raw = "\n".join(cited)
    names = {normalize(v) for v in SPECIFIC.findall(raw)}
    for detail in SPECIFIC.findall(recall.DATE.sub("",text)):
        if normalize(detail) not in names:
            return False
    for clause in CLAUSE.split(text):
        if not clause:
            continue
        if not HEDGE.search(clause):
            # Require a lexical anchor for each substantial clause, not only the entire paragraph.
            tokens=recall._keywords(clause)
            if len(tokens)>=12 and not any(tokens&recall._keywords(s) for s in cited):
                return False
            for claim, proof in ASSERTIONS:
                if not claim.search(clause):
                    continue
                candidates = [s for line in cited if not recall.PROXY.search(line)
                              for s in CLAUSE.split(line) if proof.search(s)]
                if not any(not QUESTION.search(s) and bool(NEGATIVE.search(clause))==bool(NEGATIVE.search(s))
                           and not re.search(r"想要?|准备|打算|计划|希望|如果|假设|假如",s[:proof.search(s).start()])
                           and (len(recall._keywords(clause))<4 or recall._keywords(clause)&recall._keywords(s))
                           for s in candidates):
                    return False
        if HISTORY.search(clause) and not HEDGE.search(clause):
            if not recall.mentions_detail(clause,sources):
                return False
    return True


@dataclass(frozen=True)
class Statement:
    kind: str
    text: str
    sources: tuple

    def public(self, sources):
        return {"kind":self.kind,"text":self.text,"refs":[sources.index(m) for m in self.sources]}


def verify(data, selected, cutoff, blocked, *, imagined):
    """Assemble only independently supported parts. Never expose failed text to later turns."""
    if not isinstance(data,dict) or data.keys()!={"parts"} or not isinstance(data["parts"],list) or len(data["parts"])>10:
        raise InvalidReply("Invalid statements")
    valid, fallback = [], []
    for part in data["parts"]:
        if not isinstance(part,dict) or part.keys()!={"kind","text","evidence"}:
            raise InvalidReply("Invalid statement")
        kind, text, evidence = part["kind"],part["text"],part["evidence"]
        if (kind not in KINDS or not isinstance(text,str) or not text.strip() or len(text)>600 or
                not isinstance(evidence,list) or len(evidence)>3 or (imagined and evidence)):
            raise InvalidReply("Invalid statement")
        rows = []
        matched = True
        for e in evidence:
            if (not isinstance(e,dict) or e.keys()!={"ref","quote"} or type(e["ref"]) is not int or
                    not 1<=e["ref"]<=len(selected) or not isinstance(e["quote"],str)):
                raise InvalidReply("Invalid source")
            m = selected[e["ref"]-1]
            span = normalize(e["quote"])
            if not 2<=len(span)<=48 or span not in normalize(m.text):
                matched = False
            rows.append(m)
        sources = tuple(dict.fromkeys(rows))
        text = recall.citation_dates(text,sources)
        if blocked(text) or "□" in text:
            raise InvalidReply("Private or copied statement")
        if not matched or not recall.supports_dates(text,sources,cutoff):
            continue
        if sources and recall.mentions_detail(text,sources):
            fallback.extend(sources)
        if kind=="回应" and sources:
            kind="事实"
        if kind=="事实" and re.match(r"^(?:那|但|我觉得)?(?:如果|假如|要是|换成|我会|我可能|我应该会)",text.strip()):
            kind="推测"
        if kind=="事实" and (not sources or not recall.mentions_detail(text,sources)):
            continue
        if kind=="推测" and not UNCERTAIN.search(text):
            continue
        if kind=="追问" and not QUESTION.search(text):
            continue
        if not sources:
            if HISTORY.search(text) or voice.PAST_CLAIM.search(text) or any(rx.search(text) for rx,_ in ASSERTIONS):
                continue
        elif not supported(text,sources):
            continue
        if valid and not re.search(r"[。，,！？!?…；;：:\s]$",valid[-1].text) and not re.match(r"[\s，,。！？!?…；;]",text):
            valid[-1] = replace(valid[-1],text=valid[-1].text+"。")
        valid.append(Statement(kind,text,sources))
    sources = tuple(dict.fromkeys(m for p in valid for m in p.sources))
    if not imagined and not sources:
        # Expose vetted originals, never a plausible but unsupported paraphrase.
        return (),tuple(dict.fromkeys(fallback))[:3]
    body = "".join(p.text for p in valid)
    if len(body)>600 or blocked(body) or not recall.supports_dates(body,sources,cutoff):
        raise InvalidReply("Invalid assembled reply")
    return tuple(valid),sources
