from __future__ import annotations

import http.client
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


LOOPBACK = "127.0.0.1"
MAX_REQUEST_BYTES = 16 * 1024 * 1024
UPSTREAM_TIMEOUT = 180
HOP_HEADERS = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te",
               "trailer", "transfer-encoding", "upgrade"}


def requested_model(body: bytes) -> str | None:
    """The model a Responses request names, if it names one."""
    request = json.loads(body)
    model = request.get("model") if isinstance(request, dict) else None
    return model if isinstance(model, str) else None


def foreign_model_message(model: str, served: str) -> str:
    """Shown by the native terminal. Models from the TUI's /model list need OpenAI's service, not this server."""
    name = "".join(c for c in model[:80] if c.isprintable())
    return (f'Model "{name}" is not available in this offline lab; only the local model {served} runs here, so '
            "nothing was sent. In ContextTree, click Close terminal, then Open / resume: the conversation reopens on "
            f"{served}. The other models listed by /model need OpenAI's online service.")


def adapt_responses_request(body: bytes, output_limit: int | None = None) -> tuple[bytes, int]:
    """Adapt a Responses request for the local server. With ``output_limit``, the request may generate at most that
    many tokens (a drafting job's budget); otherwise the server's own default applies."""
    request = json.loads(body)
    if not isinstance(request, dict) or not isinstance(request.get("input"), list):
        return body, 0

    converted = 0
    items = []
    for item in request["input"]:
        if isinstance(item, dict) and item.get("type") == "additional_tools":
            # Tool declarations that a turn on another model (one with an in-band tool list) left in the history.
            # llama.cpp cannot read this item, and the request declares the tools of the local model itself.
            converted += 1
            continue
        if (isinstance(item, dict) and item.get("type") == "function_call_output"
                and item.get("namespace") == "agent" and item.get("name") == "goal_objective"
                and item.get("call_id") in (None, "") and isinstance(item.get("output"), str)):
            # llama.cpp requires call_id on tool results. Keep this unpaired metadata as assistant context.
            item = {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Codex goal context:\n" + item["output"]}],
            }
            converted += 1
        items.append(item)
    limited = output_limit is not None and not (
        isinstance(request.get("max_output_tokens"), int) and 0 < request["max_output_tokens"] <= output_limit)
    if not converted and not limited:
        return body, 0
    request["input"] = items
    if limited:
        request["max_output_tokens"] = output_limit
    return json.dumps(request, ensure_ascii=True).encode("utf-8"), converted


def _excluded_headers(headers) -> set[str]:
    return HOP_HEADERS | {part.strip().lower() for part in headers.get("Connection", "").split(",")}


class ResponsesBridge:
    """Local adapter for the pinned llama.cpp backend; no request payloads are logged.

    With ``served_model``, a Responses request for any other model is refused with an explanation instead of being
    passed to the local server, which cannot run requests built for those models. With ``output_limit``, every
    Responses request may generate at most that many tokens (the bridge for private drafting jobs).
    """

    def __init__(self, model_port: int, served_model: str | None = None, output_limit: int | None = None):
        class RequestHandler(BaseHTTPRequestHandler):
            timeout = UPSTREAM_TIMEOUT

            def forward(self) -> None:
                # The destination is fixed even if the client supplies an absolute URL or Host.
                if not self.path.startswith("/v1/"):
                    self.error_json(404, "Only the local model API is proxied.")
                    return

                body = None
                if self.command == "POST":
                    size = self.headers.get("Content-Length", "")
                    if self.headers.get("Transfer-Encoding") or not size.isdecimal() or len(size) > 10:
                        self.error_json(400, "A valid Content-Length is required for local model requests.")
                        return
                    if int(size) > MAX_REQUEST_BYTES:
                        self.error_json(413, "The local model request is too large.")
                        return
                    try:
                        body = self.rfile.read(int(size))
                    except (TimeoutError, ConnectionError):
                        self.error_json(408, "The local model request was incomplete.")
                        return
                    if len(body) != int(size):
                        self.error_json(400, "The local model request was incomplete.")
                        return
                    if self.path.partition("?")[0] == "/v1/responses":
                        try:
                            model = requested_model(body)
                            body, converted = adapt_responses_request(body, output_limit)
                        except (ValueError, RecursionError):
                            self.error_json(400, "The local Responses request is not valid JSON.")
                            return
                        if served_model is not None and model not in (None, served_model):
                            print("Local model: refused a request for a model this lab does not run.",
                                  file=sys.stderr, flush=True)
                            self.error_json(400, foreign_model_message(model, served_model))
                            return
                        if converted:
                            print(f"Local model: adapted {converted} history item(s) the local server cannot read.",
                                  file=sys.stderr, flush=True)

                connection = http.client.HTTPConnection(LOOPBACK, model_port, timeout=UPSTREAM_TIMEOUT)
                excluded = _excluded_headers(self.headers) | {"host", "content-length", "expect"}
                request_headers = {name: value for name, value in self.headers.items()
                                   if name.lower() not in excluded}
                try:
                    connection.request(self.command, self.path, body=body, headers=request_headers)
                    result = connection.getresponse()
                except (OSError, http.client.HTTPException):
                    connection.close()
                    self.error_json(502, "The local model server did not return a response.")
                    return
                try:
                    self.send_response_only(result.status, result.reason)
                    excluded = _excluded_headers(result.headers)
                    for name, value in result.getheaders():
                        if name.lower() not in excluded:
                            self.send_header(name, value)
                    self.send_header("Connection", "close")
                    self.end_headers()
                    if self.command != "HEAD":
                        while chunk := result.read1(65536):
                            self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # The client cancelled its request.
                except (OSError, http.client.HTTPException) as error:
                    print(f"Local model stream interrupted: {type(error).__name__}.",
                          file=sys.stderr, flush=True)
                finally:
                    connection.close()
                    self.close_connection = True

            def error_json(self, status: int, message: str) -> None:
                kind = "invalid_request_error" if status < 500 else "server_error"
                data = json.dumps({"error": {"code": status, "message": message,
                                             "type": kind}}).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)

            def log_request(self, code="-", size="-") -> None:
                if isinstance(code, int) and code >= 400:
                    print(f"Local model adapter returned HTTP {code}.", file=sys.stderr, flush=True)

            do_GET = do_HEAD = do_POST = forward

        self._server = ThreadingHTTPServer((LOOPBACK, 0), RequestHandler)
        self._thread = Thread(target=self._server.serve_forever, name="local-responses-bridge", daemon=True)
        try:
            self._thread.start()
        except RuntimeError:
            self._server.server_close()
            raise

    @property
    def port(self) -> int:
        return self._server.server_port

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()
