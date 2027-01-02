from storage.repository import load
from services.audit import note

def list_tasks():
    note()
    return load()

def task_count():
    return len(load())
