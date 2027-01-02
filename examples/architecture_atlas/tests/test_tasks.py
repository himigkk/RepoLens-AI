from services.tasks import list_tasks
from storage.repository import load

def test_task_shape():
    assert len(list_tasks()) == len(load())
