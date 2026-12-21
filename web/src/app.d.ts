declare global {
	namespace App {
		interface Locals {
			user: { email: string; theme: import('#lib/theme.ts').Theme } | null;
			theme: import('#lib/theme.ts').Theme;
		}
	}
}

export {};
