import type { Quality } from '#lib/documents.ts';
import { api } from '#lib/server/api.ts';
import { sessionToken } from '#lib/server/cookies.ts';
import type { PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	const { data } = await api<Quality[]>(event, 'GET', '/quality', { token: sessionToken(event.cookies) });
	return { quality: data };
};
