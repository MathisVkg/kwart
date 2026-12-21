import assert from 'node:assert/strict';
import { test } from 'node:test';
import { formatAmount, formatDate, formatQuarter } from '../../web/src/lib/format.ts';

const plain = (text) => text.replaceAll('\u00a0', ' ');
const amount = (...args) => plain(formatAmount(...args));

test('amounts', () => {
	assert.equal(amount(123456), '€ 1.234,56');
	assert.equal(amount(0), '€ 0,00');
	assert.equal(amount(5), '€ 0,05');
	assert.equal(amount(99999), '€ 999,99');
	assert.equal(amount(100000), '€ 1.000,00');
	assert.equal(amount(123456789012), '€ 1.234.567.890,12');
});
test('amounts with a sign', () => {
	assert.equal(amount(-99015), '\u2212 € 990,15');
	assert.equal(amount(484000, { sign: 'always', symbol: false }), '+ 4.840,00');
	assert.equal(amount(-48000, { sign: 'always', symbol: false }), '\u2212 480,00');
	assert.equal(amount(0, { sign: 'always' }), '€ 0,00');
	assert.equal(amount(-0), '€ 0,00');
});
test('an amount never wraps, and is never a fraction', () => {
	assert.doesNotMatch(formatAmount(-123456), / /);
	for (const wrong of [1.5, NaN, Infinity, 2 ** 60]) assert.throws(() => formatAmount(wrong), RangeError);
});
test('dates', () => {
	assert.equal(formatDate('2026-12-31'), '31/12/2026');
	assert.equal(formatDate('2028-02-29'), '29/02/2028');
	for (const wrong of ['2026-02-29', '2026-13-01', '31/12/2026', '', '2026-1-1']) assert.throws(() => formatDate(wrong), RangeError);
});
test('quarters', () => {
	const found = ['01-01', '03-31', '04-01', '06-30', '07-01', '09-30', '10-01', '12-31'].map((d) => plain(formatQuarter(`2026-${d}`)));
	assert.deepEqual(found, ['Q1', 'Q1', 'Q2', 'Q2', 'Q3', 'Q3', 'Q4', 'Q4'].map((q) => `${q} 2026`));
});
