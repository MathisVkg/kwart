import { error, fail, redirect } from '@sveltejs/kit';
import { problemText, type Known, type Review } from '#lib/documents.ts';
import { api } from '#lib/server/api.ts';
import { today } from '#lib/server/entries.ts';
import { sessionToken } from '#lib/server/cookies.ts';
import type { Actions, PageServerLoad } from './$types.ts';

function path(id: string): string {
	if (!/^\d{1,9}$/.test(id)) error(404);
	return `/drafts/${id}`;
}

export const load: PageServerLoad = async (event) => {
	const answer = await api<Review>(event, 'GET', path(event.params.id), { token: sessionToken(event.cookies) });
	if (answer.status === 404) redirect(303, '/add?erased');
	if (!answer.ok) redirect(303, '/add');
	return { review: answer.data, today: today() };
};

export const actions: Actions = {
	save: async (event) => {
		const form = await event.request.formData();
		let body: unknown;
		try {
			body = JSON.parse(String(form.get('entry')));
		} catch {
			error(400);
		}
		const answer = await api<{ id: number; problem?: string; duplicate?: Known }>(event, 'POST', `${path(event.params.id)}/save`, {
			token: sessionToken(event.cookies), body
		});
		if (answer.ok) redirect(303, `/add?saved=${answer.data.id}`);
		if (answer.status === 404) redirect(303, '/add?erased');
		return fail(answer.status, { problem: problemText(answer.data.problem ?? 'invalid'), duplicate: answer.data.duplicate });
	},
	discard: async (event) => {
		const answer = await api(event, 'DELETE', path(event.params.id), { token: sessionToken(event.cookies) });
		redirect(303, answer.ok ? '/add?discarded' : '/add?erased');
	}
};
