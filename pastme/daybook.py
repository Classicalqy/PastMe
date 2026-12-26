"""A read-only calendar. No model, outbound requests, or cached transcripts."""

from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import date, datetime, timedelta
from itertools import groupby
from pathlib import Path
import re

from .coverage import LOCAL_TIME
from .persona import TOPICS, PATTERNS, THINK, SPEAK
from .profile_source import load, MATERIAL


# Summaries use fixed vocabulary only. An occurrence describes a discussion,
# never proof of a trip, purchase, activity or state of mind.
SUBJECTS = {
    "乐器与演奏": r"吉他|钢琴|小提琴|乐器|推弦|和弦|六线谱",
    "音乐与声音": r"音乐|歌曲|作曲|编曲|音响|旋律|音色|歌手|耳机",
    "动画与追番": r"看番|追番|番剧|几个番|动漫|圣地巡礼|日漫",
    "电影与剧集": r"电影|影片|影评|影视|观后感|电视剧|第.季|剧集",
    "摄影与修图": r"摄影|相机|拍照|取景器|修图|快门|烟花|照片|镜头",
    "文学与艺术": r"小说|诗歌|文学|绘画|美术|艺术|书法|美学|画展|博物馆",
    "游戏与联机": r"(?<!权力的)游戏|联机|单机|玩家|装备|存档|steam\b",
    "运动与赛事": r"足球|赛车|骑行|骑车|自行车|垒球|羽毛球|篮球|跑步|大奖赛",
    "旅行与交通": r"旅[游行]|行程|交通|地铁|车站|高铁|航班|机场|值机|登机|行李|机票|景点|出发|退票|去.{1,6}玩",
    "住宿与日用": r"酒店|房卡|寄件|快递|公寓|宿舍|订房|住宿|租房|入住|退房",
    "吃饭与做菜": r"早餐|午饭|晚餐|晚饭|做饭|食堂|餐厅|好吃|咖啡|外卖",
    "措辞与沟通": r"语气|委婉|礼貌|措辞|回信|怎么回复|怎么回[他她]|邮件|不好意思|打扰",
    "翻译与润色": r"翻译|译成|润色|怎么用英语说|怎么用英文说|改写|translate",
    "学习与复习": r"课程|作业|考试|上课|复习|选课|期末|期中",
    "申请与规划": r"申请|实习|暑研|推荐信|毕业设计|求职|面试|简历",
    "写作与阅读": r"论文|这篇|这段话|文献|组会|摘要",
    "代码与工具": r"命令行|代码|程序|报错|服务器|文件夹|终端|编译|安装|python|linux",
    "数学与推导": r"矩阵|函数|公式|微分|积分|方程|概率|推导|定理|线性代数",
    "物理与电子": r"物理|实验|电路|电压|元件|电子学|测量|光学|示波器",
    "机器学习与模型": r"机器学习|神经网络|训练集|深度学习|学习率|模型|梯度",
}
MATCH = [(label, re.compile(expr, re.I)) for label, expr in SUBJECTS.items()]
HIDE = re.compile(
    r"(?i)(?:\b(?:key|token|authorization|cookie|bearer|email|tel|api_key)\b|"
    r"\b[0-9a-f]{16,}\b|(?:\d[ -]?){7,}|/[^ ]+/|[a-z]:\\|微信|电话号|邮箱|"
    r"卡号|真实姓名|我叫|名字是|手机号|具体地址|病历|诊断|就医|医院|处方|手术|"
    r"护照|证件|签证|[\w.+-]+\.(?:org|com|net|edu|cn)\b|\d{3,}[- ]\d{3,})"
)
SELF = re.compile(r"^我(?:正在|在[^想问]|刚刚|刚才|刚[去买看做]|拍了|买了|昨天|今天|参加过|已经|最近在)")
PLAN = re.compile(r"^我?(?:想要|希望|准备|打算|计划|想[去学买做看试])")
PERIODS = ("凌晨", "早上", "上午", "中午", "下午", "晚上", "深夜")


def parse_point(day, clock=None):
    if not isinstance(day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
        raise ValueError("Invalid date")
    d = date.fromisoformat(day)
    if not 1900 <= d.year <= 9998:
        raise ValueError("Unsupported date")
    if clock is not None and (not isinstance(clock, str)
                              or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", clock, re.ASCII)):
        raise ValueError("Invalid time")
    start = datetime(d.year, d.month, d.day, tzinfo=LOCAL_TIME)
    if clock is None:
        return start, start + timedelta(days=1)
    h, m = map(int, clock.split(":"))
    return start, start + timedelta(hours=h, minutes=m+1)


def part(hour):
    return PERIODS[bisect_right([5, 9, 11, 14, 18, 23], hour)]


def eligible(r):
    return r.usable and not HIDE.search(r.text)


def excerpt(r):
    # Short evidence is returned only on explicit request for that day.
    if not eligible(r) or r.form in {"safe", "code", "material"} or MATERIAL.search(r.text):
        return None
    if not r.style and not (len(r.text) <= 240 and PLAN.search(r.text)):
        return None
    return r.text[:120]


def classify(r):
    if not eligible(r):
        return ()
    if r.form not in {"safe", "code", "material"} and len(r.text) <= 240:
        matches = tuple(k for k, pattern in MATCH if pattern.search(r.text))
        if matches:
            return matches[:3]
    return (TOPICS[r.topic],) if r.topic in TOPICS and r.topic != "other" else ()


def _question(text, topic):
    """Describe the request, never infer a real-world outcome from its subject."""
    if re.search(r"(能不能|可以|帮我|请|怎么|如何).{0,5}(翻译|译成)|怎么用英[语文]说", text):
        return "我在问一句话该怎么翻译"
    if re.search(r"(请|能不能|可以|帮我|怎么|如何).{0,5}润色", text):
        return "我在琢磨怎么润色文字"
    if not topic:
        return ""
    if re.search(r"推导|怎么证明|如何证明|证明一下", text):
        return f"聊到{topic}时，我在问推导或证明的过程"
    if re.search(r"有什么区别|有何区别|有什么不同|区别在|区别是|差别|有何差异", text):
        return f"聊到{topic}时，我在问两者有什么区别"
    if re.search(r"哪个好|选哪|怎么选|哪个更|推荐哪|哪种更", text):
        return f"聊到{topic}时，我在比较不同的选择"
    if re.search(r"怎么解决|怎么修复|如何解决|怎么排查|为什么报错|怎么报错", text):
        return f"我在问怎么解决一个和{topic}有关的问题"
    if PATTERNS["why"].search(text):
        return f"聊到{topic}时，我在追问原因"
    if re.search(r"什么意思|是啥意思|指的是|^什么是|是什么含义|是指什么", text):
        return f"我在问一个和{topic}有关的说法是什么意思"
    if re.search(r"如何评价|你觉得|你怎么看|你认为|有何建议|有什么建议", text):
        return f"聊到{topic}时，我问了 ChatGPT 的看法"
    if re.search(r"如果|假如|假设|要是", text) and re.search(r"会|如何|怎么|[?？]|吗", text):
        return f"聊到{topic}时，我提出了一个假设"
    if re.search(r"怎么(?!回事|样|理解|觉得|看|可能)|如何(?!理解|评价|看待)", text):
        return f"我问了个关于{topic}的问题，想知道具体怎么做"
    if re.search(r"是不是|能否理解|可以理解为|对不对|是否正确", text):
        return f"聊到{topic}时，我在确认自己的理解"
    return ""


def _activity(series, subjects):
    """Only describe actions directly supported by short, displayable turns."""
    for i, (_, labels, text) in enumerate(series):
        if not text:
            continue
        if "电影与剧集" in labels and re.search(r"推荐.{0,15}电影|电影.{0,4}推荐", text):
            changes = sum(bool(s and re.fullmatch(r"换一部[吧！!。？?]*", s)) for _, _, s in series[i+1:])
            return "我在请 ChatGPT 推荐电影" + (f"。之后又有 {changes} 条消息只说了「换一部」" if changes else "")
        if "乐器与演奏" in labels and re.search(r"哪个更?好学|学哪[个种]|哪个更?容易学", text):
            return "我在比较哪种乐器更好学"
        if "摄影与修图" in labels and re.search(r"(如何|怎么).{0,8}(修图|后期|调色|修照片)", text):
            return "我在问怎么修" + ("烟花照片" if "烟花" in text else "照片")
        if "旅行与交通" in labels and re.search(r"规划.*行程|安排行程|行程怎么安排", text):
            return "我在问怎么安排行程"
        if "措辞与沟通" in labels and re.search(r"怎么回[信复]|如何回[信复]", text):
            return "我在琢磨怎么回复消息"
    for _, labels, text in series:
        if text and labels:
            action = _question(text, labels[0])
            if action:
                return action
    if subjects and sum(1 for _, labels, s in series if s and subjects[0] in labels) >= 3:
        return f"我有好几条消息都提到了{subjects[0]}"
    return ""


def _events(rows, reveal):
    # Split at changes of chat, time of day or long pauses. Never merge two
    # different days. Skip no turns when marking conversation boundaries.
    sessions = []
    for r, labels, snippet in rows:
        if (not sessions or sessions[-1][-1][0].chat != r.chat or
                part(sessions[-1][-1][0].stamp.hour) != part(r.stamp.hour) or
                r.stamp - sessions[-1][-1][0].stamp > timedelta(minutes=45)):
            sessions.append([])
        sessions[-1].append((r, labels, snippet))
    for series in sessions:
        counts = Counter(t for _, labels, _ in series for t in labels)
        if len(counts) > 1:
            counts.pop(TOPICS["daily"], None)
        subjects = [key for key, _ in counts.most_common(3)]
        evidence = []
        for r, labels, snippet in series:
            if not snippet:
                continue
            evidence.append(dict(at=r.stamp.strftime("%H:%M"),
                                 kind="计划与意向" if PLAN.search(snippet) else
                                      "第一人称表述" if SELF.search(snippet) else "当时的发言",
                                 text=snippet, partial=len(r.text) > len(snippet)))
        first = series[0][0].stamp
        event = dict(start=first.strftime("%H:%M"), end=series[-1][0].stamp.strftime("%H:%M"),
                     period=part(first.hour), n=len(series), available=len(evidence),
                     subjects=subjects, activity=_activity(series, subjects))
        if reveal:
            event["evidence"] = evidence
        yield event


def _digest(events):
    phrases = []
    for hour, block in groupby(events, key=lambda e: e["period"]):
        block = list(block)
        actions = list(dict.fromkeys(e["activity"] for e in block if e["activity"]))
        subjects = list(dict.fromkeys(k for e in block for k in e["subjects"]))
        if actions:
            phrases.append(hour + "，" + "。".join(actions[:2]))
        elif subjects:
            phrases.append(hour + ("我聊到了" if not phrases else "又提到了") + "、".join(subjects[:3]))
    if not phrases:
        return "有发言记录，但没有足够的线索判断当时在忙什么。"
    return "。".join(phrases) + "。"


def _styles(sample, patterns):
    counts = Counter()
    for row in sample:
        for key, (name, _) in patterns.items():
            if PATTERNS[key].search(row.text):
                counts[name] += 1
    return counts.most_common(3)


class Daybook:
    """Index timestamps once. The answer builder sees no later turns."""

    def __init__(self, turns):
        ordered = sorted(turns, key=lambda r: r.stamp)
        if not ordered:
            raise ValueError("Empty archive")
        self.rows = []
        for r in ordered:
            labels = classify(r)
            snippet = excerpt(r)
            if self.rows and snippet and re.search(r"降噪|局部调整", snippet):
                prev, prior, _ = self.rows[-1]
                if (prev.day == r.day and prev.chat == r.chat and "摄影与修图" in prior
                        and r.stamp - prev.stamp <= timedelta(minutes=45)):
                    labels = ("摄影与修图",)
            self.rows.append((r, labels, snippet))
        self.stamps = [r.stamp for r in ordered]
        self.days = dict(Counter(r.day for r in ordered))

    def lookup(self, day, clock=None, reveal=False):
        start, end = parse_point(day, clock)
        if type(reveal) is not bool:
            raise ValueError("Invalid evidence flag")
        left = bisect_left(self.stamps, start)
        right = bisect_left(self.stamps, end)
        current = self.rows[left:right]
        recent = self.rows[bisect_left(self.stamps, start-timedelta(days=29)):right]
        events = list(_events(current, reveal))
        if current:
            message = _digest(events)
        elif start.date() < self.stamps[0].date() or start.date() > self.stamps[-1].date():
            message = "这一天不在导出的记录范围内。"
        elif clock:
            message = f"这天截至 {clock} 没有找到用户文字记录。"
        else:
            message = "当天没有找到用户文字记录。那天在做什么，暂时无法从聊天里知道。"
        topics = Counter(k for _, labels, _ in recent for k in labels)
        sample = [r for r, _, snippet in recent if snippet and r.style]
        return dict(date=day, clock=clock, n=len(current), count=len({r.chat for r,_,_ in current}),
                    answer=message, events=events, through=right, recent={
                        "n": len(recent), "days": len({r.day for r,_,_ in recent}),
                        "sample": len(sample), "thinking": _styles(sample, THINK),
                        "speaking": _styles(sample, SPEAK),
                        "topics": topics.most_common(5),
                    })

    def query(self, payload):
        if not isinstance(payload, dict):
            raise ValueError("Expected object")
        if payload == {"view":"calendar"}:
            # Navigation only. These counts never participate in an answer.
            return {"days": self.days}
        if "date" not in payload or payload.keys() - {"date", "clock", "reveal"}:
            raise ValueError("Unexpected field")
        return self.lookup(payload["date"], payload.get("clock"), payload.get("reveal", False))


def open_book(source=None, reviewed=False):
    private = Path(__file__).resolve().parents[1] / "private"
    if not source:
        raw = private / "raw"
        exports = list(raw.glob("*.zip"))
        if len(exports) > 1:
            raise ValueError("Select one export")
        source = exports[0] if exports else raw
    return Daybook(load(source, private if reviewed else None))
