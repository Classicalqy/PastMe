"""Run unseen prompts at chosen cutoffs. No API calls unless --live is supplied."""

import argparse
from datetime import datetime
from functools import partial
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from pastme import openai_api, providers
from pastme.cloud import ProviderError
from pastme.agent import InvalidReply
from pastme.daybook import open_book, parse_point
from pastme.personal import PersonalAgent

QUESTIONS = (
    "如果能给十年后的自己寄一张只能录十秒声音的明信片，你会录什么？",
    "朋友第一次做蛋糕，特别难吃。他问你味道怎么样，你会怎么回他？",
)


def normalize(text):
    return re.sub(r"[\W_]", "", text.casefold())


def check(book, dates, live=False, config=None):
    def offline(*_):
        raise RuntimeError("Unexpected model call")

    if live and config is None:
        config = providers.configure()
    model = f"{config.label} · {config.model}" if live else "离线检查"
    agent = PersonalAgent(book, partial(openai_api.personal_completion, config) if live else offline)
    archive = [normalize(r.text) for r, _, _ in book.rows]
    report = ["# Past Me · 新问题试聊", "",
              f"模型为 {model}。首题比较所选时点，第二题只比较首尾。每次均为独立首轮，使用本机画像，不附记忆原话或表达样例。",
              "仅检查忽略标点和空白后的整句包含关系，不能排除语义相近的旧问题。回复均为风格拟写。",
              "样本量、措辞和角色回答仅供本地核对，请勿原样公开。"]
    jobs = []
    for i, q in enumerate(QUESTIONS):
        if any(normalize(q) in text for text in archive):
            raise ValueError("A prompt is already in this export")
        for d in dates if i == 0 else sorted({dates[0],dates[-1]}):
            snapshot = agent.query(dict(date=d, action="portrait"))
            base = dict(date=d, mode="voice", question=q, portraitId=snapshot["id"])
            preview = agent.query(dict(base, action="profile_preview"))
            if preview["kind"] != "preview" or preview["required"] or preview["engine"] != "profile":
                raise ValueError("No valid profile preview")
            jobs.append((base,preview))
    print(f"{len(QUESTIONS)} unseen prompts, {len(jobs)} previews, 0 historical excerpts selected", flush=True)
    if not live:
        return
    dest = ROOT / "private/reports/voice-trial"
    dest.mkdir(exist_ok=True, parents=True)
    path = dest / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".md")
    with path.open("x",encoding="utf8") as report_file:
        report_file.write("\n".join(report)+"\n")
        for base, v in jobs:
            report_file.write(f"\n## {base['date']} · {base['question']}\n\n")
            try:
                result = agent.query(dict(base,action="profile",preview=v["preview"],use=[],useExamples=[]))
                if result["kind"] != "model" or result["mode"] != "voice" or result["sources"] or result["evidence"] or result["examples"]:
                    raise InvalidReply
            except (ProviderError, InvalidReply) as error:
                report_file.write(f"此题未完成，错误为 {getattr(error,'code','invalid_reply')}。\n")
                raise
            for cue in result["background"]:
                report_file.write(f"- {cue['topic']}　{cue['detail']}\n")
            report_file.write("> "+result["body"].replace("\n","\n> ")+"\n")
            report_file.flush()
            print(f"Completed {base['date']}",flush=True)
    print(path.relative_to(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dates",nargs="+",help="One to four YYYY-MM-DD cutoffs")
    parser.add_argument("--source",type=Path)
    parser.add_argument("--reviewed",action="store_true")
    parser.add_argument("--live",action="store_true",help="Up to six paid requests and a private local report")
    providers.add_arguments(parser)
    args = parser.parse_args()
    dates = sorted(set(args.dates))
    if len(dates)>4:
        parser.error("Select up to four dates")
    try:
        for d in dates:
            parse_point(d)
        config = providers.from_options(parser,args) if args.live else None
        check(open_book(args.source,args.reviewed),dates,args.live,config)
    except ProviderError as error:
        parser.error(error.code)
    except (ValueError, OSError) as error:
        parser.error("Check date, input, style sample size, prompt novelty or model output")


if __name__ == "__main__":
    main()
