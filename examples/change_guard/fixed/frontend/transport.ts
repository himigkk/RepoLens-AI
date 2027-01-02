export async function api(path: string, method: string, body: unknown) {
  return fetch('/api' + path, { method, body: JSON.stringify(body) });
}
