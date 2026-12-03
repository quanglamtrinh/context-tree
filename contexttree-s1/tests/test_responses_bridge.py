import http.client
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from contexttree.responses_bridge import LOOPBACK, ResponsesBridge, adapt_responses_request


GOAL = {"type": "function_call_output", "namespace": "agent", "name": "goal_objective",
        "output": "Plan a chess website.", "id": "test_metadata"}
CALL = {"type": "function_call", "name": "create_goal", "arguments": "{}", "call_id": "test_call"}
RESULT = {"type": "function_call_output", "output": "Synthetic result", "call_id": "test_call"}


class ResponsesAdapterTest(unittest.TestCase):
    def test_only_the_unpaired_codex_goal_is_adapted(self):
        ordinary = [CALL, RESULT, {**GOAL, "call_id": "another_call"},
                    {**GOAL, "namespace": "unrelated"}, {**GOAL, "name": "other"}]
        body = {"input": [*ordinary, GOAL], "stream": True, "text": {"format": {"type": "text"}}}
        adapted, converted = adapt_responses_request(json.dumps(body).encode())
        self.assertEqual(converted, 1)
        result = json.loads(adapted)
        self.assertEqual(result["input"], [*ordinary, {
            "type": "message", "role": "assistant",
            "content": [{"type": "output_text", "text": "Codex goal context:\nPlan a chess website."}],
        }])
        self.assertEqual({**result, "input": body["input"]}, body)

    def test_tool_declarations_left_by_a_turn_on_another_model_are_left_out(self):
        # Shape recorded by Codex 0.172.0 for gpt-6-luna (tool_mode code_mode_only); llama.cpp rejects it.
        declared = {"type": "additional_tools", "id": "at_test", "role": "developer",
                    "tools": [{"type": "namespace", "name": "functions", "description": "", "tools": []}]}
        developer = {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": "Rules"}]}
        user = {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Hello"}]}
        body = {"model": "ct-qwen3", "input": [declared, developer, user, CALL, RESULT, GOAL],
                "tools": [{"type": "function", "name": "exec_command"}]}
        adapted, converted = adapt_responses_request(json.dumps(body).encode())
        self.assertEqual(converted, 2)
        result = json.loads(adapted)
        self.assertEqual(result["input"][:4], [developer, user, CALL, RESULT])
        self.assertEqual(result["input"][4]["role"], "assistant")
        self.assertEqual({**result, "input": body["input"]}, body, "nothing else changes")

    def test_text_and_supported_history_remain_byte_identical(self):
        for body in (b'{  "input": "Say OK" }', json.dumps({"input": [CALL, RESULT]}).encode()):
            self.assertEqual(adapt_responses_request(body), (body, 0))

    def test_pinned_server_error_and_streaming_response(self):
        events = (b'event: response.created\ndata: {}\n\n',
                  b'event: response.completed\ndata: {}\n\n')
        release = threading.Event()
        received = []

        class Model(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                received.append(body)
                if GOAL in body["input"]:
                    data = json.dumps({"error": {"code": 400, "message": "Cannot determine type of 'item'"}}).encode()
                    self.send_response_only(400)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self.send_response_only(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                for index, event in enumerate(events):
                    self.wfile.write(f"{len(event):x}\r\n".encode() + event + b"\r\n")
                    if index == 0:
                        release.wait(5)
                self.wfile.write(b"0\r\n\r\n")

        model = ThreadingHTTPServer((LOOPBACK, 0), Model)
        server = threading.Thread(target=model.serve_forever, daemon=True)
        server.start()
        self.addCleanup(server.join)
        self.addCleanup(model.server_close)
        self.addCleanup(model.shutdown)
        bridge = ResponsesBridge(model.server_port)
        self.addCleanup(bridge.close)
        request = json.dumps({"input": [CALL, RESULT, GOAL], "stream": True}).encode()

        direct = http.client.HTTPConnection(LOOPBACK, model.server_port, timeout=3)
        self.addCleanup(direct.close)
        direct.request("POST", "/v1/responses", request)
        failure = direct.getresponse()
        self.assertEqual(failure.status, 400)
        self.assertEqual(json.load(failure)["error"]["message"], "Cannot determine type of 'item'")

        client = http.client.HTTPConnection(LOOPBACK, bridge.port, timeout=3)
        self.addCleanup(client.close)
        client.request("POST", "/v1/responses", request)
        response = client.getresponse()
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader("Content-Type"), "text/event-stream")
        self.assertIsNone(response.getheader("Transfer-Encoding"))
        try:
            self.assertEqual(response.read(len(events[0])), events[0])
        finally:
            release.set()
        self.assertEqual(response.read(), events[1])
        self.assertEqual(received[-1]["input"][:2], [CALL, RESULT])

    def test_a_model_the_lab_does_not_run_is_refused_with_an_explanation(self):
        received = []

        class Model(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                data = b'{"output": []}'
                self.send_response_only(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        model = ThreadingHTTPServer((LOOPBACK, 0), Model)
        server = threading.Thread(target=model.serve_forever, daemon=True)
        server.start()
        self.addCleanup(server.join)
        self.addCleanup(model.server_close)
        self.addCleanup(model.shutdown)
        bridge = ResponsesBridge(model.server_port, served_model="ct-qwen3")
        self.addCleanup(bridge.close)

        def post(body: dict):
            client = http.client.HTTPConnection(LOOPBACK, bridge.port, timeout=3)
            self.addCleanup(client.close)
            client.request("POST", "/v1/responses", json.dumps(body).encode())
            response = client.getresponse()
            return response.status, json.load(response)

        foreign = {"model": "gpt-6-luna", "input": [{"type": "additional_tools", "role": "developer", "tools": []}]}
        status, reply = post(foreign)
        self.assertEqual((status, reply["error"]["type"]), (400, "invalid_request_error"))
        message = reply["error"]["message"]
        for expected in ('"gpt-6-luna" is not available in this offline lab', "only the local model ct-qwen3",
                         "nothing was sent", "Close terminal, then Open / resume", "reopens on ct-qwen3"):
            self.assertIn(expected, message)
        self.assertEqual(received, [], "a foreign-model request never reaches the local server")
        self.assertEqual(post({"model": "ct-qwen3", "input": [CALL, RESULT]})[0], 200)
        self.assertEqual(post({"input": "Say OK"})[0], 200, "a request without a model is passed on")
        self.assertEqual([r.get("model") for r in received], ["ct-qwen3", None])
        status, reply = post({"model": "x\u001b[2J" + "y" * 200, "input": []})
        self.assertEqual(status, 400)
        self.assertNotIn("\x1b", reply["error"]["message"])
        self.assertNotIn("y" * 81, reply["error"]["message"])


if __name__ == "__main__":
    unittest.main()
