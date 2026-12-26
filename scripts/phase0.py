"""在本机统计 ChatGPT 历史记录的时间覆盖，不输出对话内容。"""

import argparse
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if not __package__:  # Also support python scripts/phase0.py in an uninstalled clone.
    sys.path.insert(0, str(ROOT))

from pastme.chatgpt import ChatGPTAdapter
from pastme.coverage import analyze, end_exclusive
from pastme.demo import demo_export
from pastme.report import render

RAW = ROOT / "private" / "raw"
REPORTS = ROOT / "private" / "reports"


def summarize(path):
    return analyze(path, ChatGPTAdapter()).summary()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path, nargs="?", help="默认读取 private/raw/ 下唯一的 ZIP")
    parser.add_argument("--demo", action="store_true", help="使用内存中的模拟 ZIP，跳过私人目录")
    parser.add_argument("--through", metavar="YYYY-MM", help="只统计截至指定月份末的有日期消息（UTC+8）")
    parser.add_argument("--html", action="store_true", help="同时生成本地交互报告")
    args = parser.parse_args(argv)
    if args.through is not None:
        try:
            end_exclusive(args.through)
        except ValueError:
            parser.error("请使用有效月份，例如 --through 2025-12。")
    if args.demo and args.zip:
        parser.error("--demo 无需指定 ZIP。")
    path = demo_export() if args.demo else args.zip
    if path is None:
        files = [p for p in RAW.glob("*") if p.is_file() and p.suffix.lower() == ".zip"]
        if len(files) != 1:
            parser.error("请将一份导出 ZIP 放入 private/raw/，或指定单个 ZIP 路径。")
        path = files[0]
    try:
        data = analyze(path, ChatGPTAdapter(), through=args.through)
    except (BadZipFile, OSError, RuntimeError, EOFError, ValueError, KeyError, AttributeError, TypeError):
        parser.error("无法读取导出包。请检查 ZIP 是否完整且包含受支持的 ChatGPT 对话 JSON。")

    report = data.summary()
    if args.demo:
        report["data_kind"] = "synthetic"
    if args.through:
        report["through_utc_plus_8"] = args.through
    if args.html:
        stem = "demo" if args.demo else "coverage"
        filename = stem + (f"-{args.through}" if args.through else "") + ".html"
        try:
            REPORTS.mkdir(mode=0o700, parents=True, exist_ok=True)
            page = render(data, demo=args.demo, through=args.through)
            (REPORTS / filename).write_text(page, encoding="utf-8")
        except OSError:
            parser.error("无法写入本地报告，请检查模板和 private/reports/ 权限。")
        print(f"报告已保存到 private/reports/{filename}", file=sys.stderr)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
