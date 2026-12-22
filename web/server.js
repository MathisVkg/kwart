// Runs the built app. Its own job is to decide who may connect, and whose word to take for the visitor's address:
// forwarding headers count only when they come from the reverse proxy (KWART_PROXY). Over HTTPS, nobody else gets in.
import http from 'node:http';
import { BlockList, isIP } from 'node:net';

const ADDRESS = 'x-kwart-address';
const HEALTH = '/health';

export function proxyList(text = '') {
	const list = new BlockList();
	for (const entry of text.split(/[\s,]+/).filter(Boolean)) {
		const [address, bits] = entry.split('/');
		const family = isIP(address) === 6 ? 'ipv6' : 'ipv4';
		if (!isIP(address)) throw new Error(`KWART_PROXY: '${entry}' is not an address or a range`);
		if (bits === undefined) list.addAddress(address, family);
		else if (!/^\d+$/.test(bits) || !(Number(bits) > 0 && Number(bits) <= (family === 'ipv6' ? 128 : 32))) throw new Error(`KWART_PROXY: '${entry}' is not a valid range`);
		else list.addSubnet(address, Number(bits), family);
	}
	return list;
}

/** The other end of the connection itself. No header can change it. */
const peerOf = (socket) => (socket.remoteAddress ?? '').replace(/^::ffff:/i, '');
const contains = (list, address) => isIP(address) > 0 && list.check(address, isIP(address) === 6 ? 'ipv6' : 'ipv4');
const isHere = (address) => address === '::1' || /^127(\.\d+){3}$/.test(address);

/** Sets the visitor's address, and drops every header another sender could use to claim one. */
export function trustOnly(proxies, warn = () => {}) {
	return (req) => {
		const peer = peerOf(req.socket);
		const trusted = contains(proxies, peer);
		// The proxy adds what it saw at the end. Anything before that was sent by the visitor.
		const seen = String(req.headers['x-forwarded-for'] ?? '').split(',').at(-1).trim();
		if (seen && !trusted) warn(peer);
		for (const name of Object.keys(req.headers)) {
			if (/^(x-forwarded-.*|forwarded|x-real-ip|x-kwart-.*)$/.test(name)) delete req.headers[name];
		}
		req.headers[ADDRESS] = trusted && isIP(seen) ? seen : peer;
	};
}

/** Closes every connection that isn't the proxy's before reading a byte of it. From this container itself, only the health check is answered. */
export function onlyProxy(server, proxies, refused = () => {}) {
	server.prependListener('connection', (socket) => {
		const peer = peerOf(socket);
		if (contains(proxies, peer) || isHere(peer)) return;
		refused(peer);
		socket.destroy();
	});
	return (req) => contains(proxies, peerOf(req.socket)) || (req.method === 'GET' && req.url === HEALTH);
}

/** What is wrong with the settings, in words for the log, or null. */
export function settingsProblem({ ORIGIN = '', KWART_PROXY = '' }) {
	if (!URL.canParse(ORIGIN) || new URL(ORIGIN).origin !== ORIGIN || !/^https?:/.test(ORIGIN)) {
		return 'KWART_URL must be an address like https://kwart.example.com or http://192.168.0.10:3000, without a path or a final slash.';
	}
	if (ORIGIN.startsWith('https:') && !KWART_PROXY.trim()) {
		return 'KWART_PROXY is missing. With an https:// address, Kwart only answers the reverse proxy: set KWART_PROXY to the address of the machine it runs on.';
	}
	try {
		proxyList(KWART_PROXY);
	} catch (error) {
		return `${error.message}.`;
	}
	return null;
}

/** The warning for an address where anyone on the network can read what is sent, or null. */
export function plainHttpWarning(origin) {
	const { protocol, hostname } = new URL(origin);
	const thisMachine = /^(localhost|127(\.\d+){3}|\[::1\])$/.test(hostname);
	return protocol === 'http:' && !thisMachine ? 'WARNING: Plain HTTP: use invented data only' : null;
}

/** Says something once per address, for the first twenty. */
function once(say) {
	const told = new Set();
	return (peer) => {
		if (told.size >= 20 || told.has(peer)) return;
		told.add(peer);
		say(peer);
	};
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].split(/[\\/]/).at(-1))) {
	const problem = settingsProblem(process.env);
	if (problem) {
		console.error(`Kwart can't start. ${problem}`);
		process.exit(1);
	}
	const { ORIGIN, KWART_PROXY, PORT = '3000' } = process.env;
	const warning = plainHttpWarning(ORIGIN);
	if (warning) console.warn(warning);
	const proxies = proxyList(KWART_PROXY);
	const prepare = trustOnly(proxies, once((peer) => console.warn(`Ignored forwarding headers from ${peer}. If that is your reverse proxy, set KWART_PROXY=${peer}`)));
	process.env.ADDRESS_HEADER = ADDRESS;
	process.env.BODY_SIZE_LIMIT = '21M';   // for documents. hooks.server.ts keeps everything else small.
	const { handler } = await import('./build/handler.js');
	let allowed = () => true;
	const server = http.createServer((req, res) => {
		if (!allowed(req)) return req.socket.destroy();
		prepare(req);
		handler(req, res);
	});
	if (ORIGIN.startsWith('https:')) {
		allowed = onlyProxy(server, proxies, once((peer) => console.warn(`Refused a connection from ${peer}: only the reverse proxy gets in. If that is your reverse proxy, set KWART_PROXY=${peer}`)));
	}
	server.listen(Number(PORT), () => console.log(`Kwart is ready at ${ORIGIN}`));
	for (const signal of ['SIGTERM', 'SIGINT']) {
		process.on(signal, () => {
			server.close(() => process.exit(0));
			server.closeIdleConnections();
			setTimeout(() => process.exit(0), 5000).unref();
		});
	}
}
