import assert from 'node:assert/strict';
import http from 'node:http';
import { networkInterfaces } from 'node:os';
import { test } from 'node:test';
import { onlyProxy, plainHttpWarning, proxyList, settingsProblem, trustOnly } from '../../web/server.js';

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
test('over HTTPS, a missing or wrong proxy is said before anything starts', () => {
	assert.match(settingsProblem({ ORIGIN: 'https://kwart.example.com' }), /KWART_PROXY is missing/);
	assert.match(settingsProblem({ ORIGIN: 'https://kwart.example.com', KWART_PROXY: '  ' }), /KWART_PROXY is missing/);
	for (const wrong of ['nginx', '0.0.0.0/0', '192.168.0.1/x', '192.168.0.1/33']) assert.match(settingsProblem({ ORIGIN: 'https://kwart.example.com', KWART_PROXY: wrong }), /KWART_PROXY/, wrong);
	for (const ORIGIN of ['', 'kwart', 'https://kwart.example.com/', 'ftp://kwart.example.com']) assert.match(settingsProblem({ ORIGIN, KWART_PROXY: '192.168.0.2' }), /KWART_URL/, ORIGIN);
	assert.equal(settingsProblem({ ORIGIN: 'https://kwart.example.com', KWART_PROXY: '192.168.0.2' }), null);
	assert.equal(settingsProblem({ ORIGIN: 'http://localhost:3000' }), null);   // plain HTTP, for development, needs none
});
test('only the proxy gets a connection, whatever the headers say', async () => {
	const ask = async (proxies, path = '/', headers = {}) => {
		const refused = [];
		const server = http.createServer((req, res) => (allowed(req) ? res.end('in') : req.socket.destroy()));
		const allowed = onlyProxy(server, proxyList(proxies), (peer) => refused.push(peer));
		await new Promise((ready) => server.listen(0, '0.0.0.0', ready));
		// From this machine's own address on the network, as another device would.
		const own = Object.values(networkInterfaces()).flat().find((one) => one.family === 'IPv4' && !one.internal)?.address;
		const get = (host) => fetch(`http://${host}:${server.address().port}${path}`, { headers }).then((r) => r.text(), () => 'refused');
		const answers = [await get('127.0.0.1'), own && await get(own)];
		server.close();
		return { answers, refused, own };
	};
	const forged = { 'x-forwarded-for': '10.9.9.9', 'x-real-ip': '10.9.9.9', forwarded: 'for=10.9.9.9' };
	const stranger = await ask('10.9.9.9', '/', forged);
	assert.equal(stranger.answers[0], 'refused');
	const health = await ask('10.9.9.9', '/health', forged);
	assert.equal(health.answers[0], 'in');
	assert.equal((await ask('127.0.0.1')).answers[0], 'in');
	if (stranger.own) {
		assert.deepEqual([stranger.answers[1], health.answers[1], stranger.refused, health.refused], ['refused', 'refused', [stranger.own], [stranger.own]]);
		assert.equal((await ask(stranger.own)).answers[1], 'in');
	}
});
