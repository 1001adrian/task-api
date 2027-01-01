import argparse
import contextlib
import json
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from application import (
    MISSING_FIELD,
    CreateTaskCommand,
    InvalidTaskDataError,
    ListTasksQuery,
    SynchronizedTaskApplicationService,
    TaskApplicationService,
    TaskNotFoundError,
    UpdateTaskCommand,
)
from domain import (
    CompletionStatus,
    Pagination,
    SearchText,
    TaskFilter,
    TaskIdentifier,
    TaskListQuery,
    TaskOrdering,
    is_unsafe_character,
)
from infrastructure import (
    InMemoryTaskListRepository,
    JsonFileTaskListRepository,
    RepositoryError,
)

APPLICATION_VERSION = "2.0.0"
MAXIMUM_BODY_BYTES = 65536
MAXIMUM_DRAIN_BYTES = 1048576
LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


def is_ascii_digit_text(value):
    return bool(value) and all("0" <= character <= "9" for character in value)


def sanitized_name(name):
    return "".join(
        "\ufffd" if is_unsafe_character(character) else character for character in name
    )


class RequestValidationError(ValueError):
    def __init__(self, message, details=None):
        super().__init__(message)
        self._details = details

    def details(self):
        if self._details is None:
            return None
        return dict(self._details)


class RequestBodyError(Exception):
    def __init__(self, response, body_consumed):
        super().__init__("request body could not be read")
        self._response = response
        self._body_consumed = body_consumed

    def response(self):
        return self._response

    def body_consumed(self):
        return self._body_consumed


class ResponseHeaders:
    def __init__(self, headers=None):
        self._headers = {}
        if headers is not None:
            self._headers = dict(headers)

    def with_header(self, name, value):
        headers = dict(self._headers)
        headers[name] = value
        return ResponseHeaders(headers)

    def write_to(self, handler):
        headers = self._headers
        for name, value in headers.items():
            handler.send_header(name, value)


class ResponseBody:
    def __init__(self, status_code, payload):
        self._status_code = status_code
        self._payload = payload

    def send_through(self, handler, headers, include_body):
        body = self._body_bytes()
        handler.send_response(self._status_code)
        self._write_security_headers(handler)
        self._write_content_type(handler)
        headers.write_to(handler)
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        self._write_body(handler, body, include_body)

    def _write_security_headers(self, handler):
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header("X-Frame-Options", "DENY")
        handler.send_header("Referrer-Policy", "no-referrer")
        handler.send_header(
            "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
        )
        handler.send_header("Cache-Control", "no-store")

    def _body_bytes(self):
        if self._payload is None:
            return b""
        body_text = json.dumps(self._payload, ensure_ascii=False)
        return body_text.encode("utf-8")

    def _write_content_type(self, handler):
        if self._payload is not None:
            handler.send_header("Content-Type", "application/json; charset=utf-8")

    def _write_body(self, handler, body, include_body):
        if include_body and body:
            output_stream = handler.wfile
            output_stream.write(body)


class ApiResponse:
    def __init__(self, body, headers=None):
        self._body = body
        self._headers = ResponseHeaders()
        if headers is not None:
            self._headers = headers

    @classmethod
    def ok(cls, payload):
        return cls(ResponseBody(200, payload))

    @classmethod
    def created(cls, payload, location):
        headers = ResponseHeaders({"Location": location})
        return cls(ResponseBody(201, payload), headers)

    @classmethod
    def no_content(cls, allowed_methods=None):
        headers = ResponseHeaders()
        if allowed_methods is not None:
            headers = headers.with_header("Allow", ", ".join(allowed_methods))
        return cls(ResponseBody(204, None), headers)

    @classmethod
    def error(cls, status_code, code, message, details=None):
        error_payload = {"code": code, "message": message}
        if details is not None:
            error_payload["details"] = details
        return cls(ResponseBody(status_code, {"error": error_payload}))

    def with_header(self, name, value):
        headers = self._headers
        return ApiResponse(self._body, headers.with_header(name, value))

    def send_through(self, handler, include_body=True):
        body = self._body
        body.send_through(handler, self._headers, include_body)


class ApiErrors:
    @classmethod
    def bad_request(cls, error):
        return ApiResponse.error(400, "validation_error", str(error), cls._details_of(error))

    @classmethod
    def malformed_json(cls, message):
        return ApiResponse.error(400, "malformed_json", message)

    @classmethod
    def not_found(cls):
        return ApiResponse.error(404, "not_found", "not found")

    @classmethod
    def method_not_allowed(cls, allowed_methods):
        response = ApiResponse.error(405, "method_not_allowed", "method not allowed")
        return response.with_header("Allow", ", ".join(allowed_methods))

    @classmethod
    def length_required(cls, message):
        return ApiResponse.error(411, "length_required", message)

    @classmethod
    def payload_too_large(cls):
        message = f"request body must be at most {MAXIMUM_BODY_BYTES} bytes"
        return ApiResponse.error(413, "payload_too_large", message)

    @classmethod
    def unsupported_media_type(cls):
        message = "Content-Type must be application/json"
        return ApiResponse.error(415, "unsupported_media_type", message)

    @classmethod
    def forbidden(cls):
        return ApiResponse.error(403, "forbidden", "forbidden")

    @classmethod
    def internal_error(cls):
        return ApiResponse.error(500, "internal_error", "internal server error")

    @classmethod
    def _details_of(cls, error):
        if isinstance(error, RequestValidationError):
            return error.details()
        if isinstance(error, InvalidTaskDataError):
            return {"field": error.field_name()}
        return None


class QueryParameterSet:
    def __init__(self, parameters):
        self._parameters = parameters

    def validate_names(self, allowed_parameters):
        parameters = self._parameters
        for name in sorted(parameters):
            self._validate_name(name, allowed_parameters)

    def single_value(self, name):
        parameters = self._parameters
        values = parameters.get(name)
        if values is None:
            return None
        return values[0]

    def _validate_name(self, name, allowed_parameters):
        if name not in allowed_parameters:
            safe_name = sanitized_name(name)
            message = f"unknown query parameter: {safe_name}"
            raise RequestValidationError(message, {"parameter": safe_name})
        values = self._parameters[name]
        if len(values) > 1:
            safe_name = sanitized_name(name)
            message = f"query parameter must not be repeated: {safe_name}"
            raise RequestValidationError(message, {"parameter": safe_name})


class QueryValueParser:
    def __init__(self, parameter_set):
        self._parameter_set = parameter_set

    def single_value(self, name):
        parameter_set = self._parameter_set
        return parameter_set.single_value(name)

    def choice_value(self, name, default_value, allowed_values):
        value = self.single_value(name)
        if value is None:
            return default_value
        if value not in allowed_values:
            allowed_text = ", ".join(sorted(allowed_values))
            message = f"{name} must be one of: {allowed_text}"
            raise RequestValidationError(message, {"parameter": name})
        return value

    def integer_value(self, name, default_value, minimum, maximum):
        value = self.single_value(name)
        if value is None:
            return default_value
        if not is_ascii_digit_text(value) or len(value) > 10:
            message = f"{name} must be an integer"
            raise RequestValidationError(message, {"parameter": name})
        integer_value = int(value)
        if integer_value < minimum or integer_value > maximum:
            message = f"{name} must be between {minimum} and {maximum}"
            raise RequestValidationError(message, {"parameter": name})
        return integer_value


class ListQueryParameters:
    ALLOWED_PARAMETERS = {"done", "limit", "offset", "order", "search", "sort"}

    def __init__(self, query_text):
        parameters = parse_qs(query_text, keep_blank_values=True)
        self._parameter_set = QueryParameterSet(parameters)
        self._value_parser = QueryValueParser(self._parameter_set)

    def to_list_request(self):
        parameter_set = self._parameter_set
        parameter_set.validate_names(self.ALLOWED_PARAMETERS)
        task_filter = TaskFilter(self._completion_status(), self._search_text())
        query = TaskListQuery(task_filter, self._ordering())
        return ListTasksQuery(query, self._pagination())

    def _completion_status(self):
        value_parser = self._value_parser
        value = value_parser.single_value("done")
        if value is None:
            return None
        if value == "true":
            return CompletionStatus.completed()
        if value == "false":
            return CompletionStatus.pending()
        message = "done must be true or false"
        raise RequestValidationError(message, {"parameter": "done"})

    def _search_text(self):
        value_parser = self._value_parser
        value = value_parser.single_value("search")
        if value is None:
            return None
        try:
            return SearchText(value)
        except ValueError as error:
            raise RequestValidationError(str(error), {"parameter": "search"}) from error

    def _ordering(self):
        value_parser = self._value_parser
        field_name = value_parser.choice_value("sort", "id", {"id", "title", "done"})
        direction = value_parser.choice_value("order", "asc", {"asc", "desc"})
        return TaskOrdering(field_name, direction == "desc")

    def _pagination(self):
        value_parser = self._value_parser
        limit = value_parser.integer_value("limit", 20, 1, Pagination.MAXIMUM_LIMIT)
        offset = value_parser.integer_value("offset", 0, 0, 1000000)
        return Pagination(limit, offset)


class RequestPath:
    def __init__(self, path_text, query_text):
        self._path_text = path_text
        self._query_text = query_text

    @classmethod
    def from_raw_path(cls, raw_path):
        parsed_url = urlparse(raw_path)
        decoded_path = unquote(parsed_url.path)
        normalized_path = decoded_path.rstrip("/")
        if not normalized_path:
            normalized_path = "/"
        return cls(normalized_path, parsed_url.query)

    def is_root(self):
        return self._path_text == "/"

    def is_health_check(self):
        return self._path_text == "/health"

    def is_task_collection(self):
        return self._path_text == "/tasks"

    def task_identifier(self):
        stripped_path = self._path_text.strip("/")
        segments = stripped_path.split("/")
        if len(segments) != 2:
            return None
        if segments[0] != "tasks":
            return None
        return TaskIdentifier.from_path_segment(segments[1])

    def is_known_route(self):
        if self._path_text in ("/", "/health", "/tasks"):
            return True
        return self.task_identifier() is not None

    def allowed_methods(self):
        if self.is_task_collection():
            return ("GET", "POST", "HEAD", "OPTIONS")
        if self.task_identifier() is not None:
            return ("GET", "PUT", "DELETE", "HEAD", "OPTIONS")
        return ("GET", "HEAD", "OPTIONS")

    def list_request(self):
        parameters = ListQueryParameters(self._query_text)
        return parameters.to_list_request()

class TaskPayload:
    ALLOWED_FIELDS = {"title", "done"}

    def __init__(self, payload):
        self._payload = payload

    def creation_command(self):
        self._validate_field_names()
        return CreateTaskCommand(self._field_value("title"), self._field_value("done"))

    def update_command(self):
        self._validate_field_names()
        if "title" not in self._payload and "done" not in self._payload:
            raise RequestValidationError("at least one field is required")
        return UpdateTaskCommand(self._field_value("title"), self._field_value("done"))

    def _validate_field_names(self):
        payload = self._payload
        for name in sorted(payload):
            self._validate_field_name(name)

    def _validate_field_name(self, name):
        if name not in self.ALLOWED_FIELDS:
            safe_name = sanitized_name(name)
            raise RequestValidationError(
                f"unknown field: {safe_name}", {"field": safe_name}
            )

    def _field_value(self, name):
        payload = self._payload
        return payload.get(name, MISSING_FIELD)


class TaskQueryResponses:
    def __init__(self, application_service):
        self._application_service = application_service

    def get_response(self, request_path):
        if request_path.is_root():
            return ApiResponse.ok(self._information_payload())
        if request_path.is_health_check():
            return ApiResponse.ok({"status": "ok"})
        if request_path.is_task_collection():
            return self._list_response(request_path)
        identifier = request_path.task_identifier()
        if identifier is None:
            return ApiErrors.not_found()
        return self._get_task_response(identifier)

    def _list_response(self, request_path):
        try:
            query = request_path.list_request()
        except ValueError as error:
            return ApiErrors.bad_request(error)
        application_service = self._application_service
        return ApiResponse.ok(application_service.list_tasks(query))

    def _get_task_response(self, identifier):
        try:
            application_service = self._application_service
            task = application_service.get_task(identifier)
        except TaskNotFoundError:
            return ApiErrors.not_found()
        return ApiResponse.ok(task)

    def _information_payload(self):
        return {
            "name": "task-api",
            "version": APPLICATION_VERSION,
            "tasks_url": "/tasks",
            "health_url": "/health",
        }


class TaskCommandResponses:
    def __init__(self, application_service):
        self._application_service = application_service

    def post_response(self, payload):
        try:
            command = TaskPayload(payload).creation_command()
            application_service = self._application_service
            created_task = application_service.create_task(command)
        except ValueError as error:
            return ApiErrors.bad_request(error)
        location = f"/tasks/{created_task['id']}"
        return ApiResponse.created(created_task, location)

    def put_response(self, identifier, payload):
        try:
            command = TaskPayload(payload).update_command()
            application_service = self._application_service
            updated_task = application_service.update_task(identifier, command)
        except TaskNotFoundError:
            return ApiErrors.not_found()
        except ValueError as error:
            return ApiErrors.bad_request(error)
        return ApiResponse.ok(updated_task)

    def delete_response(self, request_path):
        identifier = request_path.task_identifier()
        if identifier is None:
            return ApiErrors.not_found()
        try:
            application_service = self._application_service
            application_service.delete_task(identifier)
        except TaskNotFoundError:
            return ApiErrors.not_found()
        return ApiResponse.no_content()


class TaskRouter:
    def __init__(self, application_service):
        self._query_responses = TaskQueryResponses(application_service)
        self._command_responses = TaskCommandResponses(application_service)

    def get_response(self, request_path):
        query_responses = self._query_responses
        return query_responses.get_response(request_path)

    def post_response(self, payload):
        command_responses = self._command_responses
        return command_responses.post_response(payload)

    def put_response(self, identifier, payload):
        command_responses = self._command_responses
        return command_responses.put_response(identifier, payload)

    def delete_response(self, request_path):
        command_responses = self._command_responses
        return command_responses.delete_response(request_path)


class BodyDiscarder:
    def __init__(self, headers, input_stream):
        self._headers = headers
        self._input_stream = input_stream

    def discard(self):
        if self._headers.get("Transfer-Encoding") is not None:
            return False
        content_length = self._content_length()
        if content_length is None:
            return self._headers.get("Content-Length") is None
        if content_length == 0:
            return True
        if content_length > MAXIMUM_DRAIN_BYTES:
            return False
        input_stream = self._input_stream
        input_stream.read(content_length)
        return True

    def _content_length(self):
        headers = self._headers
        value = headers.get("Content-Length")
        if value is None:
            return None
        if not is_ascii_digit_text(value):
            return None
        normalized_value = value.lstrip("0") or "0"
        if len(normalized_value) > 10:
            return MAXIMUM_DRAIN_BYTES + 1
        return int(normalized_value)


def reject_duplicate_fields(pairs):
    payload = {}
    for name, value in pairs:
        if name in payload:
            safe_name = sanitized_name(name)
            raise RequestValidationError(
                f"duplicate field: {safe_name}", {"field": safe_name}
            )
        payload[name] = value
    return payload


class ContentTypePolicy:
    def validate(self, headers):
        content_type = headers.get("Content-Type")
        if content_type is None:
            raise RequestBodyError(ApiErrors.unsupported_media_type(), False)
        media_type_parts = content_type.split(";")
        media_type = media_type_parts[0].strip().lower()
        if media_type == "application/json":
            return None
        if media_type.endswith("+json"):
            return None
        raise RequestBodyError(ApiErrors.unsupported_media_type(), False)


class JsonBodyParser:
    def parse(self, raw_body):
        if not raw_body.strip():
            response = ApiErrors.malformed_json(
                "request body must contain a JSON object"
            )
            raise RequestBodyError(response, True)
        payload = self._decode_json(raw_body)
        if not isinstance(payload, dict):
            error = RequestValidationError("JSON object is required")
            raise RequestBodyError(ApiErrors.bad_request(error), True)
        return payload

    def _decode_json(self, raw_body):
        try:
            return json.loads(raw_body, object_pairs_hook=reject_duplicate_fields)
        except RequestValidationError as error:
            raise RequestBodyError(ApiErrors.bad_request(error), True) from error
        except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as error:
            response = ApiErrors.malformed_json("request body is not valid JSON")
            raise RequestBodyError(response, True) from error


class JsonBodyReader:
    def __init__(self, headers, input_stream):
        self._headers = headers
        self._input_stream = input_stream

    def read_payload(self):
        policy = ContentTypePolicy()
        policy.validate(self._headers)
        content_length = self._content_length()
        raw_body = self._read_body(content_length)
        parser = JsonBodyParser()
        return parser.parse(raw_body)

    def _content_length(self):
        headers = self._headers
        if headers.get("Transfer-Encoding") is not None:
            message = "chunked transfer encoding is not supported"
            raise RequestBodyError(ApiErrors.length_required(message), False)
        value = headers.get("Content-Length")
        if value is None:
            message = "Content-Length header is required"
            raise RequestBodyError(ApiErrors.length_required(message), False)
        if not is_ascii_digit_text(value):
            error = RequestValidationError("Content-Length must be a non-negative integer")
            raise RequestBodyError(ApiErrors.bad_request(error), False)
        normalized_value = value.lstrip("0") or "0"
        if len(normalized_value) > 10:
            raise RequestBodyError(ApiErrors.payload_too_large(), False)
        content_length = int(normalized_value)
        if content_length > MAXIMUM_BODY_BYTES:
            discarder = BodyDiscarder(self._headers, self._input_stream)
            body_consumed = discarder.discard()
            raise RequestBodyError(ApiErrors.payload_too_large(), body_consumed)
        return content_length

    def _read_body(self, content_length):
        input_stream = self._input_stream
        raw_body = input_stream.read(content_length)
        if len(raw_body) != content_length:
            response = ApiErrors.malformed_json("request body is incomplete")
            raise RequestBodyError(response, True)
        return raw_body


class TaskRequestHandler(BaseHTTPRequestHandler):
    task_router = None
    protocol_version = "HTTP/1.1"
    server_version = "TaskApi/2.0"
    sys_version = ""
    timeout = 30

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_DELETE(self):
        self._handle("DELETE")

    def do_PATCH(self):
        self._handle("PATCH")

    def do_HEAD(self):
        self._handle("HEAD")

    def do_OPTIONS(self):
        self._handle("OPTIONS")

    def do_TRACE(self):
        self._handle("TRACE")

    def log_message(self, format_text, *arguments):
        pass

    def send_error(self, code, message=None, explain=None):
        if getattr(self, "_response_started", False):
            return None
        self.close_connection = True
        error_message = message or "request could not be processed"
        response = ApiResponse.error(code, "http_error", error_message)
        response = response.with_header("Connection", "close")
        self._respond_safely(response)

    def _handle(self, method_name):
        self._response_started = False
        try:
            self._dispatch(method_name)
        except RequestBodyError as error:
            self._respond_body_error(error)
        except (TimeoutError, ConnectionError):
            self.close_connection = True
        except Exception:
            traceback.print_exc(file=sys.stderr)
            self._respond_internal_error()

    def _dispatch(self, method_name):
        framing_error = self._framing_error()
        if framing_error is not None:
            return self._respond_closing(framing_error)
        if not self._host_is_allowed():
            return self._respond_after_discarding(ApiErrors.forbidden())
        request_path = RequestPath.from_raw_path(self.path)
        if not request_path.is_known_route():
            return self._respond_after_discarding(ApiErrors.not_found())
        allowed_methods = request_path.allowed_methods()
        if method_name == "OPTIONS":
            response = ApiResponse.no_content(allowed_methods)
            return self._respond_after_discarding(response)
        if method_name not in allowed_methods:
            response = ApiErrors.method_not_allowed(allowed_methods)
            return self._respond_after_discarding(response)
        return self._dispatch_allowed(method_name, request_path)

    def _framing_error(self):
        content_lengths = self.headers.get_all("Content-Length", [])
        if len(content_lengths) > 1:
            error = RequestValidationError("duplicate Content-Length header")
            return ApiErrors.bad_request(error)
        if content_lengths and not is_ascii_digit_text(content_lengths[0]):
            error = RequestValidationError(
                "Content-Length must be a non-negative integer"
            )
            return ApiErrors.bad_request(error)
        return None

    def _host_is_allowed(self):
        bound_host = self.server.server_address[0]
        if bound_host not in LOOPBACK_HOSTS:
            return True
        host_header = self.headers.get("Host")
        if host_header is None:
            return True
        hostname = host_header.strip().lower()
        if hostname.startswith("["):
            hostname = hostname[1:].split("]", 1)[0]
            return hostname in LOOPBACK_HOSTS
        hostname = hostname.split(":", 1)[0].rstrip(".")
        return hostname in LOOPBACK_HOSTS

    def _respond_closing(self, response):
        self.close_connection = True
        return self._respond(response.with_header("Connection", "close"))

    def _dispatch_allowed(self, method_name, request_path):
        task_router = self.task_router
        if method_name == "POST":
            payload = self._read_payload()
            return self._respond(task_router.post_response(payload))
        if method_name == "PUT":
            payload = self._read_payload()
            identifier = request_path.task_identifier()
            return self._respond(task_router.put_response(identifier, payload))
        if method_name == "DELETE":
            return self._respond_after_discarding(task_router.delete_response(request_path))
        response = task_router.get_response(request_path)
        return self._respond(response, include_body=method_name == "GET")

    def _read_payload(self):
        body_reader = JsonBodyReader(self.headers, self.rfile)
        return body_reader.read_payload()

    def _respond_body_error(self, error):
        response = error.response()
        if error.body_consumed():
            return self._respond(response)
        return self._respond_after_discarding(response)

    def _respond_after_discarding(self, response):
        discarder = BodyDiscarder(self.headers, self.rfile)
        body_discarded = discarder.discard()
        if not body_discarded:
            self.close_connection = True
            response = response.with_header("Connection", "close")
        return self._respond(response)

    def _respond_internal_error(self):
        if self._response_started:
            return None
        self._respond_safely(ApiErrors.internal_error())

    def _respond_safely(self, response):
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            self._respond(response)

    def _respond(self, response, include_body=True):
        self._response_started = True
        response.send_through(self, include_body=include_body)


def create_handler_class(task_router):
    handler_attributes = {"task_router": task_router}
    return type("ConfiguredTaskRequestHandler", (TaskRequestHandler,), handler_attributes)


def create_server(host, port, application_service):
    task_router = TaskRouter(application_service)
    handler_class = create_handler_class(task_router)
    server = ThreadingHTTPServer((host, port), handler_class)
    server.daemon_threads = True
    return server


def build_application_service(data_file):
    if data_file is None:
        repository = InMemoryTaskListRepository()
        return SynchronizedTaskApplicationService(TaskApplicationService(repository))
    repository = JsonFileTaskListRepository(data_file)
    return SynchronizedTaskApplicationService(TaskApplicationService(repository))


def parse_arguments(argv):
    parser = argparse.ArgumentParser(description="Task Manager REST API")
    parser.add_argument("--host", default="127.0.0.1", help="interface to bind")
    parser.add_argument("--port", type=int, default=8000, help="port to listen on")
    parser.add_argument(
        "--data-file",
        default=None,
        help="JSON file for persistence, or set TASK_API_DATA_FILE",
    )
    return parser.parse_args(argv)


def data_file_from(arguments):
    if arguments.data_file:
        return arguments.data_file
    environment = os.environ
    data_file = environment.get("TASK_API_DATA_FILE")
    if data_file:
        return data_file
    return None


def main(argv=None):
    arguments = parse_arguments(argv)
    try:
        application_service = build_application_service(data_file_from(arguments))
        server = create_server(arguments.host, arguments.port, application_service)
    except (RepositoryError, OSError, ValueError, OverflowError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    server_address = server.server_address
    print(f"Serving on http://{arguments.host}:{server_address[1]}/tasks")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
