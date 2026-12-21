import { fail, redirect, type RequestEvent } from '@sveltejs/kit';
import { problemText } from '#lib/documents.ts';
import { api } from './api.ts';
import { sessionToken } from './cookies.ts';

export interface Company {
	name: string;
	vat_number: string;
}

export async function saveCompany(event: RequestEvent) {
	const form = await event.request.formData();
	const [name, vat_number] = ['name', 'vat'].map((field) => String(form.get(field) ?? ''));
	const body = { name, vat_number };
	const answer = await api<{ problem?: string }>(event, 'PUT', '/company', { token: sessionToken(event.cookies), body });
	if (!answer.ok) {
		const field = answer.data.problem === 'name' ? 'name' : 'vat';
		return fail(422, { ...body, field, problem: problemText(answer.data.problem ?? 'invalid') });
	}
	redirect(303, event.url.pathname === '/settings' ? '/settings?saved' : '/add');
}
