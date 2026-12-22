import assert from 'node:assert/strict';
import { test } from 'node:test';
import { address, near, paymentText, signed } from '../../web/src/lib/entries.ts';
import { fold, searchedTotal } from '../../web/src/lib/format.ts';
import { beside, parsePeriod, periodOf, resize } from '../../web/src/lib/period.ts';

const today = '2026-12-22';
const days = ({ start, end }) => [start, end];

test('first and last days', () => {
	for (const [key, ...limits] of [
		['2026-Q3', '2026-07-01', '2026-09-30'], ['2026-Q4', '2026-10-01', '2026-12-31'], ['2027-Q1', '2027-01-01', '2027-03-31'],
		['2026-02', '2026-02-01', '2026-02-28'], ['2028-02', '2028-02-01', '2028-02-29'], ['2026-12', '2026-12-01', '2026-12-31'], ['2026', '2026-01-01', '2026-12-31']
	]) {
		const period = parsePeriod(key, today);
		assert.deepEqual([period.key, ...days(period)], [key, ...limits]);
	}
	assert.deepEqual(days(parsePeriod('all', today)), [null, null]);
});
test('a day belongs to one quarter', () => {
	assert.deepEqual(['2026-09-30', '2026-10-01', '2026-12-31', '2027-01-01'].map((day) => periodOf(day, 'quarter').key), ['2026-Q3', '2026-Q4', '2026-Q4', '2027-Q1']);
});
test('anything else is the current quarter', () => {
	for (const key of [null, '', '2026-Q5', '2026-13', '2026-00', '1999', 'x', '2026-Q4 ', '20266']) assert.equal(parsePeriod(key, today).key, '2026-Q4', key);
});
test('previous and next, over a new year', () => {
	const step = (key, by) => beside(parsePeriod(key, today), by)?.key;
	assert.deepEqual([step('2026-Q4', 1), step('2027-Q1', -1), step('2026-12', 1), step('2027-01', -1), step('2026', 1)], ['2027-Q1', '2026-Q4', '2027-01', '2026-12', '2027']);
	assert.deepEqual([step('all', 1), step('2000', -1), step('2099-12', 1)], [undefined, undefined, undefined]);
});
test('another length stays around the same time', () => {
	const to = (key, unit) => resize(parsePeriod(key, today), unit, today).key;
	assert.deepEqual([to('2026-Q4', 'month'), to('2026-Q2', 'month'), to('2025', 'quarter'), to('all', 'year'), to('2026-Q4', 'all')], ['2026-12', '2026-06', '2025-Q4', '2026', 'all']);
});
test('what a search text can mean as a total', () => {
	for (const text of ['1.234,56', '1234,56', '1234.56', '€ 1.234,56', '-1234,56', '+ 1.234,56']) assert.deepEqual(searchedTotal(text), [123456, 123456], text);
	assert.deepEqual([searchedTotal('1234'), searchedTotal('1.234'), searchedTotal('12,5'), searchedTotal('abc')], [[123400, 123499], [123400, 123499], [1250, 1250], null]);
	assert.equal(fold('  Café  ÉLAN '), 'cafe elan');
});
test('the address of the list never holds the search', () => {
	assert.equal(address({ period: '2026-Q4', show: 'all', category: null }, { saved: 3 }), '/entries?period=2026-Q4&saved=3');
	assert.equal(address({ period: '2026', show: 'in', category: 'other', search: 'x' }), '/entries?period=2026&show=in&category=other');
});
test('signs and dates of a row', () => {
	assert.deepEqual([signed({ direction: 'in', total: 5 }), signed({ direction: 'out', total: 5 }), signed({ direction: 'out', total: -5 })], [5, -5, 5]);
	assert.equal(paymentText({ status: 'overdue', date: '2026-12-20' }, '2026-11-20'), 'Overdue since 20 Dec');
	assert.equal(near('2027-01-17', '2026-12-18'), '17 Jan');
	assert.equal(near('2027-08-17', '2026-12-18'), '17 Aug 2027');
});
