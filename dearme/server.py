"""Loopback synthetic chat, private calendar, or opt-in personalized chat."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
from urllib.parse import urlsplit

from .agent import Agent, InvalidReply, UnknownContext
from . import cloud, openai_api

DIST = Path(__file__).resolve().parents[1] / "frontend/dist"
DEFAULT_PORT = 4176


def assets():
    # Serve only files from the frontend build, never the working directory.
    index = (DIST / "index.html").read_text(encoding="utf8")
    files = {"/": ("text/html; charset=utf-8", index.encode())}
    for path in [DIST / "seasons.png", DIST / "NOTICE.txt", *(DIST / "assets").glob("*")]:
        if path.is_file() and not path.is_symlink():
            files["/" + path.relative_to(DIST).as_posix()] = (
                mimetypes.guess_type(str(path))[0] or "application/octet-stream", path.read_bytes())
    return files


def handler(files, ask, model, book=None, personal=None):
    class Application(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Never log questions, URLs or model replies.

        def send_bytes(self, status, mime, data):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(data)

        def json(self, status, data):
            self.send_bytes(status, "application/json; charset=utf-8",
                            json.dumps(data, ensure_ascii=False).encode())

        def local(self):
            port = self.server.server_port
            host = self.headers.get("Host")
            return (host in (f"127.0.0.1:{port}", f"localhost:{port}") and
                    self.headers.get("Origin") in (None, "http://" + host))

        def do_GET(self):
            if not self.local():
                return self.json(403, {"error": "local_only"})
            path = urlsplit(self.path).path
            if path in ("/", "/calendar" if book is not None else "/openai"):
                mime, content = files["/"]
                if book is not None:
                    meta = '<meta name="dearme-calendar" content="active">'
                    if personal is not None:
                        meta += f'<meta name="dearme-personal" content="{escape(model)}">'
                        if not openai_api.read_key():
                            meta += '<meta name="dearme-missing-key" content="1">'
                else:
                    meta = f'<meta name="dearme-model" content="{escape(model)}">'
                    if not openai_api.read_key():
                        meta += '<meta name="dearme-missing-key" content="1">'
                content = content.replace(b"<head>", b"<head>" + meta.encode(), 1)
                return self.send_bytes(200, mime, content)
            if path not in files:
                return self.json(404, {"error": "not_found"})
            self.send_bytes(200, *files[path])

        def do_POST(self):
            if not self.local():
                return self.json(403, {"error": "local_only"})
            if book is not None:
                if self.path != "/api/daybook" and not (personal is not None and self.path == "/api/personal"):
                    return self.json(404, {"error": "not_found"})
                if not self.headers.get("Origin"):
                    return self.json(403, {"error": "local_only"})
            elif self.path not in ("/api/ask", "/api/ask/openai"):
                return self.json(404, {"error": "not_found"})
            if self.headers.get_content_type() != "application/json":
                return self.json(415, {"error": "expected_json"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 16384:
                    return self.json(413, {"error": "size"})
                payload = json.loads(self.rfile.read(size))
                if book is not None:
                    if self.path == "/api/personal":
                        return self.json(200, personal.query(payload))
                    return self.json(200, book.query(payload))
                if not isinstance(payload, dict) or payload.keys() - {"date", "question", "parent"}:
                    raise ValueError
                result = ask(payload.get("date"), payload.get("question"), payload.get("parent"))
            except UnknownContext:
                return self.json(409, {"error": "expired"})
            except InvalidReply:
                return self.json(502, {"error": "invalid_reply"})
            except cloud.ProviderError as exc:
                return self.json(exc.status, {"error": exc.code})
            except (ValueError, RecursionError):
                return self.json(400, {"error": "bad_input"})
            except Exception:
                return self.json(503, {"error": "generation_failed"})
            self.json(200, result)

    return Application


def serve(port, app, title):
    with ThreadingHTTPServer(("127.0.0.1", port), app) as server:
        print(f"Dear Me · {title} · http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=openai_api.MODELS, default=openai_api.MODELS[0])
    parser.add_argument("--port", type=int)
    parser.add_argument("--calendar", action="store_true", help="Private local calendar, no cloud endpoints")
    parser.add_argument("--personal", action="store_true", help="Calendar with optional OpenAI messages based on reviewed excerpts")
    parser.add_argument("--source", type=Path, help="A ChatGPT export ZIP or extracted directory")
    parser.add_argument("--reviewed", action="store_true", help="Apply matching private Phase 1 classifications")
    options = parser.parse_args()
    files = assets()
    if options.calendar and options.personal:
        parser.error("Choose --calendar (offline) or --personal (OpenAI)")
    if options.calendar or options.personal:
        from .daybook import open_book
        from zipfile import BadZipFile
        try:
            book = open_book(options.source, options.reviewed)
        except (ValueError, OSError, KeyError, TypeError, BadZipFile):
            parser.error("Check the ChatGPT export path, file format and any Phase 1 classifications.")
        personal = None
        if options.personal:
            from .personal import PersonalAgent
            from .semantic import open_local
            personal = PersonalAgent(book, partial(openai_api.completion, options.model, max_tokens=896),
                                     index_factory=open_local, explore=partial(openai_api.structured, options.model))
            print("本机记忆检索 · " + ("BGE 语义与字词" if personal.index else "字词与话题"), flush=True)
        return serve(4177 if options.port is None else options.port,
                     handler(files, None, options.model, book, personal),
                     "记忆日历 · " + options.model if personal else "本机记忆日历")
    if options.reviewed or options.source:
        parser.error("--reviewed and --source require --calendar or --personal")
    if not openai_api.read_key():
        print("Configure private/openai.env and refresh the page.", flush=True)
    agent = Agent(partial(openai_api.completion, options.model))
    # A cross-period comparison can ask the other three snapshots concurrently.
    with ThreadPoolExecutor(max_workers=3) as worker:
        def dispatch(*args):
            return worker.submit(agent.ask, *args).result()

        app = handler(files, dispatch, options.model)
        serve(DEFAULT_PORT if options.port is None else options.port, app, options.model)


if __name__ == "__main__":
    main()
