import { fail, redirect } from '@sveltejs/kit';
import { problemText, type Waiting } from '#lib/documents.ts';
import { t } from '#lib/i18n/index.ts';
import { api } from '#lib/server/api.ts';
import { saveCompany, type Company } from '#lib/server/company.ts';
import { sessionToken } from '#lib/server/cookies.ts';
import type { Action, Actions, PageServerLoad } from './$types.ts';

const NOTICES = { saved: 'add.saved', discarded: 'add.discarded', erased: 'add.erased', removed: 'add.removed' } as const;

export const load: PageServerLoad = async (event) => {
	const token = sessionToken(event.cookies);
	const [company, drafts] = await Promise.all([
		api<Company | null>(event, 'GET', '/company', { token }),
		api<Waiting[]>(event, 'GET', '/drafts', { token })
	]);
	const search = event.url.searchParams;
	const notice = (Object.keys(NOTICES) as (keyof typeof NOTICES)[]).find((name) => search.has(name));
	const saved = Number(search.get('saved'));
	return {
		company: company.data,
		drafts: drafts.data,
		notice: notice ? t(NOTICES[notice]) : null,
		saved: Number.isSafeInteger(saved) && saved > 0 ? saved : null
	};
};

/** Erases one document or several, also while they are being read. */
const remove: Action = async (event) => {
	const ids = (await event.request.formData()).getAll('id').map(Number);
	const right = ids.length && ids.every((id) => Number.isSafeInteger(id) && id > 0);
	const answer = right && (await api(event, 'POST', '/drafts/discard', { token: sessionToken(event.cookies), body: { ids } }));
	if (!answer || !answer.ok) return fail(400, { problem: problemText('invalid') });
	redirect(303, '/add?removed');
};

export const actions: Actions = { company: saveCompany, remove };
