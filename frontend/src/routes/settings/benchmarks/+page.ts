import { get } from '#lib/api.js';
import type { SettingsBenchmarks } from '#lib/types.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, depends }) => {
	depends('api:settings:benchmarks');
	const benchmarks = await get<SettingsBenchmarks>(fetch, '/api/settings/benchmarks');
	return { benchmarks };
};
