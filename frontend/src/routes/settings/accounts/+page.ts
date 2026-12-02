import { get } from '#lib/api.js';
import type { SettingsAccounts } from '#lib/types.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, depends }) => {
	depends('api:settings:accounts');
	const accounts = await get<SettingsAccounts>(fetch, '/api/settings/accounts');
	return { accounts };
};
