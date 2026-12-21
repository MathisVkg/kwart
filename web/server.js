// Runs the built app. Its own job is to decide whose word to take for the visitor's address:
// forwarding headers count only when they come from the reverse proxy (KWART_PROXY).
import http from 'node:http';
import { BlockList, isIP } from 'node:net';

const ADDRESS = 'x-kwart-address';

export function proxyList(text = '') {
	const list = new BlockList();
	for (const entry of text.split(/[\s,]+/).filter(Boolean)) {
		const [address, bits] = entry.split('/');
		const family = isIP(address) === 6 ? 'ipv6' : 'ipv4';
		if (!isIP(address)) throw new Error(`KWART_PROXY: '${entry}' is not an address or a range`);
		if (bits === undefined) list.addAddress(address, family);
		else list.addSubnet(address, Number(bits), family);
	}
	return list;
}

/** Sets the visitor's address, and drops every header another sender could use to claim one. */
export function trustOnly(proxies, warn = () => {}) {
	return (req) => {
		const peer = (req.socket.remoteAddress ?? '').replace(/^::ffff:/i, '');
		const trusted = isIP(peer) > 0 && proxies.check(peer, isIP(peer) === 6 ? 'ipv6' : 'ipv4');
		// The proxy adds what it saw at the end. Anything before that was sent by the visitor.
		const seen = String(req.headers['x-forwarded-for'] ?? '').split(',').at(-1).trim();
		if (seen && !trusted) warn(peer);
		for (const name of Object.keys(req.headers)) {
			if (/^(x-forwarded-.*|forwarded|x-real-ip|x-kwart-.*)$/.test(name)) delete req.headers[name];
		}
		req.headers[ADDRESS] = trusted && isIP(seen) ? seen : peer;
	};
}

/** The warning for an address where anyone on the network can read what is sent, or null. */
export function plainHttpWarning(origin) {
	const { protocol, hostname } = new URL(origin);
	const thisMachine = /^(localhost|127(\.\d+){3}|\[::1\])$/.test(hostname);
	return protocol === 'http:' && !thisMachine ? 'WARNING: Plain HTTP: use invented data only' : null;
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].split(/[\\/]/).at(-1))) {
	const { ORIGIN = '', PORT = '3000' } = process.env;
	if (!URL.canParse(ORIGIN) || new URL(ORIGIN).origin !== ORIGIN) {
		console.error(`Kwart can't start. KWART_URL must be an address like https://kwart.example.com or http://192.168.0.10:3000, without a path or a final slash.`);
		process.exit(1);
	}
	const warning = plainHttpWarning(ORIGIN);
	if (warning) console.warn(warning);
	const warned = new Set();
	const prepare = trustOnly(proxyList(process.env.KWART_PROXY), (peer) => {
		if (warned.size > 20 || warned.has(peer)) return;
		warned.add(peer);
		console.warn(`Ignored forwarding headers from ${peer}. If that is your reverse proxy, set KWART_PROXY=${peer}`);
	});
	process.env.ADDRESS_HEADER = ADDRESS;
	process.env.BODY_SIZE_LIMIT = '21M';   // for documents. hooks.server.ts keeps everything else small.
	const { handler } = await import('./build/handler.js');
	const server = http.createServer((req, res) => {
		prepare(req);
		handler(req, res);
	});
	server.listen(Number(PORT), () => console.log(`Kwart is ready at ${ORIGIN}`));
	for (const signal of ['SIGTERM', 'SIGINT']) {
		process.on(signal, () => {
			server.close(() => process.exit(0));
			server.closeIdleConnections();
			setTimeout(() => process.exit(0), 5000).unref();
		});
	}
}
