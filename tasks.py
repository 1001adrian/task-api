class TaskTitle:
    def __init__(self, text):
        if not isinstance(text, str):
            raise ValueError("title is required")
        stripped_text = text.strip()
        if not stripped_text:
            raise ValueError("title is required")
        self._text = stripped_text

    def write_to(self, payload):
        payload["title"] = self._text

    def __eq__(self, other):
        if not isinstance(other, TaskTitle):
            return False
        text = self._text
        return text == other._text

    def __hash__(self):
        return hash(self._text)

    def __repr__(self):
        return f"TaskTitle({self._text!r})"

    def __str__(self):
        return self._text


class TaskIdentifier:
    def __init__(self, value):
        self._value = value

    @classmethod
    def from_path_segment(cls, segment):
        if not segment.isdigit():
            return None
        return cls(int(segment))

    def write_to(self, payload):
        payload["id"] = self._value

    def __eq__(self, other):
        if not isinstance(other, TaskIdentifier):
            return False
        value = self._value
        return value == other._value

    def __hash__(self):
        return hash(self._value)

    def __int__(self):
        return self._value

    def __repr__(self):
        return f"TaskIdentifier({self._value!r})"


class CompletionStatus:
    def __init__(self, completed):
        self._completed = bool(completed)

    @classmethod
    def pending(cls):
        return cls(False)

    @classmethod
    def completed(cls):
        return cls(True)

    @classmethod
    def from_boolean(cls, value):
        return cls(bool(value))

    def write_to(self, payload):
        payload["done"] = self._completed

    def __eq__(self, other):
        if not isinstance(other, CompletionStatus):
            return False
        completed = self._completed
        return completed == other._completed

    def __hash__(self):
        return hash(self._completed)

    def __bool__(self):
        return self._completed

    def __repr__(self):
        return f"CompletionStatus({self._completed!r})"


class Task:
    def __init__(self, title, completion_status):
        self._title = title
        self._completion_status = completion_status

    def renamed(self, title):
        return Task(title, self._completion_status)

    def with_completion_status(self, completion_status):
        return Task(self._title, completion_status)

    def write_to(self, payload):
        title = self._title
        title.write_to(payload)
        completion_status = self._completion_status
        completion_status.write_to(payload)


class TaskChanges:
    def __init__(self, title, completion_status):
        self._title = title
        self._completion_status = completion_status

    def apply_to(self, task):
        renamed_task = self._apply_title(task)
        return self._apply_completion_status(renamed_task)

    def _apply_title(self, task):
        title = self._title
        if title is None:
            return task
        return task.renamed(title)

    def _apply_completion_status(self, task):
        completion_status = self._completion_status
        if completion_status is None:
            return task
        return task.with_completion_status(completion_status)


class StoredTask:
    def __init__(self, identifier, task):
        self._identifier = identifier
        self._task = task

    def matches(self, identifier):
        return self._identifier == identifier

    def apply_changes(self, changes):
        task = self._task
        changed_task = changes.apply_to(task)
        return StoredTask(self._identifier, changed_task)

    def replaced_by(self, candidate):
        identifier = self._identifier
        if candidate.matches(identifier):
            return candidate
        return self

    def as_dictionary(self):
        payload = {}
        identifier = self._identifier
        identifier.write_to(payload)
        task = self._task
        task.write_to(payload)
        return payload


class TaskCollection:
    def __init__(self):
        self._stored_tasks = []

    def add(self, stored_task):
        stored_tasks = self._stored_tasks
        stored_tasks.append(stored_task)

    def find(self, identifier):
        stored_tasks = self._stored_tasks
        matches = (
            stored_task
            for stored_task in stored_tasks
            if stored_task.matches(identifier)
        )
        return next(matches, None)

    def contains(self, identifier):
        return self.find(identifier) is not None

    def replace(self, updated_task):
        stored_tasks = self._stored_tasks
        self._stored_tasks = [
            stored_task.replaced_by(updated_task) for stored_task in stored_tasks
        ]

    def remove(self, identifier):
        stored_tasks = self._stored_tasks
        remaining_tasks = [
            stored_task
            for stored_task in stored_tasks
            if not stored_task.matches(identifier)
        ]
        self._stored_tasks = remaining_tasks
        return len(remaining_tasks) != len(stored_tasks)

    def as_dictionaries(self):
        stored_tasks = self._stored_tasks
        return [stored_task.as_dictionary() for stored_task in stored_tasks]


class IdentifierSequence:
    def __init__(self):
        self._next_value = 1

    def next_identifier(self):
        identifier = TaskIdentifier(self._next_value)
        self._next_value += 1
        return identifier


class TaskStore:
    def __init__(self):
        self._task_collection = TaskCollection()
        self._identifier_sequence = IdentifierSequence()

    def create(self, title, completion_status):
        identifier_sequence = self._identifier_sequence
        identifier = identifier_sequence.next_identifier()
        stored_task = StoredTask(identifier, Task(title, completion_status))
        task_collection = self._task_collection
        task_collection.add(stored_task)
        return stored_task.as_dictionary()

    def list_all(self):
        task_collection = self._task_collection
        return task_collection.as_dictionaries()

    def get(self, identifier):
        task_collection = self._task_collection
        stored_task = task_collection.find(identifier)
        if stored_task is None:
            return None
        return stored_task.as_dictionary()

    def contains(self, identifier):
        task_collection = self._task_collection
        return task_collection.contains(identifier)

    def update(self, identifier, changes):
        task_collection = self._task_collection
        stored_task = task_collection.find(identifier)
        if stored_task is None:
            return None
        updated_task = stored_task.apply_changes(changes)
        task_collection.replace(updated_task)
        return updated_task.as_dictionary()

    def delete(self, identifier):
        task_collection = self._task_collection
        return task_collection.remove(identifier)
