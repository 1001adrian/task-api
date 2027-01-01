from abc import ABC, abstractmethod

BIDI_CONTROL_CHARACTERS = frozenset(
    chr(code) for code in (0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A))
)


def contains_unsafe_character(text):
    return any(is_unsafe_character(character) for character in text)


def is_unsafe_character(character):
    code = ord(character)
    if code < 32 or 127 <= code <= 159:
        return True
    if 0xD800 <= code <= 0xDFFF:
        return True
    return character in BIDI_CONTROL_CHARACTERS


class DomainError(ValueError):
    pass


class TaskTitle:
    MAXIMUM_LENGTH = 200

    def __init__(self, text):
        if not isinstance(text, str):
            raise DomainError("title must be a string")
        stripped_text = text.strip()
        if not stripped_text:
            raise DomainError("title is required")
        if len(stripped_text) > self.MAXIMUM_LENGTH:
            raise DomainError("title must be at most 200 characters")
        if contains_unsafe_character(stripped_text):
            raise DomainError("title must not contain control characters")
        self._text = stripped_text

    def contains(self, search_text):
        return search_text.is_contained_in(self._text)

    def sorting_text(self):
        text = self._text
        return text.casefold()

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


class SearchText:
    MAXIMUM_LENGTH = 200

    def __init__(self, text):
        if not isinstance(text, str):
            raise DomainError("search must be a string")
        stripped_text = text.strip()
        if not stripped_text:
            raise DomainError("search must not be empty")
        if len(stripped_text) > self.MAXIMUM_LENGTH:
            raise DomainError("search must be at most 200 characters")
        if contains_unsafe_character(stripped_text):
            raise DomainError("search must not contain control characters")
        self._text = stripped_text

    def is_contained_in(self, text):
        search_text = self._text
        folded_search = search_text.casefold()
        folded_text = text.casefold()
        return folded_search in folded_text

    def __repr__(self):
        return f"SearchText({self._text!r})"


class TaskIdentifier:
    MAXIMUM_VALUE = 999999999999999999

    def __init__(self, value):
        if type(value) is not int:
            raise DomainError("identifier must be a positive integer")
        if value < 1 or value > self.MAXIMUM_VALUE:
            raise DomainError("identifier must be a positive integer")
        self._value = value

    @classmethod
    def from_path_segment(cls, segment):
        if not segment or not all("0" <= character <= "9" for character in segment):
            return None
        if len(segment) > 18:
            return None
        value = int(segment)
        if value < 1:
            return None
        return cls(value)

    def sorting_value(self):
        return self._value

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
        if type(completed) is not bool:
            raise DomainError("done must be a boolean")
        self._completed = completed

    @classmethod
    def pending(cls):
        return cls(False)

    @classmethod
    def completed(cls):
        return cls(True)

    @classmethod
    def from_boolean(cls, value):
        return cls(value)

    def sorting_value(self):
        if self._completed:
            return 1
        return 0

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


class TaskDetails:
    def __init__(self, title, completion_status):
        self._title = title
        self._completion_status = completion_status

    def renamed(self, title):
        return TaskDetails(title, self._completion_status)

    def with_completion_status(self, completion_status):
        return TaskDetails(self._title, completion_status)

    def is_matching(self, task_filter):
        title_matches = task_filter.matches_title(self._title)
        completion_matches = task_filter.matches_completion(self._completion_status)
        return title_matches and completion_matches

    def title_sorting_text(self):
        title = self._title
        return title.sorting_text()

    def completion_sorting_value(self):
        completion_status = self._completion_status
        return completion_status.sorting_value()

    def write_to(self, payload):
        title = self._title
        title.write_to(payload)
        completion_status = self._completion_status
        completion_status.write_to(payload)

    def __eq__(self, other):
        if not isinstance(other, TaskDetails):
            return False
        title_matches = self._title == other._title
        completion_matches = self._completion_status == other._completion_status
        return title_matches and completion_matches

    def __hash__(self):
        return hash((self._title, self._completion_status))


class Task:
    def __init__(self, identifier, details):
        self._identifier = identifier
        self._details = details

    @classmethod
    def create(cls, identifier, title, completion_status):
        return cls(identifier, TaskDetails(title, completion_status))

    def matches(self, identifier):
        return self._identifier == identifier

    def rename(self, title):
        details = self._details
        self._details = details.renamed(title)

    def change_completion_status(self, completion_status):
        details = self._details
        self._details = details.with_completion_status(completion_status)

    def is_matching(self, task_filter):
        details = self._details
        return details.is_matching(task_filter)

    def identifier_sorting_value(self):
        identifier = self._identifier
        return identifier.sorting_value()

    def title_sorting_text(self):
        details = self._details
        return details.title_sorting_text()

    def completion_sorting_value(self):
        details = self._details
        return details.completion_sorting_value()

    def write_to(self, payload):
        identifier = self._identifier
        identifier.write_to(payload)
        details = self._details
        details.write_to(payload)

    def as_dictionary(self):
        payload = {}
        self.write_to(payload)
        return payload

    def __eq__(self, other):
        if not isinstance(other, Task):
            return False
        identifier = self._identifier
        return identifier == other._identifier

    def __hash__(self):
        return hash(self._identifier)

    def __repr__(self):
        return f"Task({self._identifier!r})"


class TaskChanges:
    def __init__(self, title, completion_status):
        self._title = title
        self._completion_status = completion_status

    def apply_to(self, task):
        self._apply_title(task)
        self._apply_completion_status(task)

    def _apply_title(self, task):
        title = self._title
        if title is not None:
            task.rename(title)

    def _apply_completion_status(self, task):
        completion_status = self._completion_status
        if completion_status is not None:
            task.change_completion_status(completion_status)


class TaskFilter:
    def __init__(self, completion_status, search_text):
        self._completion_status = completion_status
        self._search_text = search_text

    @classmethod
    def unrestricted(cls):
        return cls(None, None)

    def matches_title(self, title):
        search_text = self._search_text
        if search_text is None:
            return True
        return title.contains(search_text)

    def matches_completion(self, completion_status):
        expected_status = self._completion_status
        if expected_status is None:
            return True
        return completion_status == expected_status


class TaskOrdering:
    def __init__(self, field_name, descending):
        self._field_name = field_name
        self._descending = descending

    @classmethod
    def by_identifier(cls):
        return cls("id", False)

    def sorted_tasks(self, tasks):
        if self._field_name == "title":
            return self._sorted_by_title(tasks)
        if self._field_name == "done":
            return self._sorted_by_completion(tasks)
        return self._sorted_by_identifier(tasks)

    def _sorted_by_identifier(self, tasks):
        return sorted(
            tasks,
            key=lambda task: task.identifier_sorting_value(),
            reverse=self._descending,
        )

    def _sorted_by_title(self, tasks):
        identifier_ordered = self._sorted_by_identifier_ascending(tasks)
        return sorted(
            identifier_ordered,
            key=lambda task: task.title_sorting_text(),
            reverse=self._descending,
        )

    def _sorted_by_completion(self, tasks):
        identifier_ordered = self._sorted_by_identifier_ascending(tasks)
        return sorted(
            identifier_ordered,
            key=lambda task: task.completion_sorting_value(),
            reverse=self._descending,
        )

    def _sorted_by_identifier_ascending(self, tasks):
        return sorted(tasks, key=lambda task: task.identifier_sorting_value())


class Pagination:
    MAXIMUM_LIMIT = 100

    def __init__(self, limit, offset):
        if type(limit) is not int:
            raise DomainError("limit must be an integer")
        if limit < 1 or limit > self.MAXIMUM_LIMIT:
            raise DomainError("limit must be between 1 and 100")
        if type(offset) is not int:
            raise DomainError("offset must be an integer")
        if offset < 0:
            raise DomainError("offset must be at least 0")
        self._limit = limit
        self._offset = offset

    @classmethod
    def first_page(cls):
        return cls(20, 0)

    def slice_of(self, items):
        start = self._offset
        end = start + self._limit
        return items[start:end]

    def write_to(self, payload):
        payload["limit"] = self._limit
        payload["offset"] = self._offset


class TaskListQuery:
    def __init__(self, task_filter, ordering):
        self._task_filter = task_filter
        self._ordering = ordering

    @classmethod
    def unrestricted(cls):
        return cls(TaskFilter.unrestricted(), TaskOrdering.by_identifier())

    def select_from(self, task_collection):
        matching_collection = task_collection.matching(self._task_filter)
        return matching_collection.ordered_by(self._ordering)


class PageMetadata:
    def __init__(self, pagination, total_count):
        self._pagination = pagination
        self._total_count = total_count

    def write_to(self, payload, returned_count):
        pagination_payload = {}
        pagination = self._pagination
        pagination.write_to(pagination_payload)
        pagination_payload["total"] = self._total_count
        pagination_payload["returned"] = returned_count
        payload["pagination"] = pagination_payload


class TaskPage:
    def __init__(self, task_collection, page_metadata):
        self._task_collection = task_collection
        self._page_metadata = page_metadata

    def write_to(self, payload):
        task_collection = self._task_collection
        payload["data"] = task_collection.as_dictionaries()
        page_metadata = self._page_metadata
        returned_count = task_collection.count()
        page_metadata.write_to(payload, returned_count)


class TaskCollection:
    def __init__(self, tasks=None):
        self._tasks = []
        if tasks is not None:
            self._tasks = list(tasks)

    def add(self, task):
        tasks = self._tasks
        tasks.append(task)

    def find(self, identifier):
        tasks = self._tasks
        matches = (task for task in tasks if task.matches(identifier))
        return next(matches, None)

    def contains(self, identifier):
        return self.find(identifier) is not None

    def count(self):
        tasks = self._tasks
        return len(tasks)

    def matching(self, task_filter):
        tasks = self._tasks
        matching_tasks = [task for task in tasks if task.is_matching(task_filter)]
        return TaskCollection(matching_tasks)

    def ordered_by(self, ordering):
        tasks = list(self._tasks)
        ordered_tasks = ordering.sorted_tasks(tasks)
        return TaskCollection(ordered_tasks)

    def page(self, pagination):
        tasks = list(self._tasks)
        page_tasks = pagination.slice_of(tasks)
        return TaskCollection(page_tasks)

    def remove(self, identifier):
        tasks = self._tasks
        remaining_tasks = [task for task in tasks if not task.matches(identifier)]
        self._tasks = remaining_tasks
        return len(remaining_tasks) != len(tasks)

    def identifiers(self):
        tasks = self._tasks
        return [task.identifier_sorting_value() for task in tasks]

    def as_dictionaries(self):
        tasks = self._tasks
        return [task.as_dictionary() for task in tasks]


class IdentifierSequence:
    def __init__(self, next_value=1):
        if type(next_value) is not int:
            raise DomainError("next_id must be a positive integer")
        if next_value < 1 or next_value > TaskIdentifier.MAXIMUM_VALUE:
            raise DomainError("next_id must be a positive integer")
        self._next_value = next_value

    def next_identifier(self):
        identifier = TaskIdentifier(self._next_value)
        self._next_value += 1
        return identifier

    def ensure_ahead_of(self, identifier_values):
        highest_value = max(identifier_values, default=0)
        if self._next_value <= highest_value:
            raise DomainError("next_id must be greater than every task id")

    def write_to(self, payload):
        payload["next_id"] = self._next_value


class TaskSelection:
    def select_page(self, task_collection, query, pagination):
        matching_collection = query.select_from(task_collection)
        total_count = matching_collection.count()
        page_collection = matching_collection.page(pagination)
        page_metadata = PageMetadata(pagination, total_count)
        return TaskPage(page_collection, page_metadata)


class TaskList:
    def __init__(self, task_collection, identifier_sequence):
        self._task_collection = task_collection
        self._identifier_sequence = identifier_sequence

    @classmethod
    def empty(cls):
        return cls(TaskCollection(), IdentifierSequence())

    @classmethod
    def reconstitute(cls, tasks, next_identifier_value):
        task_collection = TaskCollection(tasks)
        identifier_sequence = IdentifierSequence(next_identifier_value)
        cls._validate_unique_identifiers(task_collection)
        identifier_values = task_collection.identifiers()
        identifier_sequence.ensure_ahead_of(identifier_values)
        return cls(task_collection, identifier_sequence)

    @classmethod
    def _validate_unique_identifiers(cls, task_collection):
        identifier_values = task_collection.identifiers()
        if len(set(identifier_values)) != len(identifier_values):
            raise DomainError("task ids must be unique")

    def add_task(self, title, completion_status):
        identifier_sequence = self._identifier_sequence
        identifier = identifier_sequence.next_identifier()
        task = Task.create(identifier, title, completion_status)
        task_collection = self._task_collection
        task_collection.add(task)
        return task.as_dictionary()

    def find_task(self, identifier):
        task_collection = self._task_collection
        task = task_collection.find(identifier)
        if task is None:
            return None
        return task.as_dictionary()

    def contains_task(self, identifier):
        task_collection = self._task_collection
        return task_collection.contains(identifier)

    def change_task(self, identifier, changes):
        task_collection = self._task_collection
        task = task_collection.find(identifier)
        if task is None:
            return None
        changes.apply_to(task)
        return task.as_dictionary()

    def remove_task(self, identifier):
        task_collection = self._task_collection
        return task_collection.remove(identifier)

    def select_tasks(self, query, pagination):
        selection = TaskSelection()
        return selection.select_page(self._task_collection, query, pagination)

    def write_to(self, snapshot):
        identifier_sequence = self._identifier_sequence
        identifier_sequence.write_to(snapshot)
        task_collection = self._task_collection
        snapshot["tasks"] = task_collection.as_dictionaries()


class TaskListRepository(ABC):
    @abstractmethod
    def load(self):
        raise NotImplementedError

    @abstractmethod
    def save(self, task_list):
        raise NotImplementedError
