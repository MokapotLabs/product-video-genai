// Small, bounded HTTP helpers built on fetch (no redirects, explicit timeouts).
export const DEFAULT_LIMIT = 4_194_304;

export class HttpError extends Error {
  readonly status: number;

  constructor(message: string, status = 0, options?: ErrorOptions) {
    super(message, options);
    this.name = 'HttpError';
    this.status = status;
  }
}

export async function request(url: string, body: string | null, headers: Record<string, string>,
  timeoutSeconds: number, limit = DEFAULT_LIMIT): Promise<Buffer> {
  let reply: Response;
  try {
    reply = await fetch(url, {
      method: body === null ? 'GET' : 'POST',
      headers,
      body,
      redirect: 'manual',
      signal: AbortSignal.timeout(timeoutSeconds * 1000),
    });
  } catch (error) {
    const reason = error instanceof Error ? (error.cause instanceof Error ? error.cause.message : error.message) : String(error);
    throw new HttpError(`Network request failed (${reason}).`, 0, { cause: error });
  }
  if (reply.status < 200 || reply.status >= 300) {
    await reply.body?.cancel();
    throw new HttpError(`HTTP request failed (${reply.status}).`, reply.status);
  }
  const chunks: Buffer[] = [];
  let size = 0;
  if (reply.body) {
    for await (const chunk of reply.body) {
      size += chunk.byteLength;
      if (size > limit) {
        throw new HttpError('Network request failed (response too large).');
      }
      chunks.push(Buffer.from(chunk));
    }
  }
  return Buffer.concat(chunks);
}

export async function postJson(url: string, body: unknown, headers: Record<string, string> = {},
  timeoutSeconds = 30): Promise<Record<string, unknown>> {
  const raw = await request(url, JSON.stringify(body), { 'Content-Type': 'application/json', ...headers }, timeoutSeconds);
  const data: unknown = JSON.parse(raw.toString('utf8'));
  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
    throw new HttpError('Expected an HTTP JSON object.');
  }
  return data as Record<string, unknown>;
}
