import { error } from '@sveltejs/kit';
import { BASE, visitor } from '#lib/server/api.ts';
import { sessionToken } from '#lib/server/cookies.ts';
import type { RequestHandler } from './$types.ts';

/** The image of one page. The browser never gets the document itself. */
export const GET: RequestHandler = async (event) => {
	const { id, n } = event.params;
	if (!/^\d{1,9}$/.test(id) || !/^\d{1,2}$/.test(n)) error(404);
	const answer = await fetch(`${BASE}/drafts/${id}/pages/${n}${event.url.searchParams.has('large') ? '?large=true' : ''}`, {
		headers: visitor(event, sessionToken(event.cookies)),
		signal: AbortSignal.timeout(15_000)
	}).catch(() => error(503));
	if (!answer.ok) error(404);
	return new Response(answer.body, { headers: { 'content-type': 'image/jpeg' } });
};
