import { api } from './transport';
export function createTask(title: string) {
  return api('/tasks', 'POST', { title });
}
