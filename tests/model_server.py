"""A made-up model behind OpenAI's Responses API, on loopback (item codex-engine): what it says is
written beforehand, so that the Codex installed here can be run with no account and no model."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_count = iter(range(1, 1_000_000))


def call(tool: str, **arguments) -> dict:
    return {"type": "function_call", "call_id": f"call_{next(_count)}", "name": tool, "arguments": json.dumps(arguments)}


def say(text: str) -> dict:
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


class ModelServer:
    """Each request is answered with the next of `answers`, a list of what `call` and `say` make,
    and kept in `asked`."""

    def __init__(self, *answers: list[dict]):
        self.answers, self.asked = list(answers), []
        # Sent with each answer besides its own.
        self.headers: dict[str, str] = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_POST(self):
                outer.asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                items = outer.answers.pop(0) if outer.answers else [say("There is nothing more to say.")]
                name = f"response_{len(outer.asked)}"
                usage = {"input_tokens": 100, "input_tokens_details": {"cached_tokens": 40}, "output_tokens": 10,
                         "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 110}
                events = [{"type": "response.created", "response": {"id": name}},
                          *({"type": "response.output_item.done", "output_index": i, "item": item} for i, item in enumerate(items)),
                          {"type": "response.completed", "response": {"id": name, "usage": usage}}]
                body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                for header, value in outer.headers.items():
                    self.send_header(header, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self._http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.config = (
            'model = "made-up"\nmodel_provider = "made-up"\ncheck_for_update_on_startup = false\n'
            '[analytics]\nenabled = false\n[model_providers.made-up]\nname = "made-up"\nwire_api = "responses"\n'
            f'base_url = "http://127.0.0.1:{self._http.server_address[1]}/v1"\n')

    def outputs(self) -> list[str]:
        """What the model was told its calls gave, as its last request has them."""
        return [str(i.get("output")) for i in self.asked[-1]["input"] if i.get("type") == "function_call_output"]

    def __enter__(self):
        threading.Thread(target=self._http.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *error):
        self._http.shutdown()
        self._http.server_close()
