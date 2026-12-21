import { error, type RequestEvent } from '@sveltejs/kit';

const BASE = process.env.KWART_API_URL ?? 'http://127.0.0.1:8000';

export interface Answer<T> {
	status: number;
	ok: boolean;
	data: T;
}

export interface Refused {
	detail?: { outcome: 'wrong' | 'wait' | 'expired'; wait: number };
}

/** Calls the API from the server side. The browser never does. */
export async function api<T = unknown>(
	event: RequestEvent,
	method: 'GET' | 'POST' | 'PUT',
	path: string,
	{ token, body }: { token?: string; body?: unknown } = {}
): Promise<Answer<T>> {
	let response: Response;
	try {
		response = await fetch(BASE + path, {
			method,
			headers: {
				'content-type': 'application/json',
				'x-client-ip': event.getClientAddress(),
				...(token ? { authorization: `Bearer ${token}` } : {})
			},
			body: body === undefined ? undefined : JSON.stringify(body),
			signal: AbortSignal.timeout(15_000)
		});
	} catch {
		error(503);
	}
	if (response.status >= 500) error(503);
	const data = response.status === 204 ? null : await response.json().catch(() => null);
	return { status: response.status, ok: response.ok, data: data as T };
}
