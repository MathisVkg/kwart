declare global {
	namespace App {
		interface Locals {
			user: { email: string; theme: import('#lib/theme.ts').Theme; backup_warnings: import('#lib/backups.ts').BackupWarning[] } | null;
			theme: import('#lib/theme.ts').Theme;
		}
	}
}

export {};
