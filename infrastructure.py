import contextlib
import copy
import json
import os
import tempfile
from pathlib import Path

from domain import (
    CompletionStatus,
    DomainError,
    Task,
    TaskIdentifier,
    TaskList,
    TaskListRepository,
    TaskTitle,
)


class RepositoryError(Exception):
    pass


def reject_duplicate_keys(pairs):
    snapshot = {}
    for name, value in pairs:
        if name in snapshot:
            raise RepositoryError(f"data file contains a duplicate key: {name}")
        snapshot[name] = value
    return snapshot


class TaskDictionaryValidator:
    def validate(self, task):
        if not isinstance(task, dict):
            raise RepositoryError("each task in data file must be a JSON object")
        self._validate_keys(task)
        self._validate_identifier(task)
        self._validate_title(task)
        self._validate_completion(task)

    def _validate_keys(self, task):
        if set(task) != {"id", "title", "done"}:
            raise RepositoryError(
                "each task in data file must contain exactly: done, id, title"
            )

    def _validate_identifier(self, task):
        identifier = task["id"]
        if type(identifier) is not int:
            raise RepositoryError("task id in data file must be a positive integer")
        if identifier < 1 or identifier > TaskIdentifier.MAXIMUM_VALUE:
            raise RepositoryError("task id in data file must be a positive integer")

    def _validate_title(self, task):
        try:
            TaskTitle(task["title"])
        except ValueError as error:
            raise RepositoryError(f"invalid task title in data file: {error}") from error

    def _validate_completion(self, task):
        if type(task["done"]) is not bool:
            raise RepositoryError("task done in data file must be a boolean")


class TaskSnapshotValidator:
    def __init__(self, snapshot):
        self._snapshot = snapshot

    def validate(self):
        snapshot = self._snapshot
        if not isinstance(snapshot, dict):
            raise RepositoryError("data file must contain a JSON object")
        self._validate_keys(snapshot)
        self._validate_next_identifier(snapshot)
        self._validate_tasks(snapshot)
        return snapshot

    def _validate_keys(self, snapshot):
        if set(snapshot) != {"next_id", "tasks"}:
            raise RepositoryError("data file must contain exactly: next_id, tasks")

    def _validate_next_identifier(self, snapshot):
        next_identifier = snapshot["next_id"]
        if type(next_identifier) is not int:
            raise RepositoryError("next_id in data file must be a positive integer")
        if next_identifier < 1 or next_identifier > TaskIdentifier.MAXIMUM_VALUE:
            raise RepositoryError("next_id in data file must be a positive integer")

    def _validate_tasks(self, snapshot):
        tasks = snapshot["tasks"]
        if not isinstance(tasks, list):
            raise RepositoryError("tasks in data file must be a list")
        task_validator = TaskDictionaryValidator()
        for task in tasks:
            task_validator.validate(task)


class TaskListMapper:
    def to_snapshot(self, task_list):
        snapshot = {}
        task_list.write_to(snapshot)
        return snapshot

    def from_snapshot(self, snapshot):
        validator = TaskSnapshotValidator(snapshot)
        validated_snapshot = validator.validate()
        tasks = [
            self._task_from(task_dictionary)
            for task_dictionary in validated_snapshot["tasks"]
        ]
        try:
            return TaskList.reconstitute(tasks, validated_snapshot["next_id"])
        except DomainError as error:
            raise RepositoryError(f"invalid data file: {error}") from error

    def _task_from(self, task_dictionary):
        identifier = TaskIdentifier(task_dictionary["id"])
        title = TaskTitle(task_dictionary["title"])
        completion_status = CompletionStatus.from_boolean(task_dictionary["done"])
        return Task.create(identifier, title, completion_status)


class InMemoryTaskListRepository(TaskListRepository):
    def __init__(self):
        self._snapshot = {"next_id": 1, "tasks": []}
        self._mapper = TaskListMapper()

    def load(self):
        mapper = self._mapper
        snapshot = copy.deepcopy(self._snapshot)
        return mapper.from_snapshot(snapshot)

    def save(self, task_list):
        mapper = self._mapper
        snapshot = mapper.to_snapshot(task_list)
        self._snapshot = copy.deepcopy(snapshot)


class AtomicJsonFileWriter:
    def write(self, path, snapshot):
        parent_directory = path.parent
        self._ensure_parent_directory(parent_directory)
        temporary_path = self._write_temporary_file(parent_directory, snapshot)
        self._replace_atomically(temporary_path, path)

    def _ensure_parent_directory(self, parent_directory):
        try:
            parent_directory.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise RepositoryError(
                f"could not create data directory {parent_directory}: {error}"
            ) from error

    def _write_temporary_file(self, parent_directory, snapshot):
        descriptor, temporary_name = tempfile.mkstemp(
            dir=str(parent_directory), prefix=".tasks-", suffix=".tmp"
        )
        temporary_path = Path(temporary_name)
        try:
            self._write_snapshot(descriptor, snapshot)
        except BaseException:
            self._remove_quietly(temporary_path)
            raise
        return temporary_path

    def _write_snapshot(self, descriptor, snapshot):
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as temporary_file:
                json.dump(snapshot, temporary_file, ensure_ascii=False, indent=2)
                temporary_file.write("\n")
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
        except OSError as error:
            raise RepositoryError(f"could not write data file: {error}") from error

    def _replace_atomically(self, temporary_path, path):
        try:
            os.replace(temporary_path, path)
        except OSError as error:
            self._remove_quietly(temporary_path)
            raise RepositoryError(
                f"could not replace data file {path}: {error}"
            ) from error

    def _remove_quietly(self, path):
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)


class JsonSnapshotFile:
    def __init__(self, path_text):
        self._path = Path(path_text)

    def exists(self):
        path = self._path
        return path.exists()

    def load_snapshot(self):
        path = self._path
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            raise RepositoryError(f"could not read data file {path}: {error}") from error
        try:
            return json.loads(text, object_pairs_hook=reject_duplicate_keys)
        except RepositoryError:
            raise
        except (ValueError, RecursionError) as error:
            raise RepositoryError(
                f"data file {path} is not valid JSON: {error}"
            ) from error

    def save_snapshot(self, snapshot):
        writer = AtomicJsonFileWriter()
        writer.write(self._path, snapshot)


class JsonFileTaskListRepository(TaskListRepository):
    def __init__(self, path_text):
        self._snapshot_file = JsonSnapshotFile(path_text)
        self._mapper = TaskListMapper()
        self._initialize()

    def load(self):
        snapshot_file = self._snapshot_file
        if not snapshot_file.exists():
            return TaskList.empty()
        snapshot = snapshot_file.load_snapshot()
        mapper = self._mapper
        return mapper.from_snapshot(snapshot)

    def save(self, task_list):
        mapper = self._mapper
        snapshot = mapper.to_snapshot(task_list)
        snapshot_file = self._snapshot_file
        snapshot_file.save_snapshot(snapshot)

    def _initialize(self):
        snapshot_file = self._snapshot_file
        if snapshot_file.exists():
            self.load()
            return None
        self.save(TaskList.empty())
