import { get } from '#lib/api.js';
import type { SettingsRules } from '#lib/types.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, depends }) => {
	depends('api:settings:rules');
	const rules = await get<SettingsRules>(fetch, '/api/settings/rules');
	return { rules };
};
