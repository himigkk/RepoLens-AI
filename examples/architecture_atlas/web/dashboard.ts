import {listTasks} from "./client";

export async function loadDashboard() {
  return listTasks();
}
