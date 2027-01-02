from fastapi import FastAPI
from services.tasks import list_tasks

app = FastAPI()

@app.get("/api/tasks")
def task_endpoint():
    return list_tasks()
