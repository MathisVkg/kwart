import { error, fail, redirect, type RequestEvent } from '@sveltejs/kit';
import { problemText, type Known } from '#lib/documents.ts';
import { address, kept, SHOWS, type Entry, type List, type Show } from '#lib/entries.ts';
import { fold, searchedTotal } from '#lib/format.ts';
import { categoryName } from '#lib/i18n/index.ts';
import { parsePeriod, periodOf } from '#lib/period.ts';
import { SECTIONS } from '#lib/vat.ts';
import { api } from './api.ts';
import { sessionToken } from './cookies.ts';

/** Today in Belgium, as `2026-12-31`. */
export const today = () => new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Brussels' }).format(new Date());

export function numbered(id: unknown): string {
	if (!/^\d{1,9}$/.test(String(id))) error(404);
	return `/entries/${id}`;
}

export const call = <T>(event: RequestEvent, method: 'GET' | 'POST' | 'PUT' | 'DELETE', path: string, body?: unknown) =>
	api<T & { problem?: string; duplicate?: Known }>(event, method, path, { token: sessionToken(event.cookies), body });

/** Period and filters of the list, as they stand in the address. */
export function chosen(params: URLSearchParams) {
	const show = params.get('show') as Show;
	return {
		period: parsePeriod(params.get('period'), today()),
		show: SHOWS.includes(show) ? show : ('all' as const),
		category: params.get('category')?.slice(0, 50) || null,
		no_vat: SECTIONS.find((one) => one === params.get('no_vat')) ?? null
	};
}

export async function find(event: RequestEvent, { period, show, category, no_vat }: ReturnType<typeof chosen>, search = ''): Promise<List> {
	const text = fold(search);
	const about = { start: period.start, end: period.end, show, category, no_vat, search };
	const { ok, data } = await call<List>(event, 'POST', '/entries/find', about);
	if (!ok) error(400);
	if (!text) return data;
	// The categories are translated here, so their names are compared here.
	const search_categories = data.categories.filter((key) => fold(categoryName(key)).includes(text));
	const search_total = searchedTotal(search);
	if (!search_categories.length && !search_total) return data;
	return (await call<List>(event, 'POST', '/entries/find', { ...about, search_categories, search_total })).data;
}

/** The form action behind "Mark as paid", and its undo when there is no date. */
export async function markPaid(event: RequestEvent) {
	const form = await event.request.formData();
	const answer = await call(event, 'PUT', `${numbered(form.get('id'))}/paid`, { paid_date: form.get('date') || null });
	if (answer.status === 404) redirect(303, '/entries');
	if (!answer.ok) return fail(answer.status, { problem: problemText(answer.data.problem ?? 'invalid') });
}

/** Deletes at once, from the list. The list then says so, with "Undo". */
export async function remove(event: RequestEvent) {
	const form = await event.request.formData();
	const { ok } = await call(event, 'DELETE', numbered(form.get('id')));
	const { period, show, category, no_vat, vat } = kept(new URLSearchParams(String(form.get('list') ?? '')));
	redirect(303, address({ period: period ?? vat, show, category, no_vat }, ok ? { deleted: Number(form.get('id')) } : {}));
}

/** Brings a deleted entry back, and shows it in the list. */
export async function restore(event: RequestEvent) {
	const form = await event.request.formData();
	const id = Number(form.get('id'));
	const path = numbered(form.get('id'));
	const answer = await call(event, 'POST', `${path}/restore`, { duplicate_ok: form.has('duplicate_ok') });
	if (!answer.ok) return fail(answer.status, { restoring: id, problem: problemText(answer.data.problem ?? 'erased'), duplicate: answer.data.duplicate });
	const { data } = await call<Entry>(event, 'GET', path);
	redirect(303, address({ period: periodOf(data.invoice_date, 'quarter').key }, { restored: id }));
}

/** The values of the form, as the browser sends them. The API checks them. */
export async function sent(event: RequestEvent): Promise<Record<string, unknown>> {
	try {
		return JSON.parse(String((await event.request.formData()).get('entry')));
	} catch {
		error(400);
	}
}
