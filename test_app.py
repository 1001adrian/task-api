import io
import json
import unittest

from app import RequestPath, TaskRouter
from application import TaskApplicationService
from domain import TaskIdentifier
from infrastructure import InMemoryTaskListRepository


class RecordingHandler:
    def __init__(self):
        self.events = []
        self.wfile = io.BytesIO()

    def send_response(self, status_code):
        self.events.append(("status", status_code))

    def send_header(self, name, value):
        self.events.append((name, value))

    def end_headers(self):
        self.events.append(("end_headers", None))


def create_router():
    repository = InMemoryTaskListRepository()
    return TaskRouter(TaskApplicationService(repository))


def send(response):
    handler = RecordingHandler()
    response.send_through(handler)
    return handler


def status_code_of(handler):
    return handler.events[0][1]


def header_of(handler, name):
    values = [value for event_name, value in handler.events if event_name == name]
    if not values:
        return None
    return values[0]


def payload_of(handler):
    body = handler.wfile.getvalue()
    if not body:
        return None
    return json.loads(body)


def create_task(router, title="Study REST", done=None):
    payload = {"title": title}
    if done is not None:
        payload["done"] = done
    return send(router.post_response(payload))


class TestRequestPath(unittest.TestCase):
    def test_recognizes_task_collection_with_trailing_slash(self):
        self.assertTrue(RequestPath.from_raw_path("/tasks/").is_task_collection())

    def test_extracts_task_identifier(self):
        request_path = RequestPath.from_raw_path("/tasks/7")
        self.assertEqual(request_path.task_identifier(), TaskIdentifier(7))

    def test_rejects_unknown_path(self):
        request_path = RequestPath.from_raw_path("/other/7")
        self.assertIsNone(request_path.task_identifier())
        self.assertFalse(request_path.is_known_route())

    def test_root_and_health_are_known_routes(self):
        self.assertTrue(RequestPath.from_raw_path("/").is_known_route())
        self.assertTrue(RequestPath.from_raw_path("/health").is_known_route())

    def test_allowed_methods_depend_on_route(self):
        collection = RequestPath.from_raw_path("/tasks")
        item = RequestPath.from_raw_path("/tasks/1")
        self.assertIn("POST", collection.allowed_methods())
        self.assertIn("DELETE", item.allowed_methods())
        self.assertNotIn("POST", item.allowed_methods())


class TestTaskRouter(unittest.TestCase):
    def test_create_task_returns_created_response_with_location(self):
        router = create_router()
        handler = create_task(router)
        self.assertEqual(status_code_of(handler), 201)
        self.assertEqual(header_of(handler, "Location"), "/tasks/1")
        self.assertEqual(payload_of(handler)["title"], "Study REST")

    def test_create_completed_task(self):
        router = create_router()
        handler = create_task(router, done=True)
        self.assertTrue(payload_of(handler)["done"])

    def test_create_without_title_returns_consistent_error(self):
        router = create_router()
        handler = send(router.post_response({}))
        self.assertEqual(status_code_of(handler), 400)
        error = payload_of(handler)["error"]
        self.assertEqual(error["code"], "validation_error")
        self.assertEqual(error["message"], "title is required")
        self.assertEqual(error["details"], {"field": "title"})

    def test_create_with_unknown_field_is_rejected(self):
        router = create_router()
        handler = send(router.post_response({"title": "Study", "priority": "high"}))
        self.assertEqual(status_code_of(handler), 400)
        error = payload_of(handler)["error"]
        self.assertEqual(error["message"], "unknown field: priority")
        self.assertEqual(error["details"], {"field": "priority"})

    def test_create_with_wrong_field_types_is_rejected(self):
        router = create_router()
        title_handler = send(router.post_response({"title": 42}))
        done_handler = send(router.post_response({"title": "Study", "done": "yes"}))
        self.assertEqual(status_code_of(title_handler), 400)
        self.assertEqual(payload_of(title_handler)["error"]["details"], {"field": "title"})
        self.assertEqual(status_code_of(done_handler), 400)
        self.assertEqual(payload_of(done_handler)["error"]["details"], {"field": "done"})

    def test_create_with_null_fields_is_rejected(self):
        router = create_router()
        handler = send(router.post_response({"title": None, "done": None}))
        self.assertEqual(status_code_of(handler), 400)

    def test_list_tasks_returns_pagination_envelope(self):
        router = create_router()
        create_task(router, title="First")
        create_task(router, title="Second")
        handler = send(router.get_response(RequestPath.from_raw_path("/tasks")))
        payload = payload_of(handler)
        self.assertEqual(status_code_of(handler), 200)
        self.assertEqual(len(payload["data"]), 2)
        self.assertEqual(payload["pagination"]["total"], 2)

    def test_list_tasks_applies_filter_search_sort_and_pagination(self):
        router = create_router()
        create_task(router, title="Study REST", done=True)
        create_task(router, title="study Python")
        create_task(router, title="Buy coffee")
        path = "/tasks?done=false&search=STUDY&sort=title&order=desc&limit=1&offset=0"
        handler = send(router.get_response(RequestPath.from_raw_path(path)))
        payload = payload_of(handler)
        self.assertEqual(payload["pagination"]["total"], 1)
        self.assertEqual(payload["data"][0]["title"], "study Python")

    def test_list_tasks_rejects_invalid_query_parameters(self):
        router = create_router()
        invalid_paths = [
            "/tasks?limit=0",
            "/tasks?limit=101",
            "/tasks?limit=abc",
            "/tasks?offset=-1",
            "/tasks?done=yes",
            "/tasks?sort=priority",
            "/tasks?order=sideways",
            "/tasks?search=",
            "/tasks?unknown=1",
            "/tasks?limit=1&limit=2",
        ]
        for path in invalid_paths:
            with self.subTest(path=path):
                handler = send(router.get_response(RequestPath.from_raw_path(path)))
                self.assertEqual(status_code_of(handler), 400)
                self.assertEqual(payload_of(handler)["error"]["code"], "validation_error")

    def test_get_missing_task_returns_not_found_error(self):
        router = create_router()
        handler = send(router.get_response(RequestPath.from_raw_path("/tasks/99")))
        self.assertEqual(status_code_of(handler), 404)
        self.assertEqual(payload_of(handler)["error"]["code"], "not_found")

    def test_update_task_marks_it_done(self):
        router = create_router()
        create_task(router)
        handler = send(router.put_response(TaskIdentifier(1), {"done": True}))
        self.assertEqual(status_code_of(handler), 200)
        self.assertTrue(payload_of(handler)["done"])

    def test_update_without_fields_is_rejected(self):
        router = create_router()
        create_task(router)
        handler = send(router.put_response(TaskIdentifier(1), {}))
        self.assertEqual(status_code_of(handler), 400)
        self.assertEqual(
            payload_of(handler)["error"]["message"], "at least one field is required"
        )

    def test_update_missing_task_returns_not_found_before_value_validation(self):
        router = create_router()
        handler = send(router.put_response(TaskIdentifier(99), {"title": "  "}))
        self.assertEqual(status_code_of(handler), 404)

    def test_responses_carry_security_headers(self):
        router = create_router()
        handler = send(router.get_response(RequestPath.from_raw_path("/health")))
        self.assertEqual(header_of(handler, "X-Content-Type-Options"), "nosniff")
        self.assertEqual(header_of(handler, "X-Frame-Options"), "DENY")
        self.assertEqual(header_of(handler, "Referrer-Policy"), "no-referrer")
        self.assertIn("frame-ancestors 'none'", header_of(handler, "Content-Security-Policy"))
        self.assertEqual(header_of(handler, "Cache-Control"), "no-store")

    def test_delete_task_returns_no_content(self):
        router = create_router()
        create_task(router)
        handler = send(router.delete_response(RequestPath.from_raw_path("/tasks/1")))
        self.assertEqual(status_code_of(handler), 204)
        self.assertIsNone(payload_of(handler))
        self.assertEqual(header_of(handler, "Content-Length"), "0")

    def test_delete_missing_task_returns_not_found(self):
        router = create_router()
        handler = send(router.delete_response(RequestPath.from_raw_path("/tasks/99")))
        self.assertEqual(status_code_of(handler), 404)

    def test_root_and_health_responses(self):
        router = create_router()
        root_handler = send(router.get_response(RequestPath.from_raw_path("/")))
        health_handler = send(router.get_response(RequestPath.from_raw_path("/health")))
        self.assertEqual(payload_of(root_handler)["name"], "task-api")
        self.assertEqual(payload_of(health_handler), {"status": "ok"})

    def test_unknown_route_returns_not_found(self):
        router = create_router()
        handler = send(router.get_response(RequestPath.from_raw_path("/unknown")))
        self.assertEqual(status_code_of(handler), 404)


if __name__ == "__main__":
    unittest.main()
