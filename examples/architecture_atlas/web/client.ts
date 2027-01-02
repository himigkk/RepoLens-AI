export async function listTasks() {
  const response = await fetch("/api/tasks");
  return response.json();
}
