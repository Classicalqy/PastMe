"""Loopback synthetic chat, private calendar, or opt-in personalized chat."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import secrets
from urllib.parse import urlsplit

from .agent import Agent, InvalidReply, UnknownContext
from . import cloud, openai_api, providers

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
    config = openai_api.configured(model) if book is None or personal is not None else None
    # An already open tab must refresh before sending data to a restarted service.
    target = secrets.token_hex(12)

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
                tags = {"calendar":"active"} if book is not None else {}
                if config:
                    tags["personal" if personal is not None else "model"] = config.model
                    tags.update({"provider":config.provider, "provider-label":config.label,
                                 "key-name":config.key_name, "target":target})
                    if not config.local and not openai_api.read_key(config):
                        tags["missing-key"] = "1"
                meta = "".join(f'<meta name="pastme-{k}" content="{escape(v)}">' for k,v in tags.items())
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
            if self.path != "/api/daybook" and self.headers.get("X-PastMe-Target", target) != target:
                return self.json(409, {"error":"provider_changed"})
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
        print(f"Past Me · {title} · http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    providers.add_arguments(parser)
    parser.add_argument("--check-config", action="store_true", help="Show model and key status without calling an API")
    parser.add_argument("--port", type=int)
    parser.add_argument("--calendar", action="store_true", help="Private local calendar, no cloud endpoints")
    parser.add_argument("--personal", action="store_true", help="Calendar with optional model replies based on personal excerpts")
    parser.add_argument("--source", type=Path, help="A ChatGPT export ZIP or extracted directory")
    parser.add_argument("--reviewed", action="store_true", help="Apply matching private Phase 1 classifications")
    options = parser.parse_args()
    if options.calendar and options.personal:
        parser.error("Choose --calendar (offline) or --personal (API)")
    config = None
    if not options.calendar:
        config = providers.from_options(parser, options)
        key = openai_api.read_key(config)
        if key and (key in config.model or key in config.label):
            parser.error("API credentials must not appear in the model or host.")
        title = f"{config.label} · {config.model}"
        if options.check_config:
            status = "已配置" if key else "本机接口未使用密钥" if config.local else "未配置"
            print(f"{title} · {config.output} · {config.key_name} {status} · 未请求 API")
            return
        if not key and not config.local:
            print(f"请在本机配置 {config.key_name} 后刷新页面。", flush=True)
    elif options.check_config:
        print("本机日历 · 不使用 API")
        return
    files = assets()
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
            personal = PersonalAgent(book, partial(openai_api.personal_completion, config),
                                     index_factory=open_local, portrait_model=partial(openai_api.structured, config))
            print("本机记忆检索 · " + ("BGE 语义与字词" if personal.index else "字词与话题"), flush=True)
        return serve(4177 if options.port is None else options.port,
                     handler(files, None, config, book, personal),
                     "记忆日历 · " + title if personal else "本机记忆日历")
    if options.reviewed or options.source:
        parser.error("--reviewed and --source require --calendar or --personal")
    agent = Agent(partial(openai_api.completion, config))
    # A cross-period comparison can ask the other three snapshots concurrently.
    with ThreadPoolExecutor(max_workers=3) as worker:
        def dispatch(*args):
            return worker.submit(agent.ask, *args).result()

        app = handler(files, dispatch, config)
        serve(DEFAULT_PORT if options.port is None else options.port, app, title)


if __name__ == "__main__":
    main()
