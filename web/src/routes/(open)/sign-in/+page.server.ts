import { fail, redirect } from '@sveltejs/kit';
import { t } from '#lib/i18n/index.ts';
import { api, type Refused } from '#lib/server/api.ts';
import { startStep } from '#lib/server/cookies.ts';
import { refusal } from '#lib/server/refused.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	if (event.locals.user) redirect(303, '/');
	const { data } = await api<{ needed: boolean }>(event, 'GET', '/setup');
	if (data.needed) redirect(303, '/setup');
	return { expired: event.url.searchParams.has('expired') ? t('signIn.expired') : null };
};

export const actions: Actions = {
	default: async (event) => {
		const form = await event.request.formData();
		const email = String(form.get('email') ?? '');
		const answer = await api<{ token: string } & Refused>(event, 'POST', '/sign-in', {
			body: { email, password: String(form.get('password') ?? '') }
		});
		if (!answer.ok) return fail(answer.status === 429 ? 429 : 401, { email, problem: refusal(answer, 'signIn.wrong') });
		startStep(event.cookies, answer.data.token);
		redirect(303, '/sign-in/code');
	}
};
