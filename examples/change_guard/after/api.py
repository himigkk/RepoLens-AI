from fastapi import FastAPI
from service import create_task

app = FastAPI()

@app.post("/api/tasks")
def task_endpoint(title: str):
    return create_task(title)
