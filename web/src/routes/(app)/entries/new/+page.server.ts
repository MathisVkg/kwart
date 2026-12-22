import { fail, redirect } from '@sveltejs/kit';
import { problemText } from '#lib/documents.ts';
import { address, kept, type Choices } from '#lib/entries.ts';
import { periodOf } from '#lib/period.ts';
import { call, sent, today } from '#lib/server/entries.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => ({
	choices: (await call<Choices>(event, 'GET', '/entries/choices')).data,
	today: today(),
	back: address(kept(event.url.searchParams))
});

export const actions: Actions = {
	default: async (event) => {
		const body = await sent(event);
		const answer = await call<{ id: number }>(event, 'POST', '/entries', body);
		if (!answer.ok) return fail(answer.status, { problem: problemText(answer.data.problem ?? 'invalid'), duplicate: answer.data.duplicate });
		redirect(303, address({ period: periodOf(String(body.invoice_date), 'quarter').key }, { saved: answer.data.id }));
	}
};
