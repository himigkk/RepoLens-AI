from dataclasses import dataclass

@dataclass
class Task:
    id: int
    title: str
    done: bool = False

class TaskStore:
    def __init__(self):
        self.tasks: dict[int, Task] = {}

    def add(self, title: str) -> Task:
        task = Task(len(self.tasks)+1, title)
        self.tasks[task.id] = task
        return task

    def complete(self, task_id: int) -> Task:
        task = self.tasks[task_id]
        task.done = True
        return task
