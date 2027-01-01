<div align="center">

# 📋 Task API

### A REST API built like it matters — correct HTTP, a real domain model, zero dependencies.

[![CI](https://github.com/1001adrian/task-api/actions/workflows/ci.yml/badge.svg)](https://github.com/1001adrian/task-api/actions/workflows/ci.yml) ![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white) ![106 tests](https://img.shields.io/badge/tests-106%20passing-brightgreen) ![Zero dependencies](https://img.shields.io/badge/dependencies-none%20(stdlib%20only)-blue) ![DDD + Object Calisthenics](https://img.shields.io/badge/design-DDD%20%2B%20Object%20Calisthenics-purple)

</div>

Most "todo list APIs" are a dict and a prayer. This one is a small system
engineered end to end: **proper status codes, a consistent error body,
pagination, filtering, search and sorting** on the outside; a **Domain-Driven
Design** core — aggregate root, value objects, repository port, application
service — on the inside; and **106 tests** (unit, HTTP adapter and real-server
integration) standing guard over all of it. The entire thing runs on the
Python standard library: no framework, no installs, nothing between you and
the design.

**✨ Highlights**

- 🌐 **HTTP done right** — `201` + `Location` on create, `204` on delete,
  `HEAD`/`OPTIONS`, validated payloads, duplicate JSON fields rejected
- 🧱 **DDD in layers** — domain, application and infrastructure kept apart,
  with Object Calisthenics shaping every class
- 💾 **Optional persistence** — in-memory by default, atomic JSON file writes
  when you ask for them; a corrupt file stops startup instead of losing data
- ✅ **106 tests, CI on every push** — including integration tests against a
  real server on an ephemeral port

## 🏗️ Architecture

```mermaid
flowchart TD
    Client["HTTP client"] --> Adapter["Interface — app.py<br/>TaskRouter · TaskRequestHandler"]
    Adapter --> App["Application — application.py<br/>TaskApplicationService · commands & queries"]
    App --> Domain["Domain — domain.py<br/>TaskList aggregate · Task · value objects"]
    App --> Port["Port — TaskListRepository"]
    Port --> Infra["Infrastructure — infrastructure.py<br/>in-memory · atomic JSON file"]
```

Dependencies point inward: the domain knows nothing about HTTP or files, and
persistence is swappable behind the repository port.

## ⚡ Try it in 30 seconds

```bash
python3 app.py
curl -X POST http://127.0.0.1:8000/tasks -H 'Content-Type: application/json' -d '{"title": "Study REST"}'
curl http://127.0.0.1:8000/tasks
python3 -m unittest discover -v
```

> **📌 About this project — proudly, and honestly.** Built in **December
> 2026** as a teaching/study project and portfolio piece, drawing on subjects
> I teach (web programming, REST APIs, relational databases, C# for
> beginners). It is not production software, has no clients, and was not
> developed over months — every evolution below happened in that same month,
> as study exercises. The point is the engineering on display: read the code
> and judge the design, the tests and the trade-offs for yourself.

---

## What it demonstrates

- A REST API with correct HTTP status codes, a consistent error body,
  pagination, filtering, searching and sorting, using only the Python
  standard library (`http.server`, no installs needed)
- **Domain-Driven Design**: one bounded context, a documented ubiquitous
  language, entities, value objects, an aggregate root protecting its
  invariants, a repository interface separating domain from persistence, and
  an application service orchestrating the use cases
- **Object Calisthenics**: Jeff Bay's nine design rules, merged with DDD
  (see where they reinforce each other and where a rule was relaxed, below)
- Optional persistence to a JSON file with atomic writes; in-memory by default
- 106 tests: domain, application and infrastructure unit tests, HTTP adapter
  tests, and integration tests that run a real server on an ephemeral port

## Bounded context and ubiquitous language

The whole project is a single bounded context, **Task Management**: keeping a
personal list of tasks, each with a title and a completion status. There are
no users, projects, deadlines or sharing, so no other context (identity,
notifications, billing) exists here; if one appeared, it would be a separate
context with its own model instead of growing this one.

The code, the API and this README use the same words for the same concepts:

| Term | Meaning |
| --- | --- |
| **Task** | One item on the list. An *entity*: it has identity (`TaskIdentifier`) and a life cycle (created, renamed, completed, removed). |
| **TaskList** | The *aggregate root*: the whole list of tasks plus the identifier sequence. Every change goes through it. |
| **TaskTitle** | *Value object*: the task's title text, validated once (non-blank, at most 200 characters, no control characters). |
| **CompletionStatus** | *Value object*: whether a task is pending or completed. Only a real boolean can create one. |
| **TaskIdentifier** | *Value object*: the positive integer identity of a task, assigned by the aggregate and never reused. |
| **TaskDetails** | *Value object*: a task's title and completion status together, replaced as a whole when the task changes. |
| **TaskChanges** | The requested change to a task (new title and/or new completion status), applied by telling the task to change itself. |
| **TaskFilter / SearchText / TaskOrdering / Pagination** | Query *specifications* describing which tasks to select, in which order, and which page to return. |
| **TaskPage** | One page of selected tasks plus its pagination metadata. |
| **CreateTaskCommand / UpdateTaskCommand / ListTasksQuery** | Application-layer messages naming each use case, carrying raw input that is validated into value objects. |
| **TaskApplicationService** | The application service: one method per use case, owning the load → change → save transaction boundary. |
| **TaskListRepository** | The repository interface the domain depends on. Implementations (in-memory, JSON file) live in infrastructure. |
| **Snapshot** | The plain-dictionary representation of a `TaskList` used only at the persistence boundary. |

## How DDD is applied

- **Entities vs. value objects.** `Task` is the only entity: two tasks with
  the same identifier are the same task even if their details differ, and it
  changes over time (`rename`, `change_completion_status`). `TaskTitle`,
  `CompletionStatus`, `TaskIdentifier`, `TaskDetails`, `SearchText` and
  `Pagination` are immutable value objects, equal by value, validating
  themselves in their constructors so an invalid one cannot exist.
- **Aggregate with a root.** `TaskList` is the aggregate root and the only
  entry point: it owns the first-class `TaskCollection` and the
  `IdentifierSequence`, assigns identifiers, and protects the invariants —
  identifiers are unique, never reused after removal, and the sequence is
  always ahead of every existing identifier, including when a list is
  reconstituted from storage (`TaskList.reconstitute` re-checks them).
  Nothing outside the aggregate reaches the collection directly.
- **Tell, don't ask.** Callers tell objects what to do instead of pulling
  data out and deciding for them: `task.rename(title)`,
  `changes.apply_to(task)`, `task_list.add_task(...)`,
  `page.write_to(payload)`, `task_list.write_to(snapshot)`. There are no
  getters or setters; the only data that leaves the domain is a plain
  dictionary at the boundary (HTTP response or snapshot).
- **Repository separating domain from persistence.** The domain declares
  `TaskListRepository` with `load()`/`save(task_list)`. Infrastructure
  provides `InMemoryTaskListRepository` (the default) and
  `JsonFileTaskListRepository` (atomic file writes: temporary file, fsync,
  `os.replace`). The domain never sees JSON, files or HTTP; the snapshot
  schema is validated in infrastructure, while domain invariants are
  re-checked by the aggregate itself on reconstitution.
- **Application service.** `TaskApplicationService` implements the use
  cases (create, list, get, update, delete) and the transaction boundary:
  load the aggregate, tell it to change, save it. If saving fails, the
  stored state is untouched because each use case works on a freshly loaded
  aggregate. A `SynchronizedTaskApplicationService` decorator serializes use
  cases with a lock for the threaded HTTP server. Updating a missing task
  fails with `TaskNotFoundError` before the new values are validated.
- **Domain service and specifications.** Selecting a page (filter + search +
  ordering + pagination) is not a property of a single task, so it lives in
  the stateless domain service `TaskSelection`, driven by the specification
  objects `TaskListQuery`, `TaskFilter`, `TaskOrdering` and `Pagination`.
- **Deliberately not used:** domain events, factories beyond
  `TaskList.reconstitute`, and multiple aggregates. With one aggregate and
  no side effects to publish, they would be ceremony without a problem to
  solve; saying so is part of applying DDD honestly at this scale.

Layers and dependency direction (dependencies point inward only):

```text
app.py             HTTP adapter: routing, JSON/query parsing, responses, CLI
application.py     use cases: commands, queries, TaskApplicationService
domain.py          TaskList aggregate, Task entity, value objects, repository
                   interface, TaskSelection domain service
infrastructure.py  repository implementations, snapshot mapping and validation
```

## Object Calisthenics, merged with DDD

The nine rules and where they show up:

1. **One level of indentation per method** — guard clauses and small
   extracted methods instead of nested blocks.
2. **Never use `else`** — early returns everywhere, including the tests.
3. **Wrap primitives and strings** — the value objects above; `RequestPath`,
   `TaskPayload` and `QueryParameterSet` wrap raw HTTP input the same way.
4. **First-class collections** — `TaskCollection` owns the tasks;
   `ResponseHeaders` owns the response headers. No bare list of tasks
   circulates.
5. **One dot per line** (Law of Demeter) — chained calls split into named
   intermediate variables.
6. **Don't abbreviate** — names say what things are (`identifier`,
   `completion_status`, `parameter_set`).
7. **Small entities** — classes are kept small and single-purpose; the HTTP
   layer alone is split into router, query/command responses, payload,
   query-parameter parsing, body reader/parser and response classes.
8. **At most two instance variables per class** — this is where Calisthenics
   and DDD reinforce each other: the aggregate root holds exactly the
   collection and the identifier sequence; the `Task` entity holds its
   identifier and its `TaskDetails`; commands hold the two raw fields.
9. **No getters/setters** — tell, don't ask, as described above.

Where a rule was relaxed, and why:

- **`TaskList` (aggregate root) is longer than 50 lines.** DDD asks the root
  to be the single guardian of the aggregate's invariants and behavior
  (add/find/change/remove/select/snapshot/reconstitute). Splitting it just
  to hit a line count would scatter those invariants; rule 7 yields to the
  aggregate boundary here. The same applies, to a lesser degree, to the
  `Task` entity.
- **`TaskRequestHandler` exceeds the size limit and owns framework state.**
  It inherits from the standard library's `BaseHTTPRequestHandler`, which
  mandates the `do_GET`/`do_POST`/... method names and owns the instance
  variables. The handler itself only dispatches; all decisions live in the
  small classes behind it.
- **Plain dictionaries at the boundaries.** JSON request/response bodies and
  the persistence snapshot are dictionaries, filled by domain objects via
  `write_to`. Inside the domain and application layers there are no dicts
  of tasks.
- **The repository interface uses `abc.ABC`**, and exception types carry
  their message through `Exception.args` — framework mechanics, kept at the
  edges.
- **Primitive return values where the contract is primitive**: `bool` for
  removal, `int(identifier)` in messages, and dictionary DTOs returned by
  the application service to the HTTP adapter.
- **Composition-root concerns** (`argparse`, environment variable, the lock
  in the synchronized decorator) live in `app.py`/`application.py`, outside
  the domain.

## How to run

```bash
python3 app.py                              # in-memory, http://127.0.0.1:8000
python3 app.py --port 9000                  # custom port
python3 app.py --data-file data/tasks.json  # persist to a JSON file
TASK_API_DATA_FILE=data/tasks.json python3 app.py
python3 -m unittest -v                      # run all tests
```

Without `--data-file` (or the environment variable) tasks live only in
memory and disappear on restart. With a data file, parent directories are
created, the file is validated on startup (a corrupt or invalid file stops
the server with a clear error instead of silently discarding data), and
every change is written atomically. Identifiers keep increasing across
restarts, even after deletions.

## API reference

| Method and path | Description | Success |
| --- | --- | --- |
| `GET /` | API information | `200` |
| `GET /health` | Health check | `200` |
| `GET /tasks` | List tasks (paginated envelope) | `200` |
| `POST /tasks` | Create a task | `201` + `Location` |
| `GET /tasks/{id}` | Get one task | `200` |
| `PUT /tasks/{id}` | Update title and/or completion | `200` |
| `DELETE /tasks/{id}` | Delete a task | `204` |
| `HEAD` / `OPTIONS` | Headers only / allowed methods | `200` / `204` |

A task is `{"id": 1, "title": "Study REST", "done": false}`. Create accepts
`title` (required) and `done` (optional); update accepts either field but
at least one. Unknown fields, wrong types (for example `"done": "yes"` or
`"title": 42`), blank or over-200-character titles and duplicate JSON fields
are rejected with `400`.

### Listing: pagination, filters, search, sorting

`GET /tasks` returns an envelope and accepts these query parameters
(unknown or repeated parameters are rejected with `400`):

| Parameter | Values | Default |
| --- | --- | --- |
| `limit` | integer 1–100 | `20` |
| `offset` | integer ≥ 0 | `0` |
| `done` | `true` or `false` | all tasks |
| `search` | case-insensitive substring of the title | none |
| `sort` | `id`, `title` or `done` | `id` |
| `order` | `asc` or `desc` | `asc` |

```json
{
  "data": [{"id": 2, "title": "study Python", "done": false}],
  "pagination": {"limit": 20, "offset": 0, "total": 1, "returned": 1}
}
```

### Errors

Every error has the same shape, with `details` when a specific field or
parameter is at fault:

```json
{
  "error": {
    "code": "validation_error",
    "message": "title is required",
    "details": {"field": "title"}
  }
}
```

| Status | Code | When |
| --- | --- | --- |
| `400` | `validation_error` | invalid field, value or query parameter |
| `400` | `malformed_json` | body is empty, incomplete or not valid JSON |
| `403` | `forbidden` | non-loopback `Host` header while bound to loopback |
| `404` | `not_found` | unknown route or missing task |
| `405` | `method_not_allowed` | known route, wrong method (`Allow` header included) |
| `411` | `length_required` | missing `Content-Length` or chunked encoding |
| `413` | `payload_too_large` | body over 64 KiB |
| `415` | `unsupported_media_type` | `Content-Type` is not `application/json` |
| `500` | `internal_error` | unexpected failure (details stay in the server log) |

### Examples

```bash
curl http://127.0.0.1:8000/health

curl -X POST http://127.0.0.1:8000/tasks \
  -H "Content-Type: application/json" \
  -d '{"title": "Study REST"}'

curl "http://127.0.0.1:8000/tasks?done=false&search=study&sort=title&limit=10"

curl http://127.0.0.1:8000/tasks/1

curl -X PUT http://127.0.0.1:8000/tasks/1 \
  -H "Content-Type: application/json" \
  -d '{"done": true}'

curl -X DELETE http://127.0.0.1:8000/tasks/1
```

## Evolution (all in December 2026)

1. **Initial version** — CRUD endpoints with an in-memory store, split into
   an HTTP layer and a task store, with unit tests.
2. **Object Calisthenics refactor** — the same behavior, restructured around
   the nine rules: value objects, first-class collection, tell-don't-ask.
3. **Robustness + DDD evolution** — this version: explicit bounded context
   and ubiquitous language, aggregate root with protected invariants,
   repository interface with in-memory and atomic JSON-file implementations,
   application service with commands/queries, pagination/filtering/search/
   sorting, strict payload and query validation, consistent error body,
   correct status codes (`201` + `Location`, `204`, `405` + `Allow`, `411`,
   `413`, `415`), and integration tests over real HTTP. Breaking changes in
   this step: the list endpoint returns a pagination envelope instead of a
   bare array, errors use the `{code, message, details}` shape, `DELETE`
   returns `204` with no body, and unknown fields/parameters are rejected.

## Limitations

- Teaching project: no authentication, authorization, TLS or rate limiting.
  While bound to loopback (the default), requests with a non-loopback `Host`
  header are rejected (`403`) as a DNS-rebinding guard; binding another
  interface with `--host` removes that guard, so only do it on trusted networks.
- Single process. The JSON repository loads and saves the whole aggregate
  per use case, which is fine at this scale and wrong for large data or
  multiple server instances sharing one file.
- Request bodies are capped at 64 KiB and chunked transfer encoding is not
  supported (`411`); identifiers are sequential integers.
- No `Accept` content negotiation: responses are always JSON.
