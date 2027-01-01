import unittest

from domain import (
    CompletionStatus,
    DomainError,
    Pagination,
    SearchText,
    Task,
    TaskChanges,
    TaskDetails,
    TaskFilter,
    TaskIdentifier,
    TaskList,
    TaskListQuery,
    TaskOrdering,
    TaskTitle,
)


def add_task(task_list, title_text, done=False):
    title = TaskTitle(title_text)
    completion_status = CompletionStatus.from_boolean(done)
    return task_list.add_task(title, completion_status)


def select_payload(task_list, query=None, pagination=None):
    selected_query = query or TaskListQuery.unrestricted()
    selected_pagination = pagination or Pagination.first_page()
    page = task_list.select_tasks(selected_query, selected_pagination)
    payload = {}
    page.write_to(payload)
    return payload


class TestValueObjects(unittest.TestCase):
    def test_title_strips_surrounding_whitespace(self):
        self.assertEqual(str(TaskTitle("  Study REST  ")), "Study REST")

    def test_title_rejects_blank_text(self):
        with self.assertRaises(DomainError):
            TaskTitle("   ")

    def test_title_rejects_non_string(self):
        with self.assertRaises(DomainError):
            TaskTitle(42)

    def test_title_rejects_text_over_maximum_length(self):
        with self.assertRaises(DomainError):
            TaskTitle("a" * 201)

    def test_title_accepts_maximum_length(self):
        self.assertEqual(len(str(TaskTitle("a" * 200))), 200)

    def test_title_rejects_control_characters(self):
        with self.assertRaises(DomainError):
            TaskTitle("first line\nsecond line")

    def test_title_rejects_bidi_c1_and_surrogate_characters(self):
        for hostile_title in ("a\u202eb", "a\u0085b", "a\ud800b", "a\u2066b"):
            with self.assertRaises(DomainError):
                TaskTitle(hostile_title)
        legitimate_title = TaskTitle("Estudar APIs \u2014 li\u00e7\u00e3o 1")
        self.assertEqual(str(legitimate_title), "Estudar APIs \u2014 li\u00e7\u00e3o 1")

    def test_titles_with_same_text_are_equal(self):
        self.assertEqual(TaskTitle("Study"), TaskTitle("Study"))
        self.assertEqual(hash(TaskTitle("Study")), hash(TaskTitle("Study")))

    def test_identifier_rejects_zero_and_negative_values(self):
        with self.assertRaises(DomainError):
            TaskIdentifier(0)
        with self.assertRaises(DomainError):
            TaskIdentifier(-1)

    def test_identifier_rejects_boolean_and_string_values(self):
        with self.assertRaises(DomainError):
            TaskIdentifier(True)
        with self.assertRaises(DomainError):
            TaskIdentifier("1")

    def test_identifier_from_path_segment(self):
        self.assertEqual(TaskIdentifier.from_path_segment("7"), TaskIdentifier(7))
        self.assertIsNone(TaskIdentifier.from_path_segment("abc"))
        self.assertIsNone(TaskIdentifier.from_path_segment("0"))
        self.assertIsNone(TaskIdentifier.from_path_segment("-1"))
        self.assertIsNone(TaskIdentifier.from_path_segment("9" * 40))
        self.assertIsNone(TaskIdentifier.from_path_segment("\u00b2"))
        self.assertIsNone(TaskIdentifier.from_path_segment("\u0661"))

    def test_completion_status_requires_a_real_boolean(self):
        self.assertTrue(bool(CompletionStatus.from_boolean(True)))
        with self.assertRaises(DomainError):
            CompletionStatus.from_boolean(1)
        with self.assertRaises(DomainError):
            CompletionStatus.from_boolean("true")
        with self.assertRaises(DomainError):
            CompletionStatus.from_boolean(None)

    def test_details_are_equal_by_value(self):
        first = TaskDetails(TaskTitle("Study"), CompletionStatus.pending())
        second = TaskDetails(TaskTitle("Study"), CompletionStatus.pending())
        self.assertEqual(first, second)

    def test_search_text_rejects_blank_and_long_text(self):
        with self.assertRaises(DomainError):
            SearchText("  ")
        with self.assertRaises(DomainError):
            SearchText("a" * 201)
        with self.assertRaises(DomainError):
            SearchText("a\u202eb")


class TestTaskEntity(unittest.TestCase):
    def test_tasks_are_equal_by_identity_not_details(self):
        first = Task.create(
            TaskIdentifier(1), TaskTitle("First"), CompletionStatus.pending()
        )
        second = Task.create(
            TaskIdentifier(1), TaskTitle("Other"), CompletionStatus.completed()
        )
        self.assertEqual(first, second)

    def test_task_accepts_rename_and_completion_changes(self):
        task = Task.create(
            TaskIdentifier(1), TaskTitle("Draft"), CompletionStatus.pending()
        )
        task.rename(TaskTitle("Final"))
        task.change_completion_status(CompletionStatus.completed())
        self.assertEqual(
            task.as_dictionary(), {"id": 1, "title": "Final", "done": True}
        )


class TestTaskListAggregate(unittest.TestCase):
    def test_add_task_assigns_sequential_identifiers(self):
        task_list = TaskList.empty()
        first = add_task(task_list, "First")
        second = add_task(task_list, "Second", done=True)
        self.assertEqual(first, {"id": 1, "title": "First", "done": False})
        self.assertEqual(second["id"], 2)
        self.assertTrue(second["done"])

    def test_find_change_and_remove_task(self):
        task_list = TaskList.empty()
        add_task(task_list, "Draft")
        changes = TaskChanges(TaskTitle("Final"), CompletionStatus.completed())
        updated = task_list.change_task(TaskIdentifier(1), changes)
        self.assertEqual(updated["title"], "Final")
        self.assertTrue(updated["done"])
        self.assertTrue(task_list.contains_task(TaskIdentifier(1)))
        self.assertTrue(task_list.remove_task(TaskIdentifier(1)))
        self.assertIsNone(task_list.find_task(TaskIdentifier(1)))
        self.assertFalse(task_list.remove_task(TaskIdentifier(1)))

    def test_change_missing_task_returns_none(self):
        task_list = TaskList.empty()
        changes = TaskChanges(None, CompletionStatus.completed())
        self.assertIsNone(task_list.change_task(TaskIdentifier(99), changes))

    def test_identifiers_are_not_reused_after_removal(self):
        task_list = TaskList.empty()
        add_task(task_list, "Temporary")
        task_list.remove_task(TaskIdentifier(1))
        created = add_task(task_list, "Replacement")
        self.assertEqual(created["id"], 2)

    def test_reconstitute_restores_tasks_and_sequence(self):
        task = Task.create(
            TaskIdentifier(5), TaskTitle("Restored"), CompletionStatus.completed()
        )
        task_list = TaskList.reconstitute([task], 6)
        created = add_task(task_list, "Next")
        self.assertEqual(created["id"], 6)
        self.assertEqual(task_list.find_task(TaskIdentifier(5))["title"], "Restored")

    def test_reconstitute_rejects_duplicate_identifiers(self):
        first = Task.create(
            TaskIdentifier(1), TaskTitle("First"), CompletionStatus.pending()
        )
        second = Task.create(
            TaskIdentifier(1), TaskTitle("Second"), CompletionStatus.pending()
        )
        with self.assertRaises(DomainError):
            TaskList.reconstitute([first, second], 2)

    def test_reconstitute_rejects_sequence_behind_existing_task(self):
        task = Task.create(
            TaskIdentifier(3), TaskTitle("Restored"), CompletionStatus.pending()
        )
        with self.assertRaises(DomainError):
            TaskList.reconstitute([task], 3)

    def test_write_to_snapshot_includes_sequence_and_tasks(self):
        task_list = TaskList.empty()
        add_task(task_list, "Study REST", done=True)
        snapshot = {}
        task_list.write_to(snapshot)
        self.assertEqual(snapshot["next_id"], 2)
        self.assertEqual(
            snapshot["tasks"], [{"id": 1, "title": "Study REST", "done": True}]
        )


class TestTaskSelection(unittest.TestCase):
    def setUp(self):
        self.task_list = TaskList.empty()
        add_task(self.task_list, "Study REST", done=True)
        add_task(self.task_list, "study Python")
        add_task(self.task_list, "Buy coffee")
        add_task(self.task_list, "Review REST notes")

    def test_unrestricted_selection_returns_page_envelope(self):
        payload = select_payload(self.task_list)
        self.assertEqual(len(payload["data"]), 4)
        self.assertEqual(
            payload["pagination"],
            {"limit": 20, "offset": 0, "total": 4, "returned": 4},
        )

    def test_filter_by_completion_status(self):
        task_filter = TaskFilter(CompletionStatus.pending(), None)
        query = TaskListQuery(task_filter, TaskOrdering.by_identifier())
        payload = select_payload(self.task_list, query=query)
        titles = [task["title"] for task in payload["data"]]
        self.assertEqual(titles, ["study Python", "Buy coffee", "Review REST notes"])

    def test_search_is_case_insensitive_substring(self):
        task_filter = TaskFilter(None, SearchText("rest"))
        query = TaskListQuery(task_filter, TaskOrdering.by_identifier())
        payload = select_payload(self.task_list, query=query)
        titles = [task["title"] for task in payload["data"]]
        self.assertEqual(titles, ["Study REST", "Review REST notes"])

    def test_sort_by_title_descending_keeps_identifier_tiebreak(self):
        task_list = TaskList.empty()
        add_task(task_list, "Same")
        add_task(task_list, "Another")
        add_task(task_list, "Same")
        query = TaskListQuery(TaskFilter.unrestricted(), TaskOrdering("title", True))
        payload = select_payload(task_list, query=query)
        identifiers = [task["id"] for task in payload["data"]]
        self.assertEqual(identifiers, [1, 3, 2])

    def test_sort_by_completion_puts_pending_first(self):
        query = TaskListQuery(TaskFilter.unrestricted(), TaskOrdering("done", False))
        payload = select_payload(self.task_list, query=query)
        identifiers = [task["id"] for task in payload["data"]]
        self.assertEqual(identifiers, [2, 3, 4, 1])

    def test_pagination_slices_and_reports_total(self):
        payload = select_payload(self.task_list, pagination=Pagination(2, 1))
        identifiers = [task["id"] for task in payload["data"]]
        self.assertEqual(identifiers, [2, 3])
        self.assertEqual(payload["pagination"]["total"], 4)
        self.assertEqual(payload["pagination"]["returned"], 2)

    def test_pagination_beyond_end_returns_empty_page(self):
        payload = select_payload(self.task_list, pagination=Pagination(10, 50))
        self.assertEqual(payload["data"], [])
        self.assertEqual(payload["pagination"]["total"], 4)

    def test_pagination_rejects_out_of_range_values(self):
        with self.assertRaises(DomainError):
            Pagination(0, 0)
        with self.assertRaises(DomainError):
            Pagination(101, 0)
        with self.assertRaises(DomainError):
            Pagination(10, -1)


if __name__ == "__main__":
    unittest.main()
