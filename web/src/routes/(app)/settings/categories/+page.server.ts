import { error, fail, redirect } from '@sveltejs/kit';
import type { Choices } from '#lib/entries.ts';
import { parsePercent } from '#lib/format.ts';
import { call } from '#lib/server/entries.ts';
import type { Actions, PageServerLoad } from './$types.ts';

type Categories = Choices['categories'];

export const load: PageServerLoad = async (event) => {
	const { ok, data } = await call<Categories>(event, 'GET', '/categories');
	if (!ok) error(503);
	return { categories: data as Categories, saved: event.url.searchParams.has('saved') };
};

export const actions: Actions = {
	default: async (event) => {
		const form = await event.request.formData();
		const { data } = await call<Categories>(event, 'GET', '/categories');
		const typed = (data as Categories).map(({ key, deductible }) => ({ key, deductible, now: parsePercent(String(form.get(key) ?? '')) }));
		// All of them, or none.
		const wrong = typed.filter((one) => one.now === null).map((one) => one.key);
		if (wrong.length) return fail(422, { wrong });
		for (const { key, deductible, now } of typed) {
			if (now === deductible) continue;
			const { ok } = await call(event, 'PUT', `/categories/${key}`, { deductible: now });
			if (!ok) return fail(422, { wrong: [key] });
		}
		redirect(303, '/settings/categories?saved');
	}
};
