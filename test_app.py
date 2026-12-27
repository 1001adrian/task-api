import io
import json
import unittest

from app import RequestPath, TaskCommands, TaskQueries, TaskRouter
from tasks import TaskIdentifier, TaskStore


class RecordingHandler:
    def __init__(self):
        self.events = []
        output_stream = io.BytesIO()
        self.wfile = output_stream

    def send_response(self, status_code):
        events = self.events
        events.append(("status", status_code))

    def send_header(self, name, value):
        events = self.events
        events.append((name, value))

    def end_headers(self):
        events = self.events
        events.append(("end_headers", None))


def create_router():
    task_store = TaskStore()
    return TaskRouter(TaskQueries(task_store), TaskCommands(task_store))


def send(response):
    handler = RecordingHandler()
    response.send_through(handler)
    return handler


def status_code_of(handler):
    events = handler.events
    return events[0][1]


def payload_of(handler):
    output_stream = handler.wfile
    body = output_stream.getvalue()
    return json.loads(body)


class TestRequestPath(unittest.TestCase):
    def test_recognizes_task_collection(self):
        request_path = RequestPath("/tasks")
        is_collection = request_path.is_task_collection()
        self.assertTrue(is_collection)

    def test_extracts_task_identifier(self):
        request_path = RequestPath("/tasks/7")
        identifier = request_path.task_identifier()
        self.assertEqual(identifier, TaskIdentifier(7))

    def test_rejects_unknown_path(self):
        request_path = RequestPath("/other/7")
        identifier = request_path.task_identifier()
        self.assertIsNone(identifier)


class TestTaskRouter(unittest.TestCase):
    def test_create_task_returns_created_response(self):
        router = create_router()
        handler = send(router.post_response({"title": "Study REST"}))
        self.assertEqual(status_code_of(handler), 201)
        self.assertEqual(payload_of(handler)["title"], "Study REST")

    def test_create_task_without_title_returns_bad_request(self):
        router = create_router()
        handler = send(router.post_response({"title": "  "}))
        self.assertEqual(status_code_of(handler), 400)
        self.assertEqual(payload_of(handler)["error"], "title is required")

    def test_get_missing_task_returns_not_found(self):
        router = create_router()
        handler = send(router.get_response(RequestPath("/tasks/99")))
        self.assertEqual(status_code_of(handler), 404)
        self.assertEqual(payload_of(handler)["error"], "not found")

    def test_update_task_marks_it_done(self):
        router = create_router()
        send(router.post_response({"title": "Study REST"}))
        handler = send(router.put_response(TaskIdentifier(1), {"done": True}))
        self.assertEqual(status_code_of(handler), 200)
        self.assertTrue(payload_of(handler)["done"])

    def test_update_missing_task_returns_not_found_before_validation(self):
        router = create_router()
        handler = send(router.put_response(TaskIdentifier(99), {"title": "  "}))
        self.assertEqual(status_code_of(handler), 404)

    def test_delete_task_returns_deleted_identifier(self):
        router = create_router()
        send(router.post_response({"title": "Temporary"}))
        handler = send(router.delete_response(RequestPath("/tasks/1")))
        self.assertEqual(status_code_of(handler), 200)
        self.assertEqual(payload_of(handler)["deleted"], 1)


if __name__ == "__main__":
    unittest.main()
