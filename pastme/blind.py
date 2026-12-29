"""Loopback-only human rating of an already shuffled answer sheet."""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock


class Conflict(Exception):
    pass


def require(value):
    if not value:
        raise ValueError("Invalid blind review data")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as temp:
        json.dump(value, temp, ensure_ascii=False, indent=2)
        temp.flush()
        os.fsync(temp.fileno())
    os.replace(temp.name, path)


def encode(item, vote):
    """Convert one partial UI vote to the existing scoring contract."""
    if vote is None:
        return None
    kind = item["kind"]
    if kind == "F":
        require(type(vote) is dict and set(vote) == {"selected", "unsupported"})
        selected, flag = vote["selected"], vote["unsupported"]
        require(flag is None or type(flag) is bool)
        if selected is None:
            return None
        require(type(selected) is list and all(type(i) is int and 0 <= i < len(item["points"])
                                               for i in selected) and len(selected) == len(set(selected)))
        return None if flag is None else {"hits":len(selected), "unsupported":flag}
    if kind == "S":
        require(type(vote) is int and 1 <= vote <= 3)
    elif kind == "T":
        require(type(vote) is bool)
    else:
        require(kind == "D" and vote in ("A", "B", "-"))
    return vote


class Ballot:
    def __init__(self, folder, questions, rubric):
        self.folder = folder
        self.lock = Lock()
        self.sheet = load(folder / "blind.json")
        prompts = {q["id"]:q for q in questions}
        require(len(self.sheet) == len(prompts) == len(questions) and
                {r["id"] for r in self.sheet} == set(prompts) == set(rubric))
        self.items = []
        for row in self.sheet:
            k = row["id"]
            require(row == {**prompts[k], "answers":row["answers"], "ratings":[None]*3})
            require(len(row["answers"]) == 3 and all(type(t) is str and t.strip() for t in row["answers"]))
            # An explicit allowlist keeps the mapping, reference answers, held-out
            # messages, private IDs and model-specific diagnostics off the wire.
            item = {field:row[field] for field in ("date", "clock", "question", "answers")}
            item["kind"] = k[0]
            if k[0] == "F":
                item["points"] = rubric[k]["points"]
            if k[0] in ("F","T"):
                item["evidence"] = [{"at":r["at"][:16], "text":r["quote"]} for r in rubric[k]["before"]]
            self.items.append(item)
        self.draft = folder / "ballot.json"
        self.final = folder / "ratings.json"
        self.state = load(self.draft) if self.draft.exists() else {
            "revision":0, "position":0, "votes":[[None]*3 for _ in self.sheet]}
        self.finished = self.final.exists()
        self.convert(self.state["votes"])
        if self.finished:
            require(load(self.final) == self.convert(self.state["votes"], complete=True))

    def convert(self, votes, complete=False):
        require(type(votes) is list and len(votes) == len(self.items))
        rated = []
        for item, row, group in zip(self.items, self.sheet, votes):
            require(type(group) is list and len(group) == 3)
            values = [encode(item,vote) for vote in group]
            require(not complete or None not in values)
            rated.append({**row,"ratings":values})
        return rated

    def view(self):
        with self.lock:
            return {**self.state, "items":self.items, "finished":self.finished}

    def update(self, data):
        require(type(data) is dict and set(data) == {"revision","position","votes","finish"})
        rev, pos, finish = data["revision"], data["position"], data["finish"]
        require(type(rev) is int and type(pos) is int and 0 <= pos < len(self.items) and type(finish) is bool)
        with self.lock:
            if self.finished or rev != self.state["revision"]:
                raise Conflict
            rated = self.convert(data["votes"], complete=finish)
            state = dict(revision=rev+1, position=pos, votes=data["votes"])
            save(self.draft, state)
            self.state = state
            if finish:
                save(self.final, rated)
                self.finished = True
            return {"revision":rev+1, "finished":self.finished}


def handler(ballot):
    assets = Path(__file__).with_name("ballot")
    pages = {url:(mime, (assets/file).read_bytes()) for url, mime, file in (
        ("/","text/html","index.html"), ("/style.css","text/css","style.css"),
        ("/ballot.js","text/javascript","ballot.js"))}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def send_data(self, status, mime, body):
            self.send_response(status)
            self.send_header("Content-Type", mime+"; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                             "base-uri 'none'; form-action 'none'; object-src 'none'")
            self.end_headers()
            self.wfile.write(body)

        def respond(self, code, data=None):
            self.send_data(code, "application/json", json.dumps(data, ensure_ascii=False).encode())

        def local(self, changing=False):
            host = f"127.0.0.1:{self.server.server_port}"
            origin = self.headers.get("Origin")
            return (self.headers.get("Host") == host and (origin == "http://"+host or
                    (not changing and origin is None)))

        def do_GET(self):
            if not self.local():
                return self.respond(403)
            if self.path == "/api/ballot":
                return self.respond(200, ballot.view())
            if self.path not in pages:
                return self.respond(404)
            self.send_data(200, *pages[self.path])

        def do_POST(self):
            if not self.local(changing=True):
                return self.respond(403)
            if self.path != "/api/ballot":
                return self.respond(404)
            if self.headers.get_content_type() != "application/json":
                return self.respond(415)
            try:
                size = int(self.headers.get("Content-Length","0"))
                require(0 < size <= 32768)
                self.respond(200, ballot.update(json.loads(self.rfile.read(size))))
            except Conflict:
                self.respond(409)
            except (TypeError, ValueError, RecursionError):
                self.respond(400)
            except OSError:
                self.respond(500)

    return Handler


def serve(folder, questions, rubric, port):
    ballot = Ballot(folder, questions, rubric)
    with ThreadingHTTPServer(("127.0.0.1", port), handler(ballot)) as server:
        print(f"Blind review at http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
