import http.client
import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path

from app import build_application_service, create_server

JSON_HEADERS = {"Content-Type": "application/json"}


class RunningServer:
    def __init__(self, data_file=None):
        application_service = build_application_service(data_file)
        self.server = create_server("127.0.0.1", 0, application_service)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, exception_type, exception, traceback):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        return False

    def request(self, method, path, payload=None, headers=None, raw_body=None):
        body = raw_body
        request_headers = dict(headers or {})
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            response_body = response.read()
            response_headers = {
                name.lower(): value for name, value in response.getheaders()
            }
            parsed_payload = None
            if response_body:
                parsed_payload = json.loads(response_body)
            return response.status, response_headers, parsed_payload
        finally:
            connection.close()

    def raw_request(self, request_bytes):
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as connection:
            connection.sendall(request_bytes)
            received = b""
            while b"\r\n\r\n" not in received:
                chunk = connection.recv(4096)
                if not chunk:
                    break
                received += chunk
            header_text, _, body = received.partition(b"\r\n\r\n")
            content_length = self._content_length_of(header_text)
            while len(body) < content_length:
                chunk = connection.recv(4096)
                if not chunk:
                    break
                body += chunk
        status = int(header_text.split(b" ")[1])
        if not body:
            return status, None
        return status, json.loads(body)

    def _content_length_of(self, header_text):
        for line in header_text.split(b"\r\n")[1:]:
            name, _, value = line.partition(b":")
            if name.strip().lower() == b"content-length":
                return int(value.strip())
        return 0


class TestHttpIntegration(unittest.TestCase):
    def setUp(self):
        self.running_server = RunningServer()
        self.running_server.__enter__()
        self.addCleanup(self.running_server.__exit__, None, None, None)

    def create_task(self, title="Study REST", done=None):
        payload = {"title": title}
        if done is not None:
            payload["done"] = done
        status, headers, created = self.running_server.request(
            "POST", "/tasks", payload=payload
        )
        self.assertEqual(status, 201)
        return headers, created

    def test_root_and_health_endpoints(self):
        status, _, payload = self.running_server.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(payload["tasks_url"], "/tasks")
        status, _, payload = self.running_server.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"status": "ok"})

    def test_full_crud_flow(self):
        headers, created = self.create_task()
        self.assertEqual(headers["location"], "/tasks/1")
        self.assertEqual(headers["content-type"], "application/json; charset=utf-8")

        status, _, fetched = self.running_server.request("GET", "/tasks/1")
        self.assertEqual(status, 200)
        self.assertEqual(fetched, created)

        status, _, updated = self.running_server.request(
            "PUT", "/tasks/1", payload={"title": "Study HTTP", "done": True}
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated, {"id": 1, "title": "Study HTTP", "done": True})

        status, _, payload = self.running_server.request("DELETE", "/tasks/1")
        self.assertEqual(status, 204)
        self.assertIsNone(payload)

        status, _, payload = self.running_server.request("GET", "/tasks/1")
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"]["code"], "not_found")

    def test_list_pagination_filters_search_and_sorting(self):
        self.create_task("Study REST", done=True)
        self.create_task("study Python")
        self.create_task("Buy coffee")
        self.create_task("Review REST notes")

        status, _, payload = self.running_server.request(
            "GET", "/tasks?limit=2&offset=1&sort=id&order=desc"
        )
        self.assertEqual(status, 200)
        self.assertEqual([task["id"] for task in payload["data"]], [3, 2])
        self.assertEqual(payload["pagination"]["total"], 4)
        self.assertEqual(payload["pagination"]["returned"], 2)

        status, _, payload = self.running_server.request(
            "GET", "/tasks?done=false&search=rest"
        )
        self.assertEqual(status, 200)
        self.assertEqual([task["title"] for task in payload["data"]],
                         ["Review REST notes"])

        status, _, payload = self.running_server.request("GET", "/tasks?limit=0")
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["details"], {"parameter": "limit"})

    def test_payload_validation_errors(self):
        cases = [
            ({}, "title"),
            ({"title": "   "}, "title"),
            ({"title": 42}, "title"),
            ({"title": "a" * 201}, "title"),
            ({"title": "Study", "done": "yes"}, "done"),
            ({"title": "Study", "priority": "high"}, "priority"),
        ]
        for payload, field_name in cases:
            with self.subTest(payload=payload):
                status, _, response = self.running_server.request(
                    "POST", "/tasks", payload=payload
                )
                self.assertEqual(status, 400)
                self.assertEqual(response["error"]["code"], "validation_error")
                self.assertEqual(response["error"]["details"], {"field": field_name})

    def test_malformed_and_non_object_json(self):
        status, _, payload = self.running_server.request(
            "POST", "/tasks", raw_body=b"{not json", headers=JSON_HEADERS
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "malformed_json")

        status, _, payload = self.running_server.request(
            "POST", "/tasks", raw_body=b"[1, 2]", headers=JSON_HEADERS
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["message"], "JSON object is required")

        status, _, payload = self.running_server.request(
            "POST", "/tasks", raw_body=b"", headers=JSON_HEADERS
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "malformed_json")

    def test_duplicate_json_fields_are_rejected(self):
        raw_body = b'{"title": "First", "title": "Second"}'
        status, _, payload = self.running_server.request(
            "POST", "/tasks", raw_body=raw_body, headers=JSON_HEADERS
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["message"], "duplicate field: title")

    def test_unsupported_media_type_and_charset_parameter(self):
        status, _, payload = self.running_server.request(
            "POST",
            "/tasks",
            raw_body=b'{"title": "Study"}',
            headers={"Content-Type": "text/plain"},
        )
        self.assertEqual(status, 415)
        self.assertEqual(payload["error"]["code"], "unsupported_media_type")

        status, _, _ = self.running_server.request(
            "POST",
            "/tasks",
            raw_body=b'{"title": "Study"}',
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        self.assertEqual(status, 201)

    def test_oversized_body_returns_payload_too_large(self):
        raw_body = json.dumps({"title": "a" * 70000}).encode("utf-8")
        status, _, payload = self.running_server.request(
            "POST", "/tasks", raw_body=raw_body, headers=JSON_HEADERS
        )
        self.assertEqual(status, 413)
        self.assertEqual(payload["error"]["code"], "payload_too_large")

    def test_unknown_route_and_unsupported_methods(self):
        status, _, payload = self.running_server.request("GET", "/unknown")
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"]["code"], "not_found")

        self.create_task()
        status, headers, payload = self.running_server.request("PATCH", "/tasks/1")
        self.assertEqual(status, 405)
        self.assertEqual(payload["error"]["code"], "method_not_allowed")
        self.assertIn("PUT", headers["allow"])

        status, headers, _ = self.running_server.request(
            "POST", "/tasks/1", payload={"title": "Nope"}
        )
        self.assertEqual(status, 405)
        self.assertNotIn("POST", headers["allow"])

        status, _, _ = self.running_server.request("PUT", "/tasks", payload={})
        self.assertEqual(status, 405)

    def test_options_and_head_requests(self):
        self.create_task()
        status, headers, payload = self.running_server.request("OPTIONS", "/tasks")
        self.assertEqual(status, 204)
        self.assertIsNone(payload)
        self.assertIn("POST", headers["allow"])

        status, headers, payload = self.running_server.request("HEAD", "/tasks")
        self.assertEqual(status, 200)
        self.assertIsNone(payload)
        self.assertGreater(int(headers["content-length"]), 0)

    def test_invalid_content_length_header(self):
        request = (
            b"POST /tasks HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: abc\r\n"
            b"Connection: close\r\n"
            b"\r\n"
            b"{}"
        )
        status, payload = self.running_server.raw_request(request)
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "validation_error")

    def test_chunked_transfer_encoding_is_rejected(self):
        request = (
            b"POST /tasks HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Type: application/json\r\n"
            b"Transfer-Encoding: chunked\r\n"
            b"\r\n"
            b"2\r\n{}\r\n0\r\n\r\n"
        )
        status, payload = self.running_server.raw_request(request)
        self.assertEqual(status, 411)
        self.assertEqual(payload["error"]["code"], "length_required")

    def test_surrogate_title_is_rejected_and_list_stays_readable(self):
        body = b'{"title": "bad\\ud800x"}'
        status, _, payload = self.running_server.request(
            "POST", "/tasks", raw_body=body, headers=JSON_HEADERS
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "validation_error")
        status, _, payload = self.running_server.request("GET", "/tasks")
        self.assertEqual(status, 200)
        self.assertEqual(payload["pagination"]["total"], 0)

    def test_unknown_field_with_surrogate_gets_a_response(self):
        body = b'{"\\ud800": 1, "title": "ok"}'
        status, _, payload = self.running_server.request(
            "POST", "/tasks", raw_body=body, headers=JSON_HEADERS
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "validation_error")

    def test_deeply_nested_json_is_malformed_not_internal_error(self):
        body = b'{"title": ' + b"[" * 20000 + b"]" * 20000 + b"}"
        status, _, payload = self.running_server.request(
            "POST", "/tasks", raw_body=body, headers=JSON_HEADERS
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "malformed_json")

    def test_non_ascii_digits_are_not_numbers(self):
        status, _, _ = self.running_server.request("GET", "/tasks/%C2%B2")
        self.assertEqual(status, 404)
        status, _, payload = self.running_server.request(
            "GET", "/tasks?limit=%C2%B2"
        )
        self.assertEqual(status, 400)
        self.assertIn("limit must be an integer", payload["error"]["message"])

    def test_duplicate_content_length_is_rejected_and_connection_closed(self):
        payload = b'{"title": "ok"}'
        request = (
            b"POST /tasks HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: " + str(len(payload)).encode() + b"\r\n"
            b"Content-Length: 999\r\n"
            b"\r\n" + payload
            + b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n"
        )
        status, body = self.running_server.raw_request(request)
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "validation_error")
        status, _, listing = self.running_server.request("GET", "/tasks")
        self.assertEqual(status, 200)
        self.assertEqual(listing["pagination"]["total"], 0)

    def test_foreign_host_header_is_forbidden_on_loopback(self):
        status, _, payload = self.running_server.request(
            "GET", "/tasks", headers={"Host": "attacker.example"}
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "forbidden")
        status, _, _ = self.running_server.request(
            "GET", "/tasks", headers={"Host": "localhost"}
        )
        self.assertEqual(status, 200)

    def test_oversized_content_length_digits_do_not_crash(self):
        request = (
            b"POST /tasks HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: " + b"9" * 5000 + b"\r\n"
            b"Connection: close\r\n"
            b"\r\n{}"
        )
        status, payload = self.running_server.raw_request(request)
        self.assertEqual(status, 413)
        self.assertEqual(payload["error"]["code"], "payload_too_large")

    def test_concurrent_creates_assign_unique_identifiers(self):
        identifiers = []
        errors = []

        def create_one(number):
            try:
                status, _, created = self.running_server.request(
                    "POST", "/tasks", payload={"title": f"Task {number}"}
                )
                identifier = None
                if status == 201:
                    identifier = created["id"]
                identifiers.append(identifier)
            except Exception as error:
                errors.append(error)

        threads = [threading.Thread(target=create_one, args=(number,))
                   for number in range(10)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)
        self.assertEqual(errors, [])
        self.assertEqual(sorted(identifiers), list(range(1, 11)))


class TestPersistenceIntegration(unittest.TestCase):
    def test_tasks_survive_restart_and_identifiers_are_not_reused(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_file = str(Path(temporary_directory) / "tasks.json")
            with RunningServer(data_file) as server:
                status, _, created = server.request(
                    "POST", "/tasks", payload={"title": "Persisted"}
                )
                self.assertEqual(status, 201)
                self.assertEqual(created["id"], 1)
                status, _, _ = server.request("DELETE", "/tasks/1")
                self.assertEqual(status, 204)
                server.request("POST", "/tasks", payload={"title": "Kept"})

            with RunningServer(data_file) as server:
                status, _, payload = server.request("GET", "/tasks")
                self.assertEqual(status, 200)
                self.assertEqual(payload["pagination"]["total"], 1)
                self.assertEqual(payload["data"][0]["title"], "Kept")
                status, _, created = server.request(
                    "POST", "/tasks", payload={"title": "After restart"}
                )
                self.assertEqual(status, 201)
                self.assertEqual(created["id"], 3)

    def test_in_memory_servers_do_not_share_state(self):
        with RunningServer() as first_server:
            first_server.request("POST", "/tasks", payload={"title": "Only here"})
            with RunningServer() as second_server:
                status, _, payload = second_server.request("GET", "/tasks")
                self.assertEqual(status, 200)
                self.assertEqual(payload["pagination"]["total"], 0)


if __name__ == "__main__":
    unittest.main()
