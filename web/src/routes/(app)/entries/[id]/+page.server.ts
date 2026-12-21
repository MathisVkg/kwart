import { error } from '@sveltejs/kit';
import type { Entry } from '#lib/documents.ts';
import { api } from '#lib/server/api.ts';
import { sessionToken } from '#lib/server/cookies.ts';
import type { PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	if (!/^\d{1,9}$/.test(event.params.id)) error(404);
	const { ok, data } = await api<Entry>(event, 'GET', `/entries/${event.params.id}`, { token: sessionToken(event.cookies) });
	if (!ok) error(404);
	return { entry: data };
};
