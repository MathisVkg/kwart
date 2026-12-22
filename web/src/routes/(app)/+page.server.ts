import { error, redirect } from '@sveltejs/kit';
import type { Overview } from '#lib/overview.ts';
import { call } from '#lib/server/entries.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	const wanted = event.url.searchParams.get('quarter') ?? '';
	const { ok, data } = await call<Overview>(event, 'GET', `/overview${/^20\d\d-Q[1-4]$/.test(wanted) ? `?quarter=${wanted}` : ''}`);
	if (!ok) error(400);
	return { overview: data as Overview };
};

export const actions: Actions = {
	/** The VAT return is filed: its reminder goes away. */
	done: async (event) => {
		const quarter = String((await event.request.formData()).get('quarter'));
		if (!(await call(event, 'POST', '/overview/vat-return', { quarter })).ok) redirect(303, '/');
	}
};
