import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { translate } from '../../web/src/lib/i18n/translate.ts';

const en = JSON.parse(readFileSync(new URL('../../web/src/lib/i18n/en.json', import.meta.url), 'utf8'));

test('a missing text falls back to English and is reported', () => {
	const missing = [];
	const french = { nav: { entries: 'Écritures' } };
	const t = (key, params) => translate(french, en, key, params, (k) => missing.push(k));
	assert.equal(t('nav.entries'), 'Écritures');
	assert.equal(t('nav.overview'), 'Overview');
	assert.equal(t('nav.nothing'), 'nav.nothing');
	assert.equal(t('nav'), 'nav');
	assert.deepEqual(missing, ['nav.overview', 'nav.nothing', 'nav']);
});
test('values are filled in, unknown ones stay visible', () => {
	assert.equal(translate(en, en, 'signIn.wait', { time: '30 seconds' }), 'Too many attempts. Try again in 30 seconds.');
	assert.equal(translate(en, en, 'signIn.wait'), 'Too many attempts. Try again in {time}.');
});
test('every seeded category has a name', () => {
	const migration = readFileSync(new URL('../../api/migrations/versions/0001_foundation.py', import.meta.url), 'utf8');
	const keys = [...migration.matchAll(/^    "(\w+)": \d+,/gm)].map((m) => m[1]);
	assert.ok(keys.length >= 8);
	assert.deepEqual(keys.toSorted(), Object.keys(en.categories).toSorted());
});
test('everything the API can answer has a text', () => {
	const source = (file) => readFileSync(new URL(`../../api/kwart/${file}.py`, import.meta.url), 'utf8');
	const [job, jobs, app, documents, entries] = ['job', 'jobs', 'app', 'documents', 'entries'].map(source);
	const values = (text, name) => [...text.match(new RegExp(`${name} = \\{([^}]*)\\}`))[1].matchAll(/: "(\w+)"/g)].map((m) => m[1]);
	const problems = [job, jobs, app, documents, entries].flatMap((text) =>
		[...text.matchAll(/(?:Problem|Refused)\("(\w+)"|"?problem"?[:=] ?"(\w+)"/g)].map((m) => m[1] ?? m[2]));
	const readErrors = values(job, '_READ_ERRORS'), reasons = values(job, '_REASONS');
	assert.ok(new Set(problems).size > 15 && readErrors.length > 8 && reasons.length > 20);
	for (const key of [...problems, ...readErrors]) assert.ok(en.problems[key], `problems.${key}`);
	for (const key of [...reasons, 'line', 'unsure', 'no_vat', 'own_first']) assert.ok(en.reasons[key], `reasons.${key}`);
	const fields = [...documents.match(/^FIELDS = \(([^)]*)\)/m)[1].matchAll(/"(\w+)"/g)].map((m) => m[1]);
	assert.ok(fields.length > 8);
	for (const field of fields) assert.ok(en.fields[field], `fields.${field}`);
});
test('everything that can go wrong with a backup has a text', () => {
	const words = readFileSync(new URL('../../api/kwart/backup/__init__.py', import.meta.url), 'utf8').match(/WORDS = \{([^]*?)\n\}/)[1];
	const keys = [...words.matchAll(/^    "(\w+)":/gm)].map((m) => m[1]);
	const onlyWhenRestoring = ['field_key', 'hash_key', 'newer'];   // said by the command, never by the interface
	assert.deepEqual(keys.filter((key) => !onlyWhenRestoring.includes(key)).toSorted(), Object.keys(en.backupProblems).toSorted());
	const models = readFileSync(new URL('../../api/kwart/models.py', import.meta.url), 'utf8');
	const values = (name) => [...models.match(new RegExp(`^${name} = \\((.*)\\)`, 'm'))[1].matchAll(/"(\w+)"/g)].map((m) => m[1]).toSorted();
	assert.deepEqual(values('RUN_REASONS'), Object.keys(en.backups.reasons).toSorted());
	assert.deepEqual(values('RUN_STATES'), Object.keys(en.backups.here).toSorted());
	assert.deepEqual([...values('NAS_STATES'), 'none'].toSorted(), Object.keys(en.backups.there).toSorted());
});
