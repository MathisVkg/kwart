import { fail, redirect } from '@sveltejs/kit';
import { api, type Refused } from '#lib/server/api.ts';
import { startSession, stepToken } from '#lib/server/cookies.ts';
import { refusal } from '#lib/server/refused.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = ({ locals, cookies, url }) => {
	if (locals.user) redirect(303, '/');
	if (!stepToken(cookies)) redirect(303, '/sign-in');
	return { recovery: url.searchParams.has('recovery') };
};

export const actions: Actions = {
	default: async (event) => {
		const form = await event.request.formData();
		const answer = await api<{ token: string } & Refused>(event, 'POST', '/sign-in/code', {
			token: stepToken(event.cookies),
			body: { code: String(form.get('code') ?? '').slice(0, 40) }
		});
		if (answer.status === 410) redirect(303, '/sign-in?expired');
		if (!answer.ok) return fail(answer.status === 429 ? 429 : 401, { problem: refusal(answer, 'code.wrong') });
		startSession(event.cookies, answer.data.token);
		redirect(303, '/');
	}
};
