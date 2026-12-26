"""Build an offline report from allowlisted aggregate fields only."""

import json
from pathlib import Path

from .coverage import Coverage, SNAPSHOTS


def render(data: Coverage, *, demo: bool, through: str | None = None) -> str:
    months = [
        [key, count, data.with_text[key], data.first_user_month[key]]
        for key, count in sorted(data.monthly.items()) if through is None or key <= through
    ]
    boundaries = [key for key in SNAPSHOTS if not through or key <= through]
    if through and through not in boundaries:
        boundaries.append(through)
    elif not through and months and months[-1][0] > boundaries[-1]:
        boundaries.append(months[-1][0])
    payload = {
        "months": months,
        "undated": 0 if through else data.undated,
        "cutoffs": boundaries,
        "totals": {
            key: [sum(row[i] for row in months if row[0] <= key) for i in (1, 2, 3)]
            for key in boundaries
        },
        "through": through,
    }
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    label = "模拟数据 · 非个人记录" if demo else "本地统计 · 私人数据"
    serialized = json.dumps(payload, ensure_ascii=True).replace("<", "\\u003c")
    return template.replace("__SOURCE__", label).replace("__DATA__", serialized)
