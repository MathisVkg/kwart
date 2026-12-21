import { error, json } from '@sveltejs/kit';
import { MAX_BYTES } from '#lib/documents.ts';
import { BASE, visitor } from '#lib/server/api.ts';
import { sessionToken } from '#lib/server/cookies.ts';
import type { RequestHandler } from './$types.ts';

/** Passes one document on to the API while it arrives. Nothing of it is kept here. */
export const POST: RequestHandler = async (event) => {
	const { request } = event;
	if (Number(request.headers.get('content-length')) > MAX_BYTES) return json({ problem: 'size' }, { status: 413 });
	if (!request.body) return json({ problem: 'type' }, { status: 422 });
	let answer: Response;
	try {
		answer = await fetch(`${BASE}/drafts`, {
			method: 'POST',
			headers: {
				...visitor(event, sessionToken(event.cookies)),
				'content-type': 'application/octet-stream',
				'x-file-name': (request.headers.get('x-file-name') ?? '').slice(0, 2000)
			},
			body: request.body,
			duplex: 'half',
			signal: AbortSignal.timeout(5 * 60_000)
		} as RequestInit);
	} catch {
		error(503);
	}
	if (answer.status >= 500) error(503);
	return json(await answer.json(), { status: answer.status });
};
