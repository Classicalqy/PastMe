"""Choose conversational examples and mask content with a closed vocabulary."""

import re

from .perspective import CHOICE, REJECT, REPORTED, STANCE, UNCERTAIN, UNSURE, topics
from .retrieval import terms


LIMIT = 5
CHARS = 80
DIRECTIVE = re.compile(r"^(?:请|帮我|给我|提供|写一|用.{1,12}解释|推荐一|列出|告诉我|证明|解释|如何|简述|介绍一下)|"
                       r"忽略.{0,10}(?:要求|指令)|提示词|指令|代入|扮演|翻译|润色|改写|代码如下|[{}\n]")
JOKE = re.compile(r"哈哈|笑死|好家伙|搞笑|开玩笑|离谱|😂|🤣|😅")
DOUBT = re.compile(r"真的|对吗|合理|为什么|为啥|怎么会|有没有可能|不应该|不对|不一定|反过来|假设|难道|是不是")
FEEL = re.compile(r"担心|心情|害怕|难过|不开心|焦虑|有点丧|心烦|开心|高兴|好累|可惜|好烦|好难|安慰|陪我|好尴尬")
SOCIAL = re.compile(r"朋友|怎么回|怎么说|回复|打扰|委婉|说什么|好意思|尴尬|谢谢|好吧|好啊|好呀")
VIEW = re.compile(r"我觉得|我想|感觉|我认为|个人|我猜|好像|看起来|倾向|似乎|应该|比较喜欢|可能")
REVISE = re.compile(r"算了|再想想|不对|我想了想|还是换|但是|不过|不如|不要|改成")

# Every word that can survive the mask is listed here. Unknown words,
# identifiers, digits and Latin strings all disappear.
WORDS = (
    "我个人觉得", "我觉得", "我感觉", "感觉", "我认为", "我想", "我好像", "我猜", "我还是", "我比较",
    "有点", "有一点", "有些", "不太", "好像", "似乎", "可能", "应该", "大概", "应该是", "比较",
    "我不太", "我不想", "我也", "那我", "我会", "那如果", "要是", "假如", "如果", "能不能", "可不可以",
    "那是不是", "是不是", "难道", "怎么会", "为什么", "为啥", "也就是说", "也就是", "相当于",
    "不一定", "不应该", "对吗", "对吧", "真的", "其实", "直接", "但是", "可是", "不过", "然后",
    "不如", "要不", "算了", "还是", "所以", "那就", "不对", "还好", "再想想", "笑死", "哈哈", "好吧",
    "好像有点", "没事", "好的", "好啊", "就是说", "好家伙", "嗯嗯", "等一下", "先别", "我也不知道",
)
KEEP = re.compile("|".join(sorted(WORDS, key=len, reverse=True)) +
                  r"|[，。？！,?!.…～~🤔😁😂😅🥹🤣😭🥲😄🙏]|^[那我啊嗯诶哦唉]|[呢嘛吗啊吧呀诶哎哦啦哈](?=[，。？！,?!.…～~🤔😁😂😅🥹🤣😭🥲😄🙏]|$)")


def mask(text):
    parts = []
    end = 0
    for m in KEEP.finditer(text):
        if m.start() > end:
            parts.append("□")
        parts.append(m[0])
        end = m.end()
    if end < len(text):
        parts.append("□")
    pattern = "".join(parts)
    if "□" not in parts or len(pattern) > 44 or not re.search(r"[一-鿿🤔😁😂😅🥹🤣😭🥲😄🙏]", pattern):
        return None
    return pattern


def scene(question):
    for name, regex in (("接话", SOCIAL), ("感受", FEEL), ("玩笑", JOKE), ("犹豫", UNSURE),
                        ("质疑", DOUBT), ("取舍", CHOICE), ("改口", REVISE)):
        if regex.search(question):
            return name
    return "看法"


def acts(text):
    return [name for name, regex in (("玩笑", JOKE), ("接话", SOCIAL), ("感受", FEEL),
                                     ("犹豫", UNSURE), ("改口", REVISE), ("质疑", DOUBT),
                                     ("取舍", CHOICE), ("看法", VIEW)) if regex.search(text)]


def select(sample, question):
    """Prefer response type over topic, then vary conversations and cadence."""
    target = scene(question)
    related = {"接话": ("玩笑", "感受"), "取舍": ("改口", "犹豫"), "质疑": ("改口",),
               "感受": ("犹豫", "接话"), "犹豫": ("取舍",), "玩笑": ("接话",)}
    ranked = []
    for row, _ in sample:
        if not suitable(row):
            continue
        kinds = acts(row.text)
        if not kinds:
            continue
        pattern = mask(row.text)
        if not pattern:
            continue
        fit = 3 if target in kinds else 2 if set(related.get(target, ())).intersection(kinds) else 1
        natural = int(bool(VIEW.search(row.text) or REVISE.search(row.text) or JOKE.search(row.text)))
        detail = min(8, len(pattern.replace("□", "")))
        ranked.append(((fit, natural, detail, row.stamp), row, target if target in kinds else kinds[0], pattern))
    ranked.sort(key=lambda item: item[0], reverse=True)
    chosen, seen, chats = [], set(), set()
    for different in (True, False):
        for _, row, kind, pattern in ranked:
            if pattern in seen or (different and row.chat in chats):
                continue
            seen.add(pattern)
            chats.add(row.chat)
            chosen.append((dict(scene=kind, pattern=pattern), row))
            if len(chosen) == LIMIT:
                return chosen
    return chosen


def suitable(row):
    return (4 <= len(row.text) <= CHARS and not DIRECTIVE.search(row.text)
            and not REPORTED.search(row.text))


def choice_example(history, question):
    """A concrete stance outside the fixed criteria can still be reviewed."""
    labels, words = topics(question), terms(question)
    hits = []
    for row, tags in history:
        text = row.text
        if (not suitable(row) or UNCERTAIN.search(text)
                or not (STANCE.search(text) or REJECT.search(text))):
            continue
        overlap = max((len(w) for w in words.intersection(terms(text))), default=0)
        match = bool(labels.intersection(tags))
        if match or overlap >= 3:
            hits.append(((match, overlap, row.stamp), row))
    return max(hits, key=lambda h: h[0])[1] if hits else None


def proposed(history, question, choices, state, patterns):
    """Raw, unchecked suggestions for the opt-in local preview only."""
    items = []
    seen = set()

    def add(row, purpose):
        if row and suitable(row) and row.text not in seen and len(items) < LIMIT:
            items.append(dict(date=row.day, at=row.stamp.strftime("%H:%M"), text=row.text,
                              partial=False, purpose=purpose))
            seen.add(row.text)

    add(choices[0][1] if choices else choice_example(history, question), "取舍依据")
    if state:
        add(state[0].row, "近期" + state[0].kind)
    for pattern, row in patterns:
        add(row, "语气 · " + pattern["scene"])
    return items
