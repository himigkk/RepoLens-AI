# Deliberate source-only import cycle for the Atlas example.
from services.tasks import task_count

def note():
    return task_count()
