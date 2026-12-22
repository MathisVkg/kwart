// The same cases as the API (tests/api/test_overview.py): what the form shows before saving is what the overview counts after.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { share, summary, summaryRows } from '../../web/src/lib/amounts.ts';
import { formatDayMonth } from '../../web/src/lib/format.ts';
import { openSections, signedVat, vatAddress, vatWords } from '../../web/src/lib/vat.ts';

const cases = JSON.parse(readFileSync(new URL('../api/vat-cases.json', import.meta.url), 'utf8'));
/** What the summary panel shows, under the names of the shared cases. */
function shown({ direction, treatment, lines }) {
	const all = summary(direction, treatment, lines.map(([net, rate, vat, deductible]) => ({ net, rate, vat, deductible })));
	const rows = Object.fromEntries(summaryRows(direction, treatment, all));
	return { total: all.total, due: rows.aside ?? rows.due ?? 0, deducted: rows.back ?? rows.deducted ?? 0 };
}

test('every treatment, as in the API', () => {
	assert.ok(cases.entries.length > 20);
	for (const { name, total, due, deducted, ...one } of cases.entries) {
		const found = shown(one);
		for (const [key, value] of Object.entries({ total, due, deducted })) assert.equal(found[key], value, `${name}: ${key}`);
	}
});
test('both reference cases, to the cent', () => {
	for (const { name, entries, expected } of cases.quarters) {
		const sum = (which, value) => entries.filter(which).reduce((all, one) => all + shown(one)[value], 0);
		const estimate = sum(() => true, 'due') - sum(() => true, 'deducted');
		assert.equal(sum((one) => one.direction === 'in', 'total'), expected.in, name);
		assert.equal(sum((one) => one.direction === 'out', 'total'), expected.out, name);
		assert.equal(estimate, expected.vat_estimate, name);
		assert.equal(expected.in - expected.out - estimate, expected.kept, name);
	}
});
test('halves go away from zero, for every amount and rate', () => {
	for (const bp of [0, 1, 600, 1200, 2100, 3333, 5000, 7500, 9999, 10000]) for (let cents = 0; cents <= 3000; cents++) {
		const [exact, whole] = [BigInt(cents) * BigInt(bp), 10000n];
		const expected = Number(exact / whole + (exact % whole * 2n >= whole ? 1n : 0n));
		assert.equal(share(cents, bp), expected, `${cents} x ${bp}`);
		assert.equal(share(-cents, bp) + expected, 0, `-${cents} x ${bp}`);
	}
});
test('one sign everywhere, and the words that go with it', () => {
	const plain = (text) => text.replace(/\u00a0/g, ' ');
	assert.deepEqual([1445, -152985, 0, 123456789, -123456789].map((cents) => `${plain(signedVat(cents))} ${vatWords(cents)}`), [
		'+ € 14,45 in your favour', '− € 1.529,85 to pay', '€ 0,00 nothing to pay', '+ € 1.234.567,89 in your favour', '− € 1.234.567,89 to pay']);
	assert.equal(formatDayMonth('2027-01-25', 'en-GB'), '25 January');
});
test('the address of the VAT page keeps what is open', () => {
	assert.equal(vatAddress(null), '/vat');
	assert.equal(vatAddress('2026-Q4', ['charged', 'reverse'], 'charged-12'), '/vat?quarter=2026-Q4&open=charged.reverse#charged-12');
	assert.deepEqual([openSections(null), openSections('deductible.charged.x')], [[], ['charged', 'deductible']]);
});
