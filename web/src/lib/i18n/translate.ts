export type Messages = { [key: string]: string | Messages };

function find(messages: Messages | undefined, key: string): string | undefined {
	let value: string | Messages | undefined = messages;
	for (const part of key.split('.')) {
		value = typeof value === 'object' && Object.hasOwn(value, part) ? value[part] : undefined;
	}
	return typeof value === 'string' ? value : undefined;
}

/** The text in the chosen language, otherwise in English, otherwise the key itself. */
export function translate(
	messages: Messages,
	english: Messages,
	key: string,
	params: Record<string, string | number> = {},
	missing: (key: string) => void = () => {}
): string {
	const own = find(messages, key);
	if (own === undefined) missing(key);
	const text = own ?? find(english, key) ?? key;
	return text.replace(/\{(\w+)\}/g, (whole, name) => (Object.hasOwn(params, name) ? String(params[name]) : whole));
}
