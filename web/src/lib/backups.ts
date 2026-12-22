// What the settings show about the backups.
import { t, type Key } from '#lib/i18n/index.ts';

export type BackupWarning = 'old' | 'never' | 'check';

export interface Run {
	id: number;
	kind: 'backup' | 'check';
	reason: 'night' | 'start' | 'asked' | 'retry' | 'restore' | 'week';
	/** Of the copy on this server, or of the check. */
	state: 'asked' | 'running' | 'done' | 'failed';
	at: string;
	size: number | null;
	/** Null when it isn't meant for the NAS. */
	nas: 'waiting' | 'done' | 'missed' | null;
	problem: string | null;
}

export interface Backups {
	here: string | null;
	nas: string | null;
	check: { at: string; state: 'done' | 'failed' } | null;
	busy: boolean;
	/** The service doesn't answer. */
	silent: boolean;
	runs: Run[];
}

/** What went wrong, and that Kwart goes on trying when it does. */
export function runProblem(run: Run): string | null {
	if (!run.problem) return null;
	const again = run.kind === 'backup' && (run.nas === 'waiting' || (run.state === 'failed' && run.problem !== 'interrupted'));
	return [t(`backupProblems.${run.problem}` as Key), again && t('backups.again')].filter(Boolean).join(' ');
}

/** In words, so colour is never the only signal. */
export function onServer(run: Run): string {
	return run.kind === 'check' ? '' : t(`backups.here.${run.state}`);
}

export function onNas(run: Run): string {
	if (run.kind === 'check') return t(`backups.checked.${run.state}`);
	if (run.state !== 'done') return '';
	return t(`backups.there.${run.nas ?? 'none'}`);
}
