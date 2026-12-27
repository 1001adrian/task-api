import unittest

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
from domain import Pagination, TaskIdentifier, TaskListQuery
from infrastructure import InMemoryTaskListRepository


def create_service():
    return TaskApplicationService(InMemoryTaskListRepository())


def create_task(service, title="Study REST", done=MISSING_FIELD):
    return service.create_task(CreateTaskCommand(title, done))


def list_all(service):
    query = ListTasksQuery(TaskListQuery.unrestricted(), Pagination.first_page())
    return service.list_tasks(query)


class FailingSaveRepository(InMemoryTaskListRepository):
    def save(self, task_list):
        raise RuntimeError("disk is full")


class TestTaskApplicationService(unittest.TestCase):
    def test_create_and_get_task(self):
        service = create_service()
        created = create_task(service)
        self.assertEqual(created, {"id": 1, "title": "Study REST", "done": False})
        self.assertEqual(service.get_task(TaskIdentifier(1))["title"], "Study REST")

    def test_create_task_already_completed(self):
        service = create_service()
        created = create_task(service, done=True)
        self.assertTrue(created["done"])

    def test_create_without_title_reports_field(self):
        service = create_service()
        with self.assertRaises(InvalidTaskDataError) as context:
            service.create_task(CreateTaskCommand(MISSING_FIELD, MISSING_FIELD))
        self.assertEqual(context.exception.field_name(), "title")

    def test_create_with_wrong_types_reports_field(self):
        service = create_service()
        with self.assertRaises(InvalidTaskDataError) as title_context:
            create_task(service, title=42)
        self.assertEqual(title_context.exception.field_name(), "title")
        with self.assertRaises(InvalidTaskDataError) as done_context:
            create_task(service, done="yes")
        self.assertEqual(done_context.exception.field_name(), "done")

    def test_list_tasks_returns_page_payload(self):
        service = create_service()
        create_task(service, title="First")
        create_task(service, title="Second")
        payload = list_all(service)
        self.assertEqual(payload["pagination"]["total"], 2)
        self.assertEqual(payload["data"][1]["title"], "Second")

    def test_get_missing_task_raises_not_found(self):
        service = create_service()
        with self.assertRaises(TaskNotFoundError):
            service.get_task(TaskIdentifier(99))

    def test_update_task_changes_title_and_completion(self):
        service = create_service()
        create_task(service, title="Draft")
        updated = service.update_task(
            TaskIdentifier(1), UpdateTaskCommand("Final", True)
        )
        self.assertEqual(updated, {"id": 1, "title": "Final", "done": True})

    def test_update_missing_task_raises_before_validating_values(self):
        service = create_service()
        with self.assertRaises(TaskNotFoundError):
            service.update_task(
                TaskIdentifier(99), UpdateTaskCommand("   ", MISSING_FIELD)
            )

    def test_update_with_invalid_value_reports_field(self):
        service = create_service()
        create_task(service)
        with self.assertRaises(InvalidTaskDataError) as context:
            service.update_task(TaskIdentifier(1), UpdateTaskCommand(42, MISSING_FIELD))
        self.assertEqual(context.exception.field_name(), "title")

    def test_delete_task_removes_it(self):
        service = create_service()
        create_task(service)
        service.delete_task(TaskIdentifier(1))
        with self.assertRaises(TaskNotFoundError):
            service.get_task(TaskIdentifier(1))
        with self.assertRaises(TaskNotFoundError):
            service.delete_task(TaskIdentifier(1))

    def test_failed_save_does_not_change_stored_state(self):
        service = TaskApplicationService(FailingSaveRepository())
        with self.assertRaises(RuntimeError):
            create_task(service)
        self.assertEqual(list_all(service)["pagination"]["total"], 0)

    def test_synchronized_service_delegates_use_cases(self):
        service = SynchronizedTaskApplicationService(create_service())
        created = create_task(service)
        self.assertEqual(created["id"], 1)
        service.delete_task(TaskIdentifier(1))
        self.assertEqual(list_all(service)["pagination"]["total"], 0)


if __name__ == "__main__":
    unittest.main()
