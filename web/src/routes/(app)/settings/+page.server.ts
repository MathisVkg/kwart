import { api } from '#lib/server/api.ts';
import { saveCompany, type Company } from '#lib/server/company.ts';
import { sessionToken } from '#lib/server/cookies.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	const { data } = await api<Company | null>(event, 'GET', '/company', { token: sessionToken(event.cookies) });
	return { company: data, saved: event.url.searchParams.has('saved'), email: event.locals.user?.email ?? '' };
};

export const actions: Actions = { default: saveCompany };
