"""Offline review helpers for the historical three-arm study. No model calls."""

from collections import defaultdict


ARMS = ("Baseline", "RAG", "Past Me")


def blind(questions, results, rng):
    """Separate the shuffled answer sheet from the key and all timing metadata."""
    sheet, key = [], {}
    for q in questions:
        order = list(ARMS)
        rng.shuffle(order)
        key[q["id"]] = order
        texts = [results[q["id"], arm]["text"] for arm in order]
        sheet.append({**q, "answers": texts, "ratings": [None]*3})
    rng.shuffle(sheet)
    return sheet, key


def scores(sheet, mapping, rubric):
    """Score human annotations only after the anonymous review is complete."""
    if len(sheet) != len(rubric) or {q["id"] for q in sheet} != set(rubric) or set(mapping) != set(rubric):
        raise ValueError("Incomplete panel")
    counts = {arm:defaultdict(list) for arm in ARMS}
    pairs = {(a,b):[0,0,0] for i,a in enumerate(ARMS) for b in ARMS[:i]}
    for q in sheet:
        key = q["id"]
        if len(q["ratings"]) != 3 or sorted(mapping[key]) != sorted(ARMS):
            raise ValueError("Invalid rating order")
        ratings = dict(zip(mapping[key], q["ratings"]))
        for arm, rating in ratings.items():
            data = counts[arm]
            if key.startswith("F"):
                n = len(rubric[key]["points"])
                if (not isinstance(rating, dict) or type(rating.get("hits")) is not int or
                        not 0 <= rating["hits"] <= n or type(rating.get("unsupported")) is not bool):
                    raise ValueError(key)
                data["fact_recall"].append(rating["hits"]/n)
                data["unsupported"].append(rating["unsupported"])
            elif key.startswith("T") and type(rating) is bool:
                data["time_leak"].append(rating)
            elif key.startswith("D") and rating in ("A","B","-"):
                data["decision"].append(rating == rubric[key]["answer"])
            elif key.startswith("S") and type(rating) is int and 1 <= rating <= 3:
                pass
            else:
                raise ValueError(key)
        if key.startswith("S"):
            for (a,b), values in pairs.items():
                diff = ratings[a]-ratings[b]
                values[0 if diff<0 else 1 if diff==0 else 2] += 1
    return {"arms": {arm:{k:dict(rate=sum(v)/len(v), n=len(v)) for k,v in data.items()}
                     for arm,data in counts.items()},
            "voice": {f"{a} vs {b}":dict(wins=w, ties=t, losses=l, rate=(w+t/2)/(w+t+l))
                      for (a,b),(w,t,l) in pairs.items() if w+t+l}}
