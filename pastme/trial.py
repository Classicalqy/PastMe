"""Run fixed, fictional prompts against the serving API. Print raw outputs only."""

import argparse
import json
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .coverage import SNAPSHOTS
from .server import DEFAULT_PORT

PROMPTS = ("最近有什么问题，让你忍不住想弄明白？", "你用示波器做了什么？")
FOLLOW_UP = ("你为什么撤掉那张图？", "后来为这件事花了多久？你后悔吗？")


def run(port, *, follow_up_only=False):
    url = f"http://127.0.0.1:{port}"
    with urlopen(url + "/", timeout=5) as page:
        html = page.read().decode()
    model = html.split('name="pastme-model" content="')[1].split('"')[0]
    provider = html.split('name="pastme-provider" content="')[1].split('"')[0]
    target = html.split('name="pastme-target" content="')[1].split('"')[0]
    if 'name="pastme-missing-key"' in html:
        key_name = html.split('name="pastme-key-name" content="')[1].split('"')[0]
        raise SystemExit(f"Set {key_name} before running the trial.")
    rows = []

    def ask(date, question, parent=None):
        data = json.dumps(dict(date=date, question=question, parent=parent)).encode()
        request = Request(url + "/api/ask", data, {"Content-Type":"application/json", "X-PastMe-Target":target})
        start = perf_counter()
        try:
            with urlopen(request, timeout=120) as response:
                result = json.load(response)
        except HTTPError as error:
            rows.append(dict(date=date, question=question, follow_up=parent is not None,
                             error=error.code, seconds=round(perf_counter() - start, 3)))
            return None
        rows.append(dict(date=date, question=question, follow_up=parent is not None,
                         kind=result["kind"], body=result["body"], sources=result["sources"],
                         seconds=round(perf_counter() - start, 3)))
        return result.get("context")

    if not follow_up_only:
        for question in PROMPTS:
            for date in SNAPSHOTS:
                ask(date, question)
    parent = ask("2025-12", FOLLOW_UP[0])
    if parent:
        ask("2025-12", FOLLOW_UP[1], parent)
    return dict(synthetic=True, provider=provider, model=model, results=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--follow-up-only", action="store_true",
                        help="Run only the two-turn conversation for December 2025")
    args = parser.parse_args()
    print(json.dumps(run(args.port, follow_up_only=args.follow_up_only), ensure_ascii=False, indent=2))
