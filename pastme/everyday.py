"""Local life portraits. Keep reviewed examples separate from frequency estimates."""

from collections import Counter
import re

from .coverage import end_exclusive
from .persona import fingerprint, paired
from .profile_source import PRIVATE


QUESTIONS = (
    ("空闲夜晚", "今晚突然空出两个小时，你想干嘛？"),
    ("学点好玩的", "如果只图自己高兴，最近想学点什么？"),
    ("一起出门", "周末我们出去走走，你来安排，会去哪儿？"),
    ("陪我一会儿", "我今天有点丧，不想讲原因。你会怎么回我？"),
)
KINDS = {"taste": "兴趣与选择", "scene": "生活片段", "tone": "感受与表达", "voice": "说话与思考"}
# Discovery only. A mention in an assignment or quoted text is not a preference.
CUES = {
    "影像与阅读": r"电影|影片|影评|镜头|摄影|相机|拍照|修图|小说|诗歌|诗词|书法|绘画|动漫|看番|番剧|美术|影视|剧情|圣地巡礼",
    "音乐与演奏": r"听歌|歌曲|音乐|乐器|吉他|钢琴|小提琴|乐章|乐队|交响|作曲|旋律|音色|演唱会",
    "游戏与运动": r"(?<!权力的)游戏|联机|骑车|骑行|自行车|跑步|足球|棒垒球|赛车|篮球|羽毛球|网球|大奖赛",
    "出门与日用": r"旅行|旅游|景点|住宿|酒店|行李|机场|机票|航班|登机|车站|地铁|售票|门票|耳机|平板|纪念品",
    "语气与态度": r"喜欢|担心|怕|纠结|开心|紧张|好意思|打扰|委婉|无聊|好玩|有趣|有意思|着急|算了|可惜|解压|自然一点",
}
MARKS = ("🤔", "😁", "😢", "😭", "😂", "😨", "🥲", "😓", "😵")
DISCOVERY = {k: re.compile(v) for k, v in CUES.items()}


def _candidates(row):
    # Permit reviewed fragments from slightly longer first-person accounts
    # without letting them change the denominator of short-turn style measures.
    if not row.usable or row.form in {"code", "material", "safe"} or len(row.text) > 240:
        return []
    return [key for key, pattern in DISCOVERY.items() if pattern.search(row.text)]


def _review(note, history, eligible):
    if note["fingerprint"] != fingerprint(history):
        raise ValueError("Wrong historical prefix")
    approved = {}
    scenes = []
    for item in note["scenes"]:
        if item["kind"] not in KINDS or not item["quotes"]:
            raise ValueError("Empty or unknown scene")
        quotes, prev = [], None
        for idx, text in item["quotes"]:
            r = eligible[idx]
            if (not text.strip() or len(text) > 80 or text not in r.text or PRIVATE.search(text)
                    or (not r.style and (text == r.text or not _candidates(r)))):
                raise ValueError("Unverified span")
            if item.get("chain") and prev and not paired(prev, r):
                raise ValueError("Non-consecutive turns")
            if idx in approved:
                raise ValueError("Duplicate turn")
            quote = dict(day=r.day, ref=idx, text=text, partial=text != r.text,
                         in_sample=r.style)
            quotes.append(quote)
            approved[idx] = quote
            prev = r
        scenes.append(dict(kind=item["kind"], label=KINDS[item["kind"]], title=item["title"],
                           body=item["body"], quotes=quotes, chain=bool(item.get("chain"))))
    if {b["kind"] for b in scenes} != set(KINDS):
        raise ValueError("Incomplete portrait")
    # Links support the chosen topic or diction, never assert a historical reply.
    answers = []
    for (label, question), (answer, refs) in zip(QUESTIONS, note["responses"], strict=True):
        if not answer.strip() or not refs or not set(refs) <= set(approved):
            raise ValueError("Missing reference for a creative exercise")
        answers.append(dict(label=label, question=question, text=answer, refs=refs))
    trails = [dict(label=label, quote=approved[ref]) for label, ref in note.get("trails", {}).items()]
    return dict(headline=note["headline"], intro=note["intro"], limit=note["limit"], trails=trails,
                cover=approved[note["cover"]], scenes=scenes, answers=answers,
                count=len(approved), chats=len({eligible[i].chat for i in approved}))


def build(rows, cutoff, previous=None, note=None):
    end = end_exclusive(cutoff)
    start = end_exclusive(previous) if previous else None
    if start and start >= end:
        raise ValueError("Non-increasing dates")
    history = [r for r in rows if r.stamp < end]
    stage = [r for r in history if not start or r.stamp >= start]
    sample = [r for r in stage if r.style]
    eligible = {r.row: r for r in stage if r.usable and len(r.text) <= 240
                and r.form not in {"code", "material", "safe"}}
    cues = Counter(k for r in eligible.values() for k in _candidates(r))
    marks = {m: dict(n=len(found), chats=len({r.chat for r in found}),
                     tail=sum(r.text.endswith(m) for r in found))
             for m in MARKS if (found := [r for r in sample if m in r.text])}
    return dict(cutoff=cutoff, first=min((r.day for r in stage), default=None),
                last=max((r.day for r in stage), default=None),
                period=dict(n=len(stage)), total=dict(n=len(history)),
                stage=dict(n=len(sample), chats=len({r.chat for r in sample}), marks=marks),
                candidates=dict(n=len(eligible), hits={k: cues[k] for k in CUES}),
                reading=_review(note, history, eligible) if note else None)


def reading_copy(profiles):
    """Build a private, script-free copy from the very same reviewed rows."""
    lines = ["# Past Me · 有空的时候", "",
             "四期生活画像 · 私人阅读版", "",
             "先读每期的一句原话。后面有同题拟写、连续提问和逐条出处。", ""]
    for p in profiles:
        r = p["reading"]
        lines.extend([f"**{p['cutoff']}　{r['headline']}**", "",
                      f"> {r['cover']['text']}", "",
                      "原文节选" if r["cover"]["partial"] else "本人原话", ""])
    labels = dict.fromkeys(t["label"] for p in profiles for t in p["reading"]["trails"])
    if labels:
        lines.extend(["## 沿着同一个兴趣读", "", "有些时期没有选到相关原话，留空不代表失去兴趣。", ""])
    for label in labels:
        lines.extend([f"### {label}", ""])
        for p in profiles:
            for entry in p["reading"]["trails"]:
                if entry["label"] == label:
                    q = entry["quote"]
                    tag = "节选" if q["partial"] else "原话"
                    lines.append(f"- {q['day']} · #{q['ref']} · {tag}　{q['text']}")
        lines.append("")
    lines.extend(["## 四道生活题", "",
                  "以下回答由 AI 根据当期的表达和兴趣拟写，均为想象。编号对应写作时参考的原话。"
                  "尤其是安慰朋友一题，只尝试语气，缺少真实场景验证。", ""])
    for i, (_, question) in enumerate(QUESTIONS):
        lines.extend([f"### {question}", ""])
        for p in profiles:
            a = p["reading"]["answers"][i]
            refs = "、".join("#" + str(k) for k in a["refs"])
            lines.extend([f"**{p['cutoff']}**　{a['text']}　（参考 {refs}）", ""])
    for p in profiles:
        r = p["reading"]
        lines.extend([f"## {p['cutoff']} · {r['headline']}", "", r["intro"], "",
                      f"当期记录从 {p['first']} 到 {p['last']}。本篇选了 {r['chats']} 个会话中的 {r['count']} 条发言。", ""])
        for scene in r["scenes"]:
            lines.extend([f"### {scene['title']}", "", scene["body"], "",
                          "同一会话中连续的用户发言，省略助手回复" if scene["chain"] else "原话选读", ""])
            for q in scene["quotes"]:
                label = "节选" if q["partial"] else "原话"
                lines.append(f"- {q['day']} · #{q['ref']} · {label}　{q['text']}")
            lines.append("")
        lines.extend(["**解读边界**　" + r["limit"], ""])
    lines.extend(["## 句尾的变化", "", "| 时期 | 短消息样本 | 含 🤔 | 其中以 🤔 收尾 | 覆盖会话 |",
                  "|---|---:|---:|---:|---:|"])
    for p in profiles:
        s = p["stage"]
        h = s["marks"].get("🤔", {})
        lines.append(f"| {p['cutoff']} | {s['n']} | {h.get('n',0)} | {h.get('tail',0)} | {h.get('chats',0)} |")
    lines.extend(["", "表情按条计，分母是当期全部入样的中文及中英混合短消息，包含学业话题。"
                  "生活片段由 AI 跨主题选读，允许从略长的发言中摘取经核对的短句。"
                  "情绪和偏好是待本人确认的解读。此文件含真实引文，请留在本机。", ""])
    return "\n".join(lines)
