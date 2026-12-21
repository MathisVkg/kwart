import { error, fail, redirect } from '@sveltejs/kit';
import { t } from '#lib/i18n/index.ts';
import { api } from '#lib/server/api.ts';
import { startStep } from '#lib/server/cookies.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	const { data } = await api<{ needed: boolean }>(event, 'GET', '/setup');
	if (!data.needed) error(404);
	return { expired: event.url.searchParams.has('expired') ? t('setup.expired') : null };
};

export const actions: Actions = {
	default: async (event) => {
		const form = await event.request.formData();
		const [email, password, repeat] = ['email', 'password', 'repeat'].map((name) => String(form.get(name) ?? ''));
		if (!/^\s*[^@\s]+@[^@\s]+\s*$/.test(email)) return fail(422, { email, field: 'email', problem: t('setup.email') });
		if (password !== repeat) return fail(422, { email, field: 'repeat', problem: t('setup.mismatch') });
		const answer = await api<{ token: string }>(event, 'POST', '/setup', { body: { email, password } });
		if (answer.status === 422) return fail(422, { email, field: 'password', problem: t('setup.length') });
		if (!answer.ok) error(404);
		startStep(event.cookies, answer.data.token);
		redirect(303, '/setup/authenticator');
	}
};
