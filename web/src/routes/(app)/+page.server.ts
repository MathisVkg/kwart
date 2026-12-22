import { api } from '#lib/server/api.ts';
import { sessionToken } from '#lib/server/cookies.ts';
import type { PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	const { data } = await api<{ count: number }>(event, 'GET', '/entries/count', { token: sessionToken(event.cookies) });
	return { count: data.count };
};
