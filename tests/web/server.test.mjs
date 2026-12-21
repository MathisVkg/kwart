import assert from 'node:assert/strict';
import { test } from 'node:test';
import { plainHttpWarning, proxyList, trustOnly } from '../../web/server.js';

const visit = (proxies, peer, headers) => {
	const warned = [];
	const req = { socket: { remoteAddress: peer }, headers: { ...headers } };
	trustOnly(proxyList(proxies), (p) => warned.push(p))(req);
	return { headers: req.headers, address: req.headers['x-kwart-address'], warned };
};

test('the proxy says who the visitor is', () => {
	assert.equal(visit('172.20.0.1', '::ffff:172.20.0.1', { 'x-forwarded-for': '192.168.0.20' }).address, '192.168.0.20');
	assert.equal(visit('172.20.0.0/16', '172.20.5.5', { 'x-forwarded-for': '192.168.0.20' }).address, '192.168.0.20');
	// The visitor added a false address: only the last one comes from the proxy.
	assert.equal(visit('172.20.0.1', '172.20.0.1', { 'x-forwarded-for': '1.2.3.4, 192.168.0.20' }).address, '192.168.0.20');
});
test('nobody else is believed', () => {
	for (const proxies of ['', '172.20.0.1']) {
		const { headers, address, warned } = visit(proxies, '192.168.0.66', {
			'x-forwarded-for': '1.2.3.4', 'x-kwart-address': '1.2.3.4', 'x-real-ip': '1.2.3.4', forwarded: 'for=1.2.3.4', 'x-forwarded-host': 'evil', host: 'a'
		});
		assert.equal(address, '192.168.0.66');
		assert.deepEqual(Object.keys(headers).toSorted(), ['host', 'x-kwart-address']);
		assert.deepEqual(warned, ['192.168.0.66']);
	}
	assert.equal(visit('172.20.0.1', '172.20.0.1', { 'x-forwarded-for': 'nonsense' }).address, '172.20.0.1');
});
test('a wrong setting is refused at start', () => assert.throws(() => proxyList('nginx'), /KWART_PROXY/));
test('plain HTTP is announced, except on this machine', () => {
	for (const origin of ['http://192.168.0.187:3000', 'http://kwart.home', 'http://localhost.example.com', 'http://127.example.com']) {
		assert.match(plainHttpWarning(origin), /Plain HTTP: use invented data only/, origin);
	}
	for (const origin of ['https://kwart.example.com', 'http://localhost:3000', 'http://127.0.0.1:3000', 'http://[::1]:3000']) assert.equal(plainHttpWarning(origin), null, origin);
});
