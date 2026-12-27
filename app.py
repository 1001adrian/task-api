"""HTTP layer: REST API over TaskStore, stdlib only."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from tasks import TaskStore

store = TaskStore()

class Handler(BaseHTTPRequestHandler):
    def _send(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(length) or b"{}")
    def _id(self):
        parts = self.path.strip("/").split("/")
        return int(parts[1]) if len(parts) == 2 and parts[0] == "tasks" and parts[1].isdigit() else None
    def do_GET(self):
        if self.path == "/tasks":
            self._send(200, store.list())
        elif (tid := self._id()) is not None:
            task = store.get(tid)
            self._send(200, task) if task else self._send(404, {"error": "not found"})
        else:
            self._send(404, {"error": "not found"})
    def do_POST(self):
        if self.path != "/tasks":
            return self._send(404, {"error": "not found"})
        try:
            self._send(201, store.create(self._body().get("title", "")))
        except (ValueError, json.JSONDecodeError) as e:
            self._send(400, {"error": str(e)})
    def do_PUT(self):
        tid = self._id()
        if tid is None:
            return self._send(404, {"error": "not found"})
        data = self._body()
        try:
            task = store.update(tid, data.get("title"), data.get("done"))
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        self._send(200, task) if task else self._send(404, {"error": "not found"})
    def do_DELETE(self):
        tid = self._id()
        if tid is not None and store.delete(tid):
            self._send(200, {"deleted": tid})
        else:
            self._send(404, {"error": "not found"})
    def log_message(self, *args):
        pass

if __name__ == "__main__":
    print("Serving on http://localhost:8000/tasks")
    HTTPServer(("localhost", 8000), Handler).serve_forever()
