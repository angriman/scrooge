import { get } from '#lib/api.js';
import type { SettingsSystem } from '#lib/types.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, depends }) => {
	depends('api:settings:system');
	const system = await get<SettingsSystem>(fetch, '/api/settings/system');
	return { system };
};
