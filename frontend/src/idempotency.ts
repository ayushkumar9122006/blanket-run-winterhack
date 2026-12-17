// One Idempotency-Key per action. If the answer never arrives (network failure) or is a 5xx, the change may
// already be saved, so the same action is sent again with the same key and the server counts it once.
// After any other answer (2xx or 4xx) the server has decided, so the next try is a new action with a new key.

export type KeyBook = Map<string, string>;

/** The same method, path and body is the same action. A different number or a different load is a new one. */
export const actionId = (method: string, path: string, body?: unknown) => `${method} ${path} ${JSON.stringify(body ?? null)}`;

export async function sendWithKey<T extends { status: number }>(
  book: KeyBook, action: string, newKey: () => string, send: (key: string) => Promise<T>,
): Promise<T> {
  const key = book.get(action) ?? newKey();
  book.set(action, key);
  const reply = await send(key); // a network failure throws here, and the key stays in the book
  if (reply.status < 500) book.delete(action);
  return reply;
}
