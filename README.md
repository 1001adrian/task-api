# Task Manager REST API
> **About this project:** This is a teaching/study project created in December 2026
> as portfolio material. It is based on topics commonly taught in Brazilian
> programming courses and on subjects I teach (web programming, REST APIs,
> relational databases and C# for beginners). It is not production software,
> has no clients, and was not developed over months.

## What it demonstrates
- REST endpoints (GET/POST/PUT/DELETE) with JSON, status codes and validation
- Separation between HTTP layer (`app.py`) and business logic (`tasks.py`)
- Unit tests with Python's `unittest` (standard library only)
- Object Calisthenics design rules (see below)

## How to run
```bash
python3 app.py            # serves on http://localhost:8000
python3 -m unittest -v    # run tests
```

## Object Calisthenics refactor (December 2026)
In December 2026 the code was refactored to follow Jeff Bay's nine
Object Calisthenics rules, keeping the HTTP behavior unchanged
(same endpoints, JSON shape, status codes and error messages):

1. **One level of indentation per method** — guard clauses and small
   extracted methods instead of nested blocks.
2. **Never use `else`** — early returns everywhere.
3. **Wrap primitives and strings** — `TaskTitle`, `TaskIdentifier` and
   `CompletionStatus` value objects validate and carry the data that used
   to be raw `str`/`int`/`bool`; `RequestPath` and `TaskPayload` wrap the
   raw path and JSON payload.
4. **First-class collections** — `TaskCollection` owns the list of stored
   tasks; no bare list/dict of tasks circulates in the code.
5. **One dot per line** (Law of Demeter) — chained calls were split into
   named intermediate variables.
6. **Don't abbreviate** — `tid`, `t` and `e` became `identifier`,
   `stored_task` and `error`.
7. **Small entities** — every class is under 50 lines; the HTTP layer was
   split into `TaskRouter`, `TaskQueries`, `TaskCommands`, `ApiResponse`
   and `JsonBodyReader` instead of one handler doing everything.
8. **At most two instance variables per class** — a task's identity and
   content are separate objects (`StoredTask` holds a `TaskIdentifier`
   and a `Task`; `Task` holds a `TaskTitle` and a `CompletionStatus`).
9. **No getters/setters** (tell, don't ask) — objects write themselves
   into the JSON payload (`write_to`), apply changes to themselves
   (`TaskChanges.apply_to`) and send themselves (`ApiResponse.send_through`)
   instead of exposing their fields.

Known exceptions, kept deliberately for practicality:
- `TaskRequestHandler` inherits from the standard library's
  `BaseHTTPRequestHandler`, so the framework owns its instance variables
  and mandates method names such as `do_GET`.
- Plain dictionaries still exist at the JSON boundary, where the HTTP
  layer serializes responses; domain objects fill them via `write_to`.
- `delete`/`contains` return a plain `bool` and identifiers convert with
  `int(...)` where the API contract itself is a primitive value.

## Architecture decisions
- Standard library only (`http.server`) so students need no installs.
- In-memory store: persistence is deliberately out of scope for this lesson;
  the `TaskStore` class is the seam where SQLite would be added next.
- Tasks are immutable: an update builds a new `Task` and replaces the
  stored one, which keeps the change logic (`TaskChanges`) explicit.
