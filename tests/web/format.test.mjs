import assert from 'node:assert/strict';
import { test } from 'node:test';
import { share } from '../../web/src/lib/documents.ts';
import { formatAmount, formatDate, formatLongDate, formatPercent, formatQuarter, parseAmount, parseDate, parsePercent } from '../../web/src/lib/format.ts';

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
test('amounts as people type them', () => {
	const right = {
		'1.234,56': 123456, '1234.56': 123456, '1,234.56': 123456, '€ 12': 1200, '12,5': 1250, '0,05': 5, '1.234': 123400, '-3,10': -310,
		'\u2212 3,10': -310, '1 000,00': 100000, '-0': 0
	};
	for (const [text, cents] of Object.entries(right)) assert.equal(parseAmount(text), cents, text);
	for (const wrong of ['', 'abc', '1,234', '12,345,67', '1.23.4', '1e5', '12,', '99999999999999999']) assert.equal(parseAmount(wrong), null, wrong);
	for (const cents of [0, 5, 123456, 99999999, -310]) assert.equal(parseAmount(formatAmount(cents)), cents);
});
test('percentages', () => {
	assert.deepEqual([0, 600, 850, 1000, 2100, 10000].map(formatPercent), ['0%', '6%', '8,5%', '10%', '21%', '100%']);
	assert.deepEqual(['50', '8,5', '100 %', '101', '-1', 'x'].map(parsePercent), [5000, 850, 10000, null, null, null]);
});
test('dates as people type them', () => {
	const right = { '31/12/2026': '2026-12-31', '1/2/26': '2026-02-01', '01.02.2026': '2026-02-01', ' 2026-02-01 ': '2026-02-01' };
	for (const [text, iso] of Object.entries(right)) assert.equal(parseDate(text), iso, text);
	for (const wrong of ['31/02/2026', '12/31/2026', '', '1/2', 'tomorrow']) assert.equal(parseDate(wrong), null, wrong);
	assert.equal(formatLongDate('2027-01-14', 'en-GB'), '14 January 2027');
});
test('a share of an amount is rounded half up, both ways', () => {
	const shares = [[48000, 2100], [250, 2100], [-250, 2100], [1, 5000], [99999999999, 10000]].map((pair) => share(...pair));
	assert.deepEqual(shares, [10080, 53, -53, 1, 99999999999]);
});
