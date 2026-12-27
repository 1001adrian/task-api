"""Business logic for the task manager (no HTTP here)."""
class TaskStore:
    def __init__(self):
        self._tasks = {}
        self._next_id = 1
    def create(self, title, done=False):
        if not isinstance(title, str) or not title.strip():
            raise ValueError("title is required")
        task = {"id": self._next_id, "title": title.strip(), "done": bool(done)}
        self._tasks[self._next_id] = task
        self._next_id += 1
        return dict(task)
    def list(self):
        return [dict(t) for t in self._tasks.values()]
    def get(self, task_id):
        t = self._tasks.get(task_id)
        return dict(t) if t else None
    def update(self, task_id, title=None, done=None):
        t = self._tasks.get(task_id)
        if t is None:
            return None
        if title is not None:
            if not title.strip():
                raise ValueError("title is required")
            t["title"] = title.strip()
        if done is not None:
            t["done"] = bool(done)
        return dict(t)
    def delete(self, task_id):
        return self._tasks.pop(task_id, None) is not None
