// Behind a real reverse proxy: nobody else gets in, and no header changes who the visitor is.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';

const { PROXY_ADDRESS, KWART_PORT } = process.env;
const compose = (...command) => execFileSync('docker', ['compose', ...command], { encoding: 'utf8' });
const sql = (text) => compose('exec', '-T', 'db', 'psql', '-qAt', '-U', 'kwart', '-d', 'kwart', '-c', text).trim();
const forged = {
	'x-forwarded-for': `203.0.113.9, ${PROXY_ADDRESS}`, 'x-real-ip': '203.0.113.9', forwarded: 'for=203.0.113.9;proto=https', 'x-forwarded-proto': 'https',
	'x-forwarded-host': 'kwart.test', 'x-kwart-address': '203.0.113.9', 'x-client-ip': '203.0.113.9'
};

export async function https({ here, base, done }) {
	// Straight to the port, as any device at home could try
	for (const path of ['/', '/sign-in', '/health']) for (const headers of [{}, forged, { ...forged, host: new URL(base).host }]) {
		await assert.rejects(fetch(`http://127.0.0.1:${KWART_PORT}${path}`, { headers }), /fetch failed/, path);
	}
	// From another container, with forged headers, and as the health check of the web container itself
	const inside = (path) => compose('exec', '-T', 'web', 'node', '-e', `fetch('http://127.0.0.1:3000${path}').then((r) => console.log(r.status), () => console.log('refused'))`).trim();
	assert.deepEqual([inside('/health'), inside('/'), inside('/sign-in')], ['200', 'refused', 'refused']);
	const log = compose('logs', '--no-log-prefix', 'web');
	assert.match(log, /Refused a connection from \d+\.\d+\.\d+\.\d+: only the reverse proxy gets in/); assert.doesNotMatch(log, /203\.0\.113\.9/);
	done('the port itself is closed to everyone but the proxy, whatever the headers say');

	// Through the proxy with forged headers: the address it saw is the one that counts
	const wrong = async (headers) => {
		const answer = await fetch(`${here}/sign-in`, { method: 'POST', redirect: 'manual', headers: { ...headers, origin: base }, body: new URLSearchParams({ email: 'x@example.test', password: 'wrong' }) });
		assert.ok(answer.status < 500, String(answer.status));
		return sql('SELECT host(ip) FROM audit_log ORDER BY id DESC LIMIT 1');
	};
	const honest = await wrong({}); const claimed = await wrong(forged);
	assert.equal(claimed, honest); assert.notEqual(honest, PROXY_ADDRESS); assert.match(honest, /^\d+\.\d+\.\d+\.\d+$/);
	assert.equal(sql("SELECT count(*) FROM audit_log WHERE host(ip) = '203.0.113.9'"), '0');
	sql('UPDATE sign_in_guard SET failures = 0, last_failure_at = NULL, blocked_until = NULL');
	done('the visitor in the log is the one the proxy saw, and a forged header changes nothing');
}
