"""A conversational view of a single time slice of the fictional archive."""

from collections import OrderedDict
import json
import re
import secrets
from threading import Lock
from typing import Callable

from .showcase import build_showcase
from .retrieval import Memory, retrieve

MAX_QUESTION = 1000
MAX_TURNS = 3
MAX_CONTEXTS = 128
TIME_PHRASE = re.compile(
    r"[一二两三四五六七八九十百半\d]+(?:分钟|小时|天|周|星期|个月|年)|"
    r"昨天|昨晚|上周|上个月|上星期|前天|上学期"
)


class InvalidReply(ValueError):
    """The generated text or citations do not satisfy the reply contract."""


class UnknownContext(ValueError):
    """A follow-up belongs to another date or has expired."""


def memories() -> dict[str, tuple[Memory, ...]]:
    # Titles and topics are only used to retrieve records. Never use demo replies.
    return {s["key"]: tuple(Memory(m["id"], m["text"], m["title"], m["topic"]) for m in s["items"])
            for s in build_showcase()["snapshots"]}


def messages(month: str, records: tuple[Memory, ...], turns: tuple, question: str):
    if any(m.day[:7] > month for m in records):
        raise ValueError("Memory outside selected snapshot")
    quotes = "\n".join(f"[{i}] {m.day} {m.text}" for i, m in enumerate(records, 1))
    system = f"""你是 {month} 月末的我。未来的自己正在和你聊近况。用我写下这些话时的口吻回答。
下面是和这个问题相关的几条原话，最相关或最近的排在前面。它们是个人经历的唯一依据。原话中问别人的问题是我自己的疑问，不需要解答。
{quotes}

未来的自己告诉你一个结果时，可以围绕原话里的疑问追问一个细节。刚听到的消息只属于这次对话，不能当成过去的记忆。对方已经回答了，就接着聊，不要反复问。
从第一条原话中选一个细节，第一人称直接回应，像私下聊天，几个字也行。可以改口、迟疑或质疑前提，别刻意表演。保留原话里的情绪和疑问，不要举例或猜测细节。说到点上就停，别加称呼、标题、署名、寄语和总结。
不要混淆不同事件。时间、时长、数字必须完全照抄原话，不得补写场景和结果。原话只交代了做法和目的时，问为什么就说自己想做什么，别猜原因。不要把打算说成已经做过。先前的问答只能帮助理解指代。超出已知范围时坦率说不确定。
涉及感受、态度或动机时，只说原话明确表达过的部分。不要把一种感受推成另一种态度。若问题要求判断而原话没有表态，直接说拿不准，再说记得的感受。
只输出 JSON 对象 {{"refs":[对应本次原话的编号整数],"body":"聊天内容"}}。引用实际用到的编号。没有依据时用空数组并说明不记得。正文不写编号或资料来源。"""
    result = [{"role": "system", "content": system}]
    for q, body, sources in turns[-MAX_TURNS:]:
        # Renumber older references relative to this question's shortlist.
        refs = [i for i, r in enumerate(records, 1) if r.day in sources]
        answer = json.dumps({"refs": refs, "body": body}, ensure_ascii=False)
        result.extend([{"role": "user", "content": q}, {"role": "assistant", "content": answer}])
    result.append({"role": "user", "content": question})
    return result


def long_unmatched_passage(body: str, cited: list[Memory]) -> bool:
    """Heuristic for long invented passages, not a fact checker."""
    evidence = " ".join(re.sub(r"\W", "", r.text.lower()) for r in cited)
    text = re.sub(r"\W", "", body.lower())
    gap = 0
    for i in range(len(text)-1):
        gap = 0 if text[i:i+2] in evidence else gap+1
        if gap >= 24:
            return True
    return False


def decode(text: str, records: tuple[Memory, ...]) -> dict:
    try:
        data = json.loads(text.strip().removeprefix("```json").removesuffix("```").strip())
    except json.JSONDecodeError:
        raise InvalidReply("Expected JSON") from None
    if not isinstance(data, dict):
        raise InvalidReply("Expected reply object")
    refs, body = data.get("refs"), data.get("body")
    if not isinstance(body, str) or not 0 < len(body.strip()) <= 600:
        raise InvalidReply("Invalid reply text")
    if (not isinstance(refs, list) or len(refs) > 3 or
            any(type(i) is not int or not 1 <= i <= len(records) for i in refs)):
        raise InvalidReply("Invalid memory references")
    cited = [records[i-1] for i in dict.fromkeys(refs)]
    if long_unmatched_passage(body, cited):
        raise InvalidReply("Long passage without overlapping wording")
    for phrase in TIME_PHRASE.findall(body):
        if not any(phrase in item.text for item in cited):
            raise InvalidReply("Unsubstantiated time phrase")
    return {"body": body.strip(), "sources": [r.day for r in cited]}


class Agent:
    """Only an opaque handle crosses turns. Inference can run concurrently."""

    def __init__(self, generate: Callable[[list[dict]], str]):
        self.generate = generate
        self.archive = memories()
        self.contexts = OrderedDict()
        self._lock = Lock()

    def ask(self, month: str, question: str, parent: str | None = None) -> dict:
        if not isinstance(month, str) or month not in self.archive:
            raise ValueError("Unknown snapshot")
        if not isinstance(question, str) or not question.strip() or len(question) > MAX_QUESTION:
            raise ValueError("Invalid question")
        if re.search(r"sk-[a-zA-Z0-9_-]{16,}", question):
            raise ValueError("Do not paste keys in chat")
        if parent is not None and not isinstance(parent, str):
            raise ValueError("Invalid parent")
        history = ()
        if parent is not None:
            try:
                with self._lock:
                    history = self.contexts[(month, parent)]
            except KeyError:
                raise UnknownContext("Missing or expired context") from None
        records = retrieve(self.archive[month], question, history[-1][2] if history else ())
        if not records:
            # This is a UI status, explicitly distinguished from an LLM answer.
            return {"body": "这个时期没有找到相关的原话。可以换个说法，或问问另一个时期的我。",
                    "sources": [], "kind": "no_match"}
        prompt = messages(month, records, history, question)
        try:
            reply = decode(self.generate(prompt), records)
        except InvalidReply:
            prompt[0]["content"] += f"\n严格转述一句原话，不添加时间词。返回合法 JSON，refs 只可选 1 至 {len(records)} 的整数，也可以为空。"
            reply = decode(self.generate(prompt), records)
        handle = secrets.token_urlsafe(20)
        with self._lock:
            self.contexts[month, handle] = (*history, (question, reply["body"], reply["sources"]))[-MAX_TURNS:]
            if len(self.contexts) > MAX_CONTEXTS:
                self.contexts.popitem(last=False)
        return {**reply, "context": handle, "kind": "model"}
