export class Problem extends Error {
  constructor(
    public status: number,
    text: string,
  ) {
    super(text)
  }
}

export async function post<T>(path: string, body: unknown): Promise<T> {
  const reply = await fetch(`/api/public/${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).catch(() => {
    throw new Problem(0, 'No connection. Try again.')
  })
  if (reply.ok) return reply.json()
  if (reply.status === 429) throw new Problem(429, 'Too many tries from here. Wait a minute and try again.')
  throw new Problem(reply.status, (await reply.json().catch(() => null))?.detail ?? 'That did not go through. Try again.')
}

export const text = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong. Try again.')
