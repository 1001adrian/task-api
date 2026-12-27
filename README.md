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
## How to run
```bash
python3 app.py            # serves on http://localhost:8000
python3 -m unittest -v    # run tests
```
## Architecture decisions
- Standard library only (`http.server`) so students need no installs.
- In-memory store: persistence is deliberately out of scope for this lesson;
  the `TaskStore` class is the seam where SQLite would be added next.
