// The one place the UI writes (ADR-0028, ADR-0032): a POST with the session's CSRF token. tests/readonly.test.ts
// limits who may call it and with which paths. No path here places, changes or cancels a trade.

export async function post<T>(path: string, body?: unknown): Promise<T> {
  const me = await fetch("/api/auth/me", { credentials: "same-origin" });
  if (!me.ok) throw new Error(`sign in again (${me.status})`);
  const { csrf_token } = (await me.json()) as { csrf_token: string };
  const res = await fetch(`/api${path}`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-CSRF-Token": csrf_token, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`${res.status} ${(await res.text()).slice(0, 300)}`);
  return (await res.json()) as T;
}
