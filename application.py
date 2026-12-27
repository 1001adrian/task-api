import threading

from domain import CompletionStatus, TaskChanges, TaskTitle

MISSING_FIELD = object()


class InvalidTaskDataError(ValueError):
    def __init__(self, message, field_name):
        super().__init__(message)
        self._field_name = field_name

    def field_name(self):
        return self._field_name


class TaskNotFoundError(Exception):
    def __init__(self, identifier):
        super().__init__(f"task not found: {int(identifier)}")
        self._identifier = identifier

    def identifier(self):
        return self._identifier


class CreateTaskCommand:
    def __init__(self, title_value, done_value):
        self._title_value = title_value
        self._done_value = done_value

    def title(self):
        if self._title_value is MISSING_FIELD:
            raise InvalidTaskDataError("title is required", "title")
        try:
            return TaskTitle(self._title_value)
        except ValueError as error:
            raise InvalidTaskDataError(str(error), "title") from error

    def completion_status(self):
        if self._done_value is MISSING_FIELD:
            return CompletionStatus.pending()
        try:
            return CompletionStatus.from_boolean(self._done_value)
        except ValueError as error:
            raise InvalidTaskDataError(str(error), "done") from error


class UpdateTaskCommand:
    def __init__(self, title_value, done_value):
        self._title_value = title_value
        self._done_value = done_value

    def changes(self):
        return TaskChanges(self._title(), self._completion_status())

    def _title(self):
        if self._title_value is MISSING_FIELD:
            return None
        try:
            return TaskTitle(self._title_value)
        except ValueError as error:
            raise InvalidTaskDataError(str(error), "title") from error

    def _completion_status(self):
        if self._done_value is MISSING_FIELD:
            return None
        try:
            return CompletionStatus.from_boolean(self._done_value)
        except ValueError as error:
            raise InvalidTaskDataError(str(error), "done") from error


class ListTasksQuery:
    def __init__(self, query, pagination):
        self._query = query
        self._pagination = pagination

    def select_from(self, task_list):
        return task_list.select_tasks(self._query, self._pagination)


class TaskApplicationService:
    def __init__(self, task_list_repository):
        self._task_list_repository = task_list_repository

    def create_task(self, command):
        task_list = self._load_task_list()
        created_task = task_list.add_task(command.title(), command.completion_status())
        self._save_task_list(task_list)
        return created_task

    def list_tasks(self, query):
        task_list = self._load_task_list()
        page = query.select_from(task_list)
        payload = {}
        page.write_to(payload)
        return payload

    def get_task(self, identifier):
        task_list = self._load_task_list()
        task = task_list.find_task(identifier)
        if task is None:
            raise TaskNotFoundError(identifier)
        return task

    def update_task(self, identifier, command):
        task_list = self._load_task_list()
        if not task_list.contains_task(identifier):
            raise TaskNotFoundError(identifier)
        updated_task = task_list.change_task(identifier, command.changes())
        self._save_task_list(task_list)
        return updated_task

    def delete_task(self, identifier):
        task_list = self._load_task_list()
        if not task_list.remove_task(identifier):
            raise TaskNotFoundError(identifier)
        self._save_task_list(task_list)

    def _load_task_list(self):
        repository = self._task_list_repository
        return repository.load()

    def _save_task_list(self, task_list):
        repository = self._task_list_repository
        repository.save(task_list)


class SynchronizedTaskApplicationService:
    def __init__(self, application_service):
        self._application_service = application_service
        self._lock = threading.Lock()

    def create_task(self, command):
        with self._lock:
            application_service = self._application_service
            return application_service.create_task(command)

    def list_tasks(self, query):
        with self._lock:
            application_service = self._application_service
            return application_service.list_tasks(query)

    def get_task(self, identifier):
        with self._lock:
            application_service = self._application_service
            return application_service.get_task(identifier)

    def update_task(self, identifier, command):
        with self._lock:
            application_service = self._application_service
            return application_service.update_task(identifier, command)

    def delete_task(self, identifier):
        with self._lock:
            application_service = self._application_service
            application_service.delete_task(identifier)
