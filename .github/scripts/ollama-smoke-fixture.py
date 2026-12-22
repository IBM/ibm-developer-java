"""Serve deterministic Ollama responses for the regulatory runtime check."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class OllamaFixture(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/embed" and "What changed?" in body["input"]:
            response = {"embeddings": [[1.0] + [0.0] * 383], "prompt_eval_count": 1}
        elif self.path == "/api/chat" and any(
            "What changed?" in message["content"] for message in body["messages"]
        ):
            response = {
                "model": body["model"],
                "created_at": "2025-01-01T00:00:00Z",
                "message": {"role": "assistant", "content": "Fixture response for the regulatory question."},
                "done": True,
                "prompt_eval_count": 1,
                "eval_count": 1,
            }
        else:
            self.send_error(404)
            return

        payload = json.dumps(response).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 11434), OllamaFixture).serve_forever()
