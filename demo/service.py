from store import TaskStore

class TaskService:
    def __init__(self, store: TaskStore):
        self.store = store

    def create(self, title: str):
        if not title.strip():
            raise ValueError("Task title is required")
        return self.store.add(title)

    def complete(self, task_id: int):
        return self.store.complete(task_id)

def collect_labels(labels=[]):
    # Intentional demo issue for the static analyzer.
    labels.append("task")
    return labels
