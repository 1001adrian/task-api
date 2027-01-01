import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from domain import CompletionStatus, TaskIdentifier, TaskList, TaskTitle
from infrastructure import (
    InMemoryTaskListRepository,
    JsonFileTaskListRepository,
    RepositoryError,
)


def task_list_with(title_text):
    task_list = TaskList.empty()
    task_list.add_task(TaskTitle(title_text), CompletionStatus.pending())
    return task_list


class TestInMemoryTaskListRepository(unittest.TestCase):
    def test_load_returns_empty_task_list_initially(self):
        repository = InMemoryTaskListRepository()
        task_list = repository.load()
        self.assertIsNone(task_list.find_task(TaskIdentifier(1)))

    def test_saved_task_list_can_be_loaded_again(self):
        repository = InMemoryTaskListRepository()
        repository.save(task_list_with("Study REST"))
        loaded = repository.load()
        self.assertEqual(loaded.find_task(TaskIdentifier(1))["title"], "Study REST")

    def test_unsaved_changes_do_not_leak_into_stored_state(self):
        repository = InMemoryTaskListRepository()
        repository.save(task_list_with("Stored"))
        loaded = repository.load()
        loaded.add_task(TaskTitle("Unsaved"), CompletionStatus.pending())
        reloaded = repository.load()
        self.assertIsNone(reloaded.find_task(TaskIdentifier(2)))


class TestJsonFileTaskListRepository(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.directory = Path(self.temporary_directory.name)
        self.data_file = self.directory / "nested" / "tasks.json"

    def tearDown(self):
        self.temporary_directory.cleanup()

    def write_data_file(self, content):
        self.data_file.parent.mkdir(parents=True, exist_ok=True)
        self.data_file.write_text(content, encoding="utf-8")

    def test_creates_parent_directory_and_initial_file(self):
        JsonFileTaskListRepository(str(self.data_file))
        snapshot = json.loads(self.data_file.read_text(encoding="utf-8"))
        self.assertEqual(snapshot, {"next_id": 1, "tasks": []})

    def test_round_trip_across_repository_instances(self):
        repository = JsonFileTaskListRepository(str(self.data_file))
        repository.save(task_list_with("Persisted"))
        reopened = JsonFileTaskListRepository(str(self.data_file))
        loaded = reopened.load()
        self.assertEqual(loaded.find_task(TaskIdentifier(1))["title"], "Persisted")
        created = loaded.add_task(TaskTitle("Next"), CompletionStatus.pending())
        self.assertEqual(created["id"], 2)

    def test_save_leaves_no_temporary_files_behind(self):
        repository = JsonFileTaskListRepository(str(self.data_file))
        repository.save(task_list_with("Persisted"))
        file_names = sorted(path.name for path in self.data_file.parent.iterdir())
        self.assertEqual(file_names, ["tasks.json"])

    def test_corrupt_json_fails_fast_on_open(self):
        self.write_data_file("{not json")
        with self.assertRaises(RepositoryError):
            JsonFileTaskListRepository(str(self.data_file))

    def test_empty_file_fails_fast_on_open(self):
        self.write_data_file("")
        with self.assertRaises(RepositoryError):
            JsonFileTaskListRepository(str(self.data_file))

    def test_unexpected_schema_fails_fast_on_open(self):
        self.write_data_file(json.dumps({"tasks": []}))
        with self.assertRaises(RepositoryError):
            JsonFileTaskListRepository(str(self.data_file))

    def test_task_with_non_boolean_done_fails_fast_on_open(self):
        snapshot = {
            "next_id": 2,
            "tasks": [{"id": 1, "title": "Study", "done": "yes"}],
        }
        self.write_data_file(json.dumps(snapshot))
        with self.assertRaises(RepositoryError):
            JsonFileTaskListRepository(str(self.data_file))

    def test_duplicate_task_ids_violate_aggregate_invariant(self):
        snapshot = {
            "next_id": 3,
            "tasks": [
                {"id": 1, "title": "First", "done": False},
                {"id": 1, "title": "Second", "done": False},
            ],
        }
        self.write_data_file(json.dumps(snapshot))
        with self.assertRaises(RepositoryError):
            JsonFileTaskListRepository(str(self.data_file))

    def test_sequence_behind_existing_task_violates_aggregate_invariant(self):
        snapshot = {
            "next_id": 1,
            "tasks": [{"id": 1, "title": "First", "done": False}],
        }
        self.write_data_file(json.dumps(snapshot))
        with self.assertRaises(RepositoryError):
            JsonFileTaskListRepository(str(self.data_file))

    def test_duplicate_keys_fail_fast_on_open(self):
        self.write_data_file('{"next_id": 1, "next_id": 999, "tasks": []}')
        with self.assertRaises(RepositoryError):
            JsonFileTaskListRepository(str(self.data_file))

    def test_deeply_nested_json_fails_fast_on_open(self):
        self.write_data_file("[" * 20000 + "]" * 20000)
        with self.assertRaises(RepositoryError):
            JsonFileTaskListRepository(str(self.data_file))

    def test_oversized_identifiers_fail_fast_on_open(self):
        snapshot = {"next_id": 10**30, "tasks": []}
        self.write_data_file(json.dumps(snapshot))
        with self.assertRaises(RepositoryError):
            JsonFileTaskListRepository(str(self.data_file))

    def test_surrogate_title_fails_fast_on_open(self):
        content = '{"next_id": 2, "tasks": [{"id": 1, "title": "bad\\ud800", "done": false}]}'
        self.write_data_file(content)
        with self.assertRaises(RepositoryError):
            JsonFileTaskListRepository(str(self.data_file))

    def test_failed_save_keeps_previous_file_content(self):
        repository = JsonFileTaskListRepository(str(self.data_file))
        repository.save(task_list_with("Stored"))
        patcher = mock.patch("infrastructure.os.replace", side_effect=OSError("disk full"))
        with patcher, self.assertRaises(RepositoryError):
            repository.save(task_list_with("Replacement"))
        loaded = repository.load()
        self.assertEqual(loaded.find_task(TaskIdentifier(1))["title"], "Stored")


if __name__ == "__main__":
    unittest.main()
