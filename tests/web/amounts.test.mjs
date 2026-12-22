import assert from 'node:assert/strict';
import { test } from 'node:test';
import { advice, solve, summary, summaryRows, withoutVat } from '../../web/src/lib/amounts.ts';

const typed = (...names) => ({ net: names.includes('net'), vat: names.includes('vat'), total: names.includes('total') });
const given = (net, vat, total) => ({ net, vat, total });

test('a total gives the net and the VAT', () => {
	assert.deepEqual(solve(given(null, null, 49900), 2100, typed('total')), given(41240, 8660, 49900));
	for (const [total, rate, net] of [[12100, 2100, 10000], [100, 2100, 83], [1, 2100, 1], [10600, 600, 10000], [999, 1200, 892], [5000, 0, 5000], [0, 2100, 0]]) {
		assert.deepEqual(solve(given(null, null, total), rate, typed('total')), given(net, total - net, total), `${total} at ${rate}`);
	}
	assert.equal(withoutVat(-49900, 2100), -41240);
});
test('a net amount gives the VAT and the total', () => {
	assert.deepEqual(solve(given(41240, null, null), 2100, typed('net')), given(41240, 8660, 49900));
	assert.deepEqual(solve(given(250, null, null), 2100, typed('net')), given(250, 53, 303)); // 52,5 cents: up
});
test('always adds up to the total, for every cent up to 50 euros', () => {
	for (const rate of [0, 600, 1200, 2100]) for (let total = 0; total <= 5000; total++) {
		const found = solve(given(null, null, total), rate, typed('total'));
		assert.equal(found.net + found.vat, total);
		assert.equal(advice(found, rate, typed('total')), null, `${total} at ${rate}`);
	}
});
test('typed amounts are never replaced', () => {
	// The VAT of the document is a cent off: the net follows, or the total.
	assert.deepEqual(solve(given(41240, 8661, 49900), 2100, typed('vat', 'total')), given(41239, 8661, 49900));
	assert.deepEqual(solve(given(41240, 8659, 49900), 2100, typed('net', 'vat')), given(41240, 8659, 49899));
	assert.deepEqual(solve(given(10000, null, 12000), 2100, typed('net', 'total')), given(10000, 2000, 12000));
	assert.deepEqual(solve(given(10000, 2000, 13000), 2100, typed('net', 'vat', 'total')), given(10000, 2000, 13000));
});
test('what is typed and cannot be right is said, not changed', () => {
	assert.deepEqual(advice(given(10000, 2000, 13000), 2100, typed('net', 'vat', 'total')), { kind: 'sum', expected: 12000 });
	assert.deepEqual(advice(given(10000, 2000, 12000), 2100, typed('net', 'vat')), { kind: 'vat', expected: 2100 });
	assert.deepEqual(advice(given(10000, 2000, 12000), 2100, typed('net', 'total')), { kind: 'split', expected: 2100 });
	assert.equal(advice(given(10000, 2102, 12102), 2100, typed('net', 'vat')), null); // a few cents
	assert.equal(advice(given(10000, null, null), 2100, typed('net')), null);
});

const line = (net, rate, vat, deductible) => ({ net, rate, vat, deductible });
test('the summary, for every case of the spec', () => {
	// Belgian VAT, half deductible: the example of the task.
	assert.deepEqual(summary('out', 'belgium', [line(41240, 2100, 8660, 5000)]), { total: 49900, net: 41240, vat: 8660, due: 0, back: 4330, cost: 45570 });
	// Several rates, each with its own part.
	assert.deepEqual(summary('out', 'belgium', [line(10000, 2100, 2100, 10000), line(5000, 600, 300, 5000), line(1000, 0, 0, 10000)]),
		{ total: 18400, net: 16000, vat: 2400, due: 0, back: 2250, cost: 16150 });
	// Reverse charge and outside the EU: due and deducted at once.
	for (const treatment of ['reverse_charge_eu', 'outside_eu']) {
		assert.deepEqual(summary('out', treatment, [line(48000, 2100, 0, 10000)]), { total: 48000, net: 48000, vat: 0, due: 10080, back: 10080, cost: 48000 });
		assert.deepEqual(summary('out', treatment, [line(48000, 2100, 0, 5000)]), { total: 48000, net: 48000, vat: 0, due: 10080, back: 5040, cost: 53040 });
	}
	// Exempt: nothing back, also when VAT was charged.
	assert.deepEqual(summary('out', 'exempt', [line(30000, 0, 0, 10000)]), { total: 30000, net: 30000, vat: 0, due: 0, back: 0, cost: 30000 });
	assert.equal(summary('out', 'exempt', [line(10000, 2100, 2100, 10000)]).cost, 12100);
	// Money in.
	const income = summary('in', 'belgium', [line(400000, 2100, 84000, 0)]);
	assert.deepEqual([income.total, income.vat, income.net, income.back], [484000, 84000, 400000, 0]);
	// A credit note gives everything back.
	assert.deepEqual(summary('out', 'belgium', [line(-41240, 2100, -8660, 5000)]), { total: -49900, net: -41240, vat: -8660, due: 0, back: -4330, cost: -45570 });
});
test('the form and the page of an entry show the same summary', () => {
	const lines = [{ net: 41240, rate: 2100, vat: 8660, deductible: 5000 }];
	const rows = (direction, treatment) => summaryRows(direction, treatment, summary(direction, treatment, lines));
	assert.deepEqual(rows('out', 'belgium'), [['back', 4330], ['cost', 45570]]);
	assert.deepEqual(rows('out', 'exempt'), [['cost', 49900]]);
	assert.deepEqual(rows('in', 'belgium'), [['charged', -8660], ['yours', 41240]]);
	assert.deepEqual(rows('out', 'outside_eu').map(([name]) => name), ['owed', 'back', 'cost']);
	const credit = [{ net: -41240, rate: 2100, vat: -8660, deductible: 5000 }];   // stored as negative amounts
	assert.deepEqual(summaryRows('out', 'belgium', summary('out', 'belgium', credit)), [['back', -4330], ['cost', -45570]]);
});
