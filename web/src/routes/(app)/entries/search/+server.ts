import { error, json } from '@sveltejs/kit';
import { chosen, find } from '#lib/server/entries.ts';
import type { RequestHandler } from './$types.ts';

/** The search text comes in the body: an address ends up in logs and in the history. */
export const POST: RequestHandler = async (event) => {
	const body = await event.request.json().catch(() => null);
	if (typeof body?.search !== 'string' || body.search.length > 200) error(400);
	return json(await find(event, chosen(event.url.searchParams), body.search));
};
