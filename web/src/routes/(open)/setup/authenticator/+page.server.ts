import { fail, redirect } from '@sveltejs/kit';
import { t } from '#lib/i18n/index.ts';
import { api } from '#lib/server/api.ts';
import { startSession, stepToken } from '#lib/server/cookies.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	const token = stepToken(event.cookies);
	const answer = await api<{ secret: string; qr: string[] }>(event, 'GET', '/setup/authenticator', { token });
	if (answer.ok) return { authenticator: answer.data };
	// Setup was just finished by this very request: the page shows the recovery codes instead.
	if (event.request.method === 'POST' && answer.status === 404) return { authenticator: null };
	redirect(303, answer.status === 404 ? '/sign-in' : '/setup?expired');
};

export const actions: Actions = {
	default: async (event) => {
		const form = await event.request.formData();
		const answer = await api<{ token: string; recovery_codes: string[] }>(event, 'POST', '/setup/authenticator', {
			token: stepToken(event.cookies),
			body: { code: String(form.get('code') ?? '').slice(0, 40) }
		});
		if (answer.status === 404) redirect(303, '/sign-in');
		if (answer.status === 410) redirect(303, '/setup?expired');
		if (!answer.ok) return fail(401, { problem: t('authenticator.wrong') });
		startSession(event.cookies, answer.data.token);
		return { recoveryCodes: answer.data.recovery_codes };
	}
};
