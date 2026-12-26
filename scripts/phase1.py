"""Create local, standalone portraits. Never serve these files as web assets."""

import argparse
from base64 import b64encode
import json
from pathlib import Path
import os
import sys
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from pastme.coverage import SNAPSHOTS
from pastme import everyday
from pastme.persona import build, THINK, SPEAK
from pastme.profile_source import load

PRIVATE = ROOT / "private"
DEST = PRIVATE / "reports" / "phase1"


def render(profiles, art="", life=False):
    data = dict(profiles=profiles)
    if life:
        data.update(cues=everyday.CUES)
    else:
        data.update(thinking=THINK, speaking=SPEAK)
    # Avoid HTML parsing (including </script>) of private annotations.
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    template = "everyday.html" if life else "persona.html"
    html = (ROOT / "pastme" / template).read_text(encoding="utf-8")
    style = (ROOT / "pastme/profile.css").read_text(encoding="utf-8")
    return html.replace("__PROFILE_STYLE__", style).replace("__ART__", art).replace("__PROFILES__", encoded)


def reading_copy(profiles):
    """A script-free reading copy containing only the verified review layer."""
    lines = ["# Past Me · 那时的我，会怎么问？", "",
             "私人阅读版。文字来自真实导出的本地统计和 AI 解读，尚未由本人核对。"
             "引用保留用户的措辞和标点，连续提问省略助手回复。", "",
             "| 截止月 | 当期入样 | 字符中位数 | 「如何」起笔 | 「我觉得／我感觉／感觉」起笔 | 以问号收尾 |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for p in profiles:
        s = p["stage"]
        cells = [p["cutoff"], str(s["n"]), str(s["length"] or "—")]
        for key in ("how_open", "stance", "question"):
            hits = s["hits"][key]["n"]
            cells.append(f"{hits / s['n']:.1%}" if s["n"] else "—")
        lines.append("| " + " | ".join(cells) + " |")
    lines.extend(["", "各期互不重叠。样本限以中文或中英混合表达的短发言，"
                  "排除明显的代码、长材料和敏感内容。这些比例描述在 ChatGPT 中的提问习惯。", "",
                  "## 同题拟写", "", "我把模型跑通了，但还没想清楚它为什么有效。你会先问我什么？", "",
                  "以下四句由 AI 按各期风格拟写，仅供比较。", ""])
    for p in profiles:
        lines.append(f"- **{p['cutoff']}**　{p['reading']['imitation']}")
    for p in profiles:
        r = p["reading"]
        lines.extend(["", f"## {p['cutoff']} · {r['headline']}", "", r["intro"], "",
                      f"当期记录覆盖 {p['first']} 至 {p['last']}，共有 {p['period']['n']} 条用户文字。"
                      f"表达样本覆盖 {p['stage']['chats']} 个会话。"])
        for kind, label in (("think", "Thinking Style · 怎么想"),
                            ("speak", "Speaking Style · 怎么说")):
            lines.extend(["", "### " + label])
            for b in r["blocks"]:
                if b["kind"] != kind:
                    continue
                lines.extend(["", f"**{b['title']}**", "", b["body"], "",
                              "同一会话的连续发言" if b["chain"] else "当期原话选读", ""])
                for q in b["quotes"]:
                    tag = "节选" if q["partial"] else "原话"
                    lines.append(f"- {q['day']} · #{q['ref']} · {tag}　{q['text']}")
        lines.extend(["", "### 当时的关注点与自述", "", r["interests"], ""])
        for f in r["facts"]:
            lines.append(f"- {f['day']} · #{f['ref']} · 意译　{f['body']}")
        lines.extend(["", r["caution"], ""])
    return "\n".join(lines)


def write(path, content):
    # Write-only through a freshly created inode, independent of existing modes.
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as out:
        out.write(content)
    Path(out.name).replace(path)


def generate(source, reviewed=False, notes=None, cutoff=None, life=False):
    rows = load(source, PRIVATE if reviewed else None)
    extra = json.loads(notes.read_text(encoding="utf8")) if notes else {}
    profiles = []
    previous = None
    builder = everyday.build if life else build
    for i, month in enumerate(SNAPSHOTS):
        if cutoff is None or month == cutoff:
            info = builder(rows, month, previous, extra[month] if notes else None)
            profiles.append(dict(info, season=i))
        previous = month

    if not profiles or (cutoff and not profiles[0]["total"]["n"]):
        raise ValueError("No history yet")
    base = DEST.with_name("phase1-life") if life else DEST
    if any(p.is_symlink() for p in (PRIVATE, base.parent, base)):
        raise ValueError("No symlinked output directories")
    folder = base if notes else base / "metrics"
    if folder.is_symlink():
        raise ValueError("No symlinked metrics directory")
    folder.mkdir(exist_ok=True, parents=True, mode=0o700)
    artwork = ROOT / "frontend/public/seasons.png"
    art = b64encode(artwork.read_bytes()).decode("ascii") if artwork.is_file() else ""
    for profile in profiles:
        stem = profile["cutoff"]
        write(folder / (stem + ".json"), json.dumps(profile, indent=2, ensure_ascii=False) + "\n")
        write(folder / (stem + ".html"), render([profile], art, life))
    if not cutoff:
        write(folder / "index.html", render(profiles, art, life))
        if notes:
            writer = everyday.reading_copy if life else reading_copy
            write(folder / "portraits.md", writer(profiles))
    return profiles


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, help="单个 ChatGPT 导出 ZIP 或解压目录")
    parser.add_argument("--reviewed", action="store_true", help="合并本机同一份导出的三组既有标注")
    parser.add_argument("--notes", type=Path, help="仅载入已核对的本地解读，须配合 --reviewed")
    parser.add_argument("--only", choices=SNAPSHOTS, help="只生成指定月份的独立文件")
    parser.add_argument("--life", action="store_true", help="独立生成生活、兴趣和语气观察")
    args = parser.parse_args()
    if args.notes and not args.reviewed:
        parser.error("--notes 需要 --reviewed")
    os.umask(0o077)
    source = args.source or PRIVATE / "raw"
    if not args.source:
        archives = list(source.glob("*.zip"))
        if len(archives) > 1:
            parser.error("请指定一份导出。")
        if archives:
            source = archives[0]
    try:
        result = generate(source, args.reviewed, args.notes, args.only, args.life)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, BadZipFile, EOFError, RuntimeError):
        parser.error("生成失败。请检查导出格式、主分支、标注顺序及解读与导出是否对应。未输出对话正文。")
    for x in result:
        print(x["cutoff"], "当期有效文字", x["period"]["n"], "表达样本", x["stage"]["n"])
    name = "phase1-life" if args.life else "phase1"
    print(f"private/reports/{name}/" + ("" if args.notes else "metrics/") + (args.only or "index") + ".html")


if __name__ == "__main__":
    main()
