"""Offline gateway contract tests. No real credentials, sockets or API usage."""

from functools import partial
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from pastme import cloud, openai_api, providers
from pastme.agent import Agent
from pastme.server import handler


class OpenAIGatewayTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.key_file = Path(tmp.name) / "openai.env"
        self.key = "offline-test-credential"
        for stub in (patch.object(openai_api, "KEY_FILE", self.key_file),
                     patch.dict("os.environ", {"OPENAI_API_KEY": self.key}),
                     patch.object(cloud, "HTTPSConnection")):
            stub.start()
            self.addCleanup(stub.stop)
        self.client = cloud.HTTPSConnection.return_value
        self.response = self.client.getresponse.return_value
        self.response.status = 200
        self.model = openai_api.MODELS[0]
        self.agent = Agent(partial(openai_api.completion, self.model))
        self.request = {"date": "2024-12", "question": "你最近在好奇什么？"}

    def call(self, payload=None, *, path="/api/ask", origin="http://127.0.0.1:4176", book=None, personal=None,
             target=None):
        # Send a complete HTTP request through the actual gateway using memory streams.
        body = json.dumps(payload).encode() if payload is not None else b""
        method = "POST" if body else "GET"
        origin_header = f"Origin: {origin}\r\n" if origin is not None else ""
        if target is not None:
            origin_header += f"X-PastMe-Target: {target}\r\n"
        headers = (f"{method} {path} HTTP/1.0\r\nHost: 127.0.0.1:4176\r\n{origin_header}"
                   f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n")
        socket = Mock()
        socket.makefile.return_value = BytesIO(headers.encode() + body)
        output = BytesIO()
        socket.sendall.side_effect = output.write
        files = {"/": ("text/html", b"<head></head>")}
        app = handler(files, self.agent.ask, self.model, book, personal)
        app(socket, ("127.0.0.1", 1234), SimpleNamespace(server_port=4176))
        raw = output.getvalue()
        self.assertNotIn(self.key.encode(), raw)
        return int(raw.split()[1]), raw.split(b"\r\n\r\n", 1)[1]

    def test_calendar_only_local_and_separate_from_cloud(self):
        book = Mock()
        book.query.return_value = {"days": {}}
        route = "/api/daybook"
        req = {"view":"calendar"}
        self.assertEqual(self.call(req, path=route)[0], 404)
        self.assertEqual(self.call(path="/calendar")[0], 404)
        with patch.object(openai_api, "read_key") as key:
            page = self.call(path="/", book=book)[1]
            self.assertIn(b"pastme-calendar", page)
            self.assertNotIn(b"pastme-model", page)
            self.assertEqual(self.call(self.request, book=book)[0], 404)
            self.assertEqual(self.call(path="/openai", book=book)[0], 404)
            for origin in (None, "null", "http://localhost:4000", "https://example.invalid"):
                self.assertEqual(self.call(req, path=route, book=book, origin=origin)[0], 403)
            book.query.assert_not_called()
            self.assertEqual(self.call(req, path=route, book=book)[0], 200)
            book.query.assert_called_once_with(req)
            key.assert_not_called()
        self.client.request.assert_not_called()

    def test_personal_gateway_is_opt_in_and_requires_same_origin(self):
        book, personal = Mock(), Mock()
        personal.query.return_value = {"kind":"no_match"}
        request = dict(date="2024-02-29",question="今天在忙什么？",action="preview")
        route = "/api/personal"
        for options in ({},dict(book=book)):
            self.assertNotIn(b"pastme-personal", self.call(path="/",**options)[1])
            self.assertEqual(self.call(request,path=route,**options)[0],404)
        options = dict(book=book,personal=personal)
        page = self.call(path="/",**options)[1]
        self.assertIn(b"pastme-personal", page)
        self.assertNotIn(b"pastme-model", page)
        self.assertEqual(self.call(self.request, **options)[0],404)
        for origin in [None,"null","https://example.invalid","http://127.0.0.1:4177"]:
            self.assertEqual(self.call(request,path=route,origin=origin,**options)[0],403)
        personal.query.assert_not_called()
        self.assertEqual(self.call(request,path=route,**options)[0],200)
        personal.query.assert_called_once_with(request)
        book.query.assert_not_called()
        self.client.request.assert_not_called()

    def answer(self, text):
        return json.dumps({"choices": [{"finish_reason": "stop", "message": {
            "content": text, "reasoning_content": "not-for-the-browser"}}]}).encode()

    def test_configuration_hot_reload_and_no_request_with_missing_key(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": ""}):
            self.assertIn(b"pastme-missing-key", self.call(path="/")[1])
            self.assertEqual(self.call(self.request)[0], 503)
            self.assertEqual(self.call(path="/private/openai.env")[0], 404)
            self.key_file.write_text(f'# config\nOPENAI_API_KEY="{self.key}"\n',encoding="utf8")
            self.assertNotIn(b"pastme-missing-key", self.call(path="/")[1])
            self.assertEqual(openai_api.read_key(), self.key)
            self.key_file.write_text("OPENAI_API_KEY=another",encoding="utf8")
        self.assertEqual(openai_api.read_key(), self.key)
        cloud.HTTPSConnection.assert_not_called()

    def test_only_openai_routes_available(self):
        for path in ("/", "/openai"):
            status, page = self.call(path=path)
            self.assertEqual(status, 200)
            self.assertIn(b'pastme-model" content="gpt-6-luna"', page)
        self.assertEqual(self.call(path="/unknown")[0], 404)
        self.assertEqual(self.call(self.request, path="/api/ask/unknown")[0], 404)
        cloud.HTTPSConnection.assert_not_called()

    def test_browser_discloses_custom_recipient_without_path_or_credentials(self):
        with patch.object(providers, "SETTINGS", self.key_file), patch.dict("os.environ", {
                "PASTME_CUSTOM_API_KEY": "offline-custom-test"}):
            self.model = providers.configure("custom", "test/model", "https://local.example/tenant1/v1")
            for options in ({}, dict(book=Mock(),personal=Mock())):
                page = self.call(path="/", **options)[1]
                self.assertIn(b'pastme-provider-label" content="local.example"',page)
                self.assertIn(b'pastme-key-name" content="PASTME_CUSTOM_API_KEY"',page)
                self.assertIn(b'content="test/model"',page)
                for private in (b"offline-custom-test",b"tenant1",b"pastme-missing-key"):
                    self.assertNotIn(private,page)
        cloud.HTTPSConnection.assert_not_called()

    def test_old_tab_cannot_send_to_changed_destination(self):
        personal = Mock()
        for options in ({}, dict(path="/api/personal",book=Mock(),personal=personal)):
            status, data = self.call(self.request,target="previous-server",**options)
            self.assertEqual(status,409)
            self.assertEqual(json.loads(data),{"error":"provider_changed"})
        personal.query.assert_not_called()
        cloud.HTTPSConnection.assert_not_called()

    def test_generation_prompt_and_time_boundary(self):
        self.response.read.return_value = self.answer('{"refs":[1],"body":"好奇 Hopfield 网络。"}')
        status, body = self.call(self.request, path="/api/ask/openai")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["sources"], ["2024-12-18"])
        self.assertNotIn(b"not-for-the-browser", body)
        cloud.HTTPSConnection.assert_called_once_with("api.openai.com", timeout=cloud.TIMEOUT)
        args, kwargs = self.client.request.call_args
        self.assertEqual(args, ("POST", "/v1/chat/completions"))
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer " + self.key)
        payload = json.loads(kwargs["body"])
        self.assertNotIn(self.key.encode(), kwargs["body"])
        self.assertEqual(payload["model"], "gpt-6-luna")
        self.assertEqual(payload["reasoning_effort"], "none")
        self.assertTrue(payload["response_format"]["json_schema"]["strict"])
        self.assertFalse(payload["store"])
        self.assertNotIn("示波器", payload["messages"][0]["content"])
        self.assertEqual(payload["messages"][-1]["content"], self.request["question"])
        self.client.close.assert_called_once()
        follow = {**self.request, "date": "2025-12", "parent": json.loads(body)["context"]}
        self.assertEqual(self.call(follow)[0], 409)
        self.assertEqual(self.client.request.call_count, 1)

    def test_openai_quota_and_refusal_not_retried(self):
        self.response.status = 429
        self.response.read.return_value = b'{"error":{"code":"insufficient_quota"}}'
        _, body = self.call(self.request,path="/api/ask/openai")
        self.assertEqual(json.loads(body)["error"],"api_balance")
        self.response.status = 200
        self.response.read.return_value = b'{"choices":[{"message":{"refusal":"declined"}}]}'
        _, body = self.call(self.request,path="/api/ask/openai")
        self.assertEqual(json.loads(body)["error"],"api_refusal")
        self.assertEqual(self.client.request.call_count,2)

    def test_untrusted_origin_and_unknown_data_not_forwarded(self):
        self.assertEqual(self.call(self.request, origin="https://example.org")[0], 403)
        self.assertEqual(self.call({**self.request, "model":"other"})[0], 400)
        status, body = self.call({**self.request, "question":"你用示波器做了什么？"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["kind"], "no_match")
        cloud.HTTPSConnection.assert_not_called()

    def test_error_codes_are_sanitized_no_billable_retries(self):
        self.response.read.return_value = self.key.encode()
        for code, reason in ((401,"api_auth"), (402,"api_balance"), (429,"api_rate"),
                             (500,"api_unavailable"), (307,"api_unavailable")):
            self.response.status = code
            status, body = self.call(self.request)
            self.assertEqual(status, code if code in (401,402,429) else 503)
            self.assertEqual(json.loads(body), {"error":reason})
        self.response.read.assert_called_once_with(8192)
        self.assertEqual(self.client.request.call_count, 5)

    def test_bad_content_retried_once_and_checked_again(self):
        self.response.read.side_effect = [self.answer('  '), self.answer('{"refs":[22],"body":"越界"}')]
        self.assertEqual(self.call(self.request)[0], 502)
        self.assertEqual(self.client.request.call_count, 2)
        self.assertFalse(self.agent.contexts)

    def test_timeout_and_malformed_responses(self):
        self.client.request.side_effect = TimeoutError(self.key)
        self.assertEqual(self.call(self.request)[0], 504)
        self.client.request.side_effect = None
        self.response.read.return_value = b"{}"
        self.assertEqual(self.call(self.request)[0], 503)
        self.response.read.return_value = self.answer(self.key)
        self.assertEqual(self.call(self.request)[0], 503)
