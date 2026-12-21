import { duration, t, type Key } from '#lib/i18n/index.ts';
import type { Answer, Refused } from './api.ts';

/** The message for a refused attempt. It never says whether the email or the password was wrong. */
export function refusal(answer: Answer<Refused>, wrong: Key): string {
	const detail = answer.data?.detail;
	return detail?.outcome === 'wait' ? t('signIn.wait', { time: duration(detail.wait) }) : t(wrong);
}
