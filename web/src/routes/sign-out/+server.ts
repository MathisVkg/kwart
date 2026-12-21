import { redirect } from '@sveltejs/kit';
import { api } from '#lib/server/api.ts';
import { endSession, sessionToken } from '#lib/server/cookies.ts';
import type { RequestHandler } from './$types.ts';

export const POST: RequestHandler = async (event) => {
	const token = sessionToken(event.cookies);
	if (token) await api(event, 'POST', '/sign-out', { token });
	endSession(event.cookies);
	redirect(303, '/sign-in');
};
