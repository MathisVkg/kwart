import { fail, redirect } from '@sveltejs/kit';
import { parseDate } from '#lib/format.ts';
import { t } from '#lib/i18n/index.ts';
import { api } from '#lib/server/api.ts';
import { saveCompany, type Company } from '#lib/server/company.ts';
import { sessionToken } from '#lib/server/cookies.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	const { data } = await api<Company | null>(event, 'GET', '/company', { token: sessionToken(event.cookies) });
	return { company: data, saved: event.url.searchParams.has('saved'), started: event.url.searchParams.has('started'), email: event.locals.user?.email ?? '' };
};

export const actions: Actions = {
	company: saveCompany,
	start: async (event) => {
		const typed = String((await event.request.formData()).get('start') ?? '').trim();
		const start_date = typed ? parseDate(typed) : null;
		const refused = () => fail(422, { start: typed, startProblem: t('settings.startWrong') });
		if (typed && !start_date) return refused();
		const answer = await api(event, 'PUT', '/me/start-date', { token: sessionToken(event.cookies), body: { start_date } });
		if (!answer.ok) return refused();
		redirect(303, '/settings?started');
	}
};
