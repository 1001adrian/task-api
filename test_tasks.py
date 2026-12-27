import unittest

from tasks import (
    CompletionStatus,
    TaskChanges,
    TaskIdentifier,
    TaskStore,
    TaskTitle,
)


def create_pending_task(task_store, title_text):
    title = TaskTitle(title_text)
    completion_status = CompletionStatus.pending()
    return task_store.create(title, completion_status)


class TestTaskTitle(unittest.TestCase):
    def test_strips_surrounding_whitespace(self):
        title = TaskTitle("  Study REST  ")
        self.assertEqual(str(title), "Study REST")

    def test_rejects_blank_title(self):
        with self.assertRaises(ValueError):
            TaskTitle("  ")

    def test_rejects_non_string_title(self):
        with self.assertRaises(ValueError):
            TaskTitle(None)

    def test_titles_with_same_text_are_equal(self):
        self.assertEqual(TaskTitle("Study"), TaskTitle("Study"))


class TestTaskStore(unittest.TestCase):
    def test_create_and_get(self):
        task_store = TaskStore()
        created_task = create_pending_task(task_store, "Study REST")
        self.assertEqual(created_task["id"], 1)
        self.assertFalse(created_task["done"])
        found_task = task_store.get(TaskIdentifier(1))
        self.assertEqual(found_task["title"], "Study REST")

    def test_list_all_returns_tasks_in_creation_order(self):
        task_store = TaskStore()
        create_pending_task(task_store, "First")
        create_pending_task(task_store, "Second")
        tasks = task_store.list_all()
        self.assertEqual(tasks[0]["title"], "First")
        self.assertEqual(tasks[1]["id"], 2)

    def test_update_title_and_completion_status(self):
        task_store = TaskStore()
        create_pending_task(task_store, "Draft")
        changes = TaskChanges(TaskTitle("Final"), CompletionStatus.completed())
        updated_task = task_store.update(TaskIdentifier(1), changes)
        self.assertEqual(updated_task["title"], "Final")
        self.assertTrue(updated_task["done"])

    def test_update_missing_task_returns_none(self):
        task_store = TaskStore()
        changes = TaskChanges(None, CompletionStatus.completed())
        updated_task = task_store.update(TaskIdentifier(99), changes)
        self.assertIsNone(updated_task)

    def test_delete_removes_task(self):
        task_store = TaskStore()
        create_pending_task(task_store, "Temporary")
        deleted = task_store.delete(TaskIdentifier(1))
        self.assertTrue(deleted)
        found_task = task_store.get(TaskIdentifier(1))
        self.assertIsNone(found_task)
        deleted_missing = task_store.delete(TaskIdentifier(99))
        self.assertFalse(deleted_missing)


if __name__ == "__main__":
    unittest.main()
