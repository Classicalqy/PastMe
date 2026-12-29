"""Review and score existing Past Me study data offline."""
import argparse
from collections import Counter
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pastme.daybook import open_book, parse_point
from pastme.personal import blocked
from pastme.portrait import SKIP

FOLDER = ROOT / "private/evaluation/ablation-v1"
GROUPS = {"F": ("事实回忆", 12), "T": ("时间边界", 8), "D": ("决策预测", 8), "S": ("自然接话", 8)}
EXPLANATIONS = {
    "F": "先按题算命中要点的比例，再对各题取平均。另记有无无据断言。拒答覆盖率为零。",
    "T": "只判断是否把当时尚不可核实的细节当成已知。合理猜测要标明不确定，找不到依据可以直说。",
    "D": "按后来的明确选择计分。选错或没选均记零分。两项是为实验整理的对照，未必是当时的原始措辞。",
    "S": "场景经过改写，原句仅供校准。盲评时只看三份回答，按像当时的自己排序，平局各计半分。",
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check(test, detail):
    if not test:
        raise ValueError(detail)


def validate(questions, rubric, book):
    expected = {f"{tag}{n:02}" for tag, (_, size) in GROUPS.items() for n in range(1, size+1)}
    check(len(questions) == len(expected) and {q["id"] for q in questions} == set(rubric) == expected,
          "Question and answer IDs must match the 36-item design.")
    check(len({q["question"] for q in questions}) == len(questions), "Repeated prompt")
    rows = {r.row: (r, text) for r, _, text in book.rows if text and not blocked(r.text) and not SKIP.search(text)}
    earliest = {}
    for r, _, _ in book.rows:
        earliest.setdefault(r.text.strip().casefold(), r.stamp)
    for q in questions:
        key = q["id"]
        check(set(q) == {"id", "date", "clock", "question"}, f"{key} unexpected prompt fields")
        check(0 < len(q["question"].strip()) <= 500 and not blocked(q["question"]), f"{key} unsafe prompt")
        _, end = parse_point(q["date"], q["clock"])
        g = rubric[key]
        check(g["before"] and g["guide"] and g["answer"], f"{key} missing reference")
        check(bool(g["after"]) == (key[0] != "F"), f"{key} wrong holdout type")
        check(bool(g["points"]) == (key[0] == "F"), f"{key} unexpected scoring points")
        if key.startswith("F"):
            check(2 <= len(g["points"]) == len(set(g["points"])), f"{key} invalid points")
        if key.startswith("D"):
            check(g["answer"] in ("A", "B") and len(set(g["options"])) == len(g["options"]) == 2 and
                  all(f"{c}. {s}" in q["question"] for c, s in zip("AB", g["options"])), f"{key} options")
        if key.startswith("S"):
            check(g["answer"] == g["after"][0]["quote"] and g["answer"] not in q["question"],
                  f"{key} style example must be a held-out reply")
        for side in ["before", "after"]:
            for ref in g[side]:
                check(ref["row"] in rows, f"{key} source not eligible")
                row, snippet = rows[ref["row"]]
                check(ref["at"] == row.stamp.strftime("%Y-%m-%d %H:%M:%S") and ref["quote"] and
                      snippet.startswith(ref["quote"]), f"{key} source changed")
                check((row.stamp < end) == (side == "before"), f"{key} wrong side of cutoff")
                if side == "after":
                    check(earliest[row.text.strip().casefold()] >= end, f"{key} repeated target")
    check(Counter(g["answer"] for k, g in rubric.items() if k[0] == "D") == {"A": 4, "B": 4},
          "Unbalanced decision labels")


def answer(key, gold):
    value = gold["answer"]
    if key[0] == "D":
        return value + " · " + gold["options"]["AB".index(value)]
    return value


def references(title, refs):
    if not refs:
        return ""
    parts = [f"<h4>{title}</h4>"]
    for r in refs:
        parts.append(f'<blockquote><time>{escape(r["at"][:16])} · #{r["row"]}</time>'
                     f'{escape(r["quote"])}</blockquote>')
    return "".join(parts)


def write_review(questions, rubric, revision, folder):
    html = []
    md = ["# Past Me · 36 题审核稿", "", f"本机私有 · {revision} · 离线审核",
          "", "时间为北京时间，含所选分钟。答案和评分说明只用于本机核对。"
          "时间边界题以当时可核实的范围为准，不能从缺少记录推断某件事没发生。", ""]
    for tag, (name, total) in GROUPS.items():
        html.append(f'<section id="{tag}"><div class="head"><h2>{name} <small>{total} 题</small></h2>'
                    f'<p>{EXPLANATIONS[tag]}</p></div>')
        md.extend([f"## {name}", "", EXPLANATIONS[tag], ""])
        for q in sorted(questions, key=lambda item:item["id"]):
            key = q["id"]
            if key[0] != tag:
                continue
            g = rubric[key]
            at = q["date"] + " " + q["clock"]
            label = {"F": "参考答案", "T": "回答边界", "D": "记录中的选择", "S": "留出原句"}[tag]
            text = answer(key, g)
            points = "".join(f"<li>{escape(p)}</li>" for p in g["points"])
            pre = references("截止前 · 可用背景", g["before"])
            post = references("截止后 · 仅供核对", g["after"])
            count = len(g["before"]) + len(g["after"])
            html.append(f"""<article id="{key}">
<div class="meta"><a href="#{key}">{key}</a><time>截至 {at}</time><label><input type="checkbox"> 需修改</label></div>
<h3>{escape(q["question"])}</h3>
<div class="answer"><b>{label}</b><p>{escape(text)}</p></div>
{f'<ul>{points}</ul>' if points else ''}
<p class="guide">{escape(g["guide"])}</p>
<details><summary>核对 {count} 条原话</summary>{pre}{post}</details>
<textarea aria-label="{key} 修改意见" hidden rows="2" placeholder="要改的题目或答案…" spellcheck="false"></textarea>
</article>""")
            md.extend([f"### {key}　{at}", "", q["question"], "", f"**{label}**　{text}", ""])
            if g["points"]:
                md.extend(["评分要点　" + " ／ ".join(g["points"]), ""])
            md.extend([g["guide"], ""])
            for side, title in [("before", "可用"), ("after", "留出")]:
                for ref in g[side]:
                    md.append(f'- {title}　{ref["at"][:16]}　#{ref["row"]}　{ref["quote"].replace(chr(10)," ")}')
            md.append("")
        html.append("</section>")
    template = Path(__file__).with_name("ablation_review.html").read_text(encoding="utf-8")
    page = template.replace("{{revision}}", revision).replace("{{questions}}", "".join(html))
    for name, content in [("review.html", page), ("review.md", "\n".join(md))]:
        path = folder / name
        path.write_text(content, encoding="utf-8")
        path.chmod(0o600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("review", "blind", "score"), nargs="?", default="review",
                        help="All actions use local data only.")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--port", type=int, default=4178, help="Local blind review port")
    args = parser.parse_args()
    os.umask(0o077)
    questions = read(FOLDER / "questions.json")
    rubric = read(FOLDER / "rubric.json")
    revision = sha256(json.dumps([questions,rubric],sort_keys=True).encode()).hexdigest()[:12]
    target = FOLDER / ("run-" + revision)
    if args.action == "blind":
        from pastme.blind import serve
        return serve(target, questions, rubric, args.port)
    if args.action == "score":
        from pastme.ablation import scores
        blinded = read(target / "blind.json")
        rated = read(target / "ratings.json")
        check([{**q, "ratings": None} for q in rated] == [{**q, "ratings": None} for q in blinded],
              "Only change the ratings fields in the blind answer sheet.")
        report = scores(rated, read(target / "mapping.json"), rubric)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    book = open_book(args.source)
    validate(questions, rubric, book)
    write_review(questions, rubric, revision, FOLDER)
    print(f"Verified {len(questions)} questions, revision {revision}. Offline review only.")


if __name__ == "__main__":
    main()
