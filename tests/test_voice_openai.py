"""The openai speech-to-text engine against a fake endpoint on loopback (item
openai-transcribe-retired): which fields each model is sent, and what is read of its answer."""
import json
import threading
from email import message_from_bytes
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from agentloop import voice


@pytest.fixture
def endpoint(monkeypatch, tmp_path):
    """`hear(answer, **settings)` transcribes a made-up recording, the endpoint giving `answer`,
    and returns the result with the form fields that were sent, the recording's left out."""
    state = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            form = message_from_bytes(b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + body)
            state["fields"] = {part.get_param("name", header="Content-Disposition"): part.get_payload()
                               for part in form.get_payload() if not part.get_filename()}
            answer = json.dumps(state["answer"]).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv(voice.OPENAI_URL_ENV, f"http://127.0.0.1:{server.server_port}/")
    recording, key = tmp_path / "memo.webm", tmp_path / "openai.key"
    recording.write_bytes(b"sound")
    key.write_text("made-up", encoding="utf-8")

    def hear(answer, **settings):
        state["answer"] = answer
        got = voice.transcribe(recording, {"engine": "openai", "keyFile": str(key), **settings})
        return got, state["fields"]

    yield hear
    server.shutdown()
    server.server_close()


def test_the_default_model_is_sent_no_language_unless_one_is_set(endpoint):
    got, fields = endpoint({"text": " Привет ", "languages": [{"code": "ru"}]})
    assert fields == {"model": "gpt-transcribe", "response_format": "json"}
    assert got == {"language": "ru", "text": "Привет"}


def test_the_default_model_takes_the_language_as_a_list(endpoint):
    _, fields = endpoint({"text": "x", "languages": []}, language="ru")
    assert fields == {"model": "gpt-transcribe", "response_format": "json", "languages[]": "ru"}


@pytest.mark.parametrize("model, form", [("whisper-1", "verbose_json"), ("gpt-4o-transcribe", "json"),
                                         ("gpt-4o-mini-transcribe", "json")])
def test_the_older_models_keep_the_single_language(endpoint, model, form):
    _, fields = endpoint({"text": "x"}, model=model, language="ru")
    assert fields == {"model": model, "response_format": form, "language": "ru"}


@pytest.mark.parametrize("answer, setting, language", [
    ({"languages": [{"code": "ru"}, {"code": "en"}]}, None, "ru, en"),
    ({"languages": [{"code": "en"}]}, "ru", "en"),
    ({"languages": []}, None, ""),
    ({"languages": []}, "ru", "ru"),
    ({}, "ru", "ru"),
    ({"language": "russian"}, None, "russian"),
    ({"languages": ["ru", {"code": None}, {}]}, None, ""),
    ({"languages": "ru"}, None, ""),
])
def test_the_language_heard_is_read_from_either_shape(endpoint, answer, setting, language):
    got, _ = endpoint({"text": "x", **answer}, **({"language": setting} if setting else {}))
    assert got == {"language": language, "text": "x"}
