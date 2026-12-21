import { fail, redirect } from '@sveltejs/kit';
import { problemText, type Waiting } from '#lib/documents.ts';
import { t } from '#lib/i18n/index.ts';
import { api } from '#lib/server/api.ts';
import { saveCompany, type Company } from '#lib/server/company.ts';
import { sessionToken } from '#lib/server/cookies.ts';
import type { Action, Actions, PageServerLoad } from './$types.ts';

const NOTICES = { saved: 'add.saved', discarded: 'add.discarded', erased: 'add.erased' } as const;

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

/** Reads a document again that was entered before, or takes a document off the list. */
const act = (method: 'POST' | 'DELETE', end: string): Action => async (event) => {
	const id = Number((await event.request.formData()).get('id'));
	if (!Number.isSafeInteger(id)) return fail(400);
	const answer = await api<{ problem: string }>(event, method, `/drafts/${id}${end}`, { token: sessionToken(event.cookies) });
	if (!answer.ok && answer.status !== 404) return fail(answer.status, { problem: problemText(answer.data.problem) });
	redirect(303, '/add');
};

export const actions: Actions = { company: saveCompany, read: act('POST', '/read'), discard: act('DELETE', '') };
