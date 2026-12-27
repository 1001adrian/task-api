import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from tasks import CompletionStatus, TaskChanges, TaskIdentifier, TaskStore, TaskTitle


class ApiResponse:
    def __init__(self, status_code, payload):
        self._status_code = status_code
        self._payload = payload

    @classmethod
    def ok(cls, payload):
        return cls(200, payload)

    @classmethod
    def created(cls, payload):
        return cls(201, payload)

    @classmethod
    def bad_request(cls, error):
        return cls(400, {"error": str(error)})

    @classmethod
    def not_found(cls):
        return cls(404, {"error": "not found"})

    def send_through(self, handler):
        payload = self._payload
        body_text = json.dumps(payload)
        body = body_text.encode()
        status_code = self._status_code
        handler.send_response(status_code)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        output_stream = handler.wfile
        output_stream.write(body)


class RequestPath:
    def __init__(self, path_text):
        self._path_text = path_text

    def is_task_collection(self):
        return self._path_text == "/tasks"

    def task_identifier(self):
        segments = self._segments()
        if len(segments) != 2:
            return None
        if segments[0] != "tasks":
            return None
        return TaskIdentifier.from_path_segment(segments[1])

    def _segments(self):
        path_text = self._path_text
        stripped_path = path_text.strip("/")
        return stripped_path.split("/")


class TaskPayload:
    def __init__(self, payload):
        self._payload = payload

    def creation_title(self):
        return TaskTitle(self._value("title", ""))

    def changes(self):
        title = self._optional_title()
        completion_status = self._optional_completion_status()
        return TaskChanges(title, completion_status)

    def _optional_title(self):
        title_text = self._value("title")
        if title_text is None:
            return None
        return TaskTitle(title_text)

    def _optional_completion_status(self):
        completion_value = self._value("done")
        if completion_value is None:
            return None
        return CompletionStatus.from_boolean(completion_value)

    def _value(self, key, default_value=None):
        payload = self._payload
        return payload.get(key, default_value)


class TaskQueries:
    def __init__(self, task_store):
        self._task_store = task_store

    def list_tasks(self):
        task_store = self._task_store
        tasks = task_store.list_all()
        return ApiResponse.ok(tasks)

    def get_task(self, identifier):
        task_store = self._task_store
        task = task_store.get(identifier)
        if task is None:
            return ApiResponse.not_found()
        return ApiResponse.ok(task)


class TaskCommands:
    def __init__(self, task_store):
        self._task_store = task_store

    def create_task(self, payload):
        try:
            return self._create_task(payload)
        except ValueError as error:
            return ApiResponse.bad_request(error)

    def update_task(self, identifier, payload):
        task_store = self._task_store
        if not task_store.contains(identifier):
            return ApiResponse.not_found()
        try:
            return self._update_task(identifier, payload)
        except ValueError as error:
            return ApiResponse.bad_request(error)

    def delete_task(self, identifier):
        task_store = self._task_store
        if not task_store.delete(identifier):
            return ApiResponse.not_found()
        return ApiResponse.ok({"deleted": int(identifier)})

    def _create_task(self, payload):
        task_payload = TaskPayload(payload)
        title = task_payload.creation_title()
        completion_status = CompletionStatus.pending()
        task_store = self._task_store
        created_task = task_store.create(title, completion_status)
        return ApiResponse.created(created_task)

    def _update_task(self, identifier, payload):
        task_payload = TaskPayload(payload)
        changes = task_payload.changes()
        task_store = self._task_store
        updated_task = task_store.update(identifier, changes)
        return ApiResponse.ok(updated_task)


class TaskRouter:
    def __init__(self, task_queries, task_commands):
        self._task_queries = task_queries
        self._task_commands = task_commands

    def get_response(self, request_path):
        if request_path.is_task_collection():
            task_queries = self._task_queries
            return task_queries.list_tasks()
        identifier = request_path.task_identifier()
        if identifier is None:
            return ApiResponse.not_found()
        task_queries = self._task_queries
        return task_queries.get_task(identifier)

    def post_response(self, payload):
        task_commands = self._task_commands
        return task_commands.create_task(payload)

    def put_response(self, identifier, payload):
        task_commands = self._task_commands
        return task_commands.update_task(identifier, payload)

    def delete_response(self, request_path):
        identifier = request_path.task_identifier()
        if identifier is None:
            return ApiResponse.not_found()
        task_commands = self._task_commands
        return task_commands.delete_task(identifier)


class JsonBodyReader:
    def __init__(self, headers, input_stream):
        self._headers = headers
        self._input_stream = input_stream

    def read_payload(self, handler):
        try:
            return self._read()
        except ValueError as error:
            response = ApiResponse.bad_request(error)
            response.send_through(handler)
            return None

    def _read(self):
        headers = self._headers
        content_length = int(headers.get("Content-Length") or 0)
        input_stream = self._input_stream
        raw_body = input_stream.read(content_length)
        payload = json.loads(raw_body or b"{}")
        if not isinstance(payload, dict):
            raise ValueError("JSON object is required")
        return payload


task_store = TaskStore()
task_router = TaskRouter(TaskQueries(task_store), TaskCommands(task_store))


class TaskRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        request_path = RequestPath(self.path)
        response = task_router.get_response(request_path)
        return self._respond(response)

    def do_POST(self):
        request_path = RequestPath(self.path)
        if not request_path.is_task_collection():
            return self._respond_not_found()
        payload = self._read_payload()
        if payload is None:
            return None
        response = task_router.post_response(payload)
        return self._respond(response)

    def do_PUT(self):
        request_path = RequestPath(self.path)
        identifier = request_path.task_identifier()
        if identifier is None:
            return self._respond_not_found()
        payload = self._read_payload()
        if payload is None:
            return None
        response = task_router.put_response(identifier, payload)
        return self._respond(response)

    def do_DELETE(self):
        request_path = RequestPath(self.path)
        response = task_router.delete_response(request_path)
        return self._respond(response)

    def log_message(self, format_text, *arguments):
        pass

    def _read_payload(self):
        headers = self.headers
        input_stream = self.rfile
        body_reader = JsonBodyReader(headers, input_stream)
        return body_reader.read_payload(self)

    def _respond_not_found(self):
        response = ApiResponse.not_found()
        return self._respond(response)

    def _respond(self, response):
        response.send_through(self)


if __name__ == "__main__":
    print("Serving on http://localhost:8000/tasks")
    server = HTTPServer(("localhost", 8000), TaskRequestHandler)
    server.serve_forever()
