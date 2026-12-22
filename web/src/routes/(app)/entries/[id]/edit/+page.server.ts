import { error, fail, redirect } from '@sveltejs/kit';
import { problemText } from '#lib/documents.ts';
import { address, kept, type Choices, type Entry } from '#lib/entries.ts';
import { call, numbered, sent, today } from '#lib/server/entries.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	const path = numbered(event.params.id);
	const [entry, choices] = await Promise.all([call<Entry>(event, 'GET', path), call<Choices>(event, 'GET', '/entries/choices')]);
	if (!entry.ok) error(404);
	return { entry: entry.data as Entry, choices: choices.data, today: today(), back: address(kept(event.url.searchParams), {}, path) };
};

export const actions: Actions = {
	default: async (event) => {
		const path = numbered(event.params.id);
		const answer = await call(event, 'PUT', path, await sent(event));
		if (answer.status === 404) redirect(303, '/entries');
		if (!answer.ok) return fail(answer.status, { problem: problemText(answer.data.problem ?? 'invalid'), duplicate: answer.data.duplicate });
		redirect(303, address(kept(event.url.searchParams), { changed: 1 }, path));
	}
};
