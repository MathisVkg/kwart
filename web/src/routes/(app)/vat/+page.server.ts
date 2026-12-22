import { error, redirect } from '@sveltejs/kit';
import { call } from '#lib/server/entries.ts';
import type { VatPage } from '#lib/vat.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	const wanted = event.url.searchParams.get('quarter') ?? '';
	const { ok, data } = await call<VatPage>(event, 'GET', `/vat${/^20\d\d-Q[1-4]$/.test(wanted) ? `?quarter=${wanted}` : ''}`);
	if (!ok) error(400);
	return { vat: data as VatPage };
};

export const actions: Actions = {
	/** Hides a hint, until its entry changes. */
	right: async (event) => {
		const form = await event.request.formData();
		if (!(await call(event, 'POST', '/vat/looks-right', { entry: Number(form.get('entry')), hint: form.get('hint') })).ok) redirect(303, '/vat');
	}
};
