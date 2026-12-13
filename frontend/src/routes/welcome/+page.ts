import { get } from '#lib/api.js';
import type {
	SettingsCategories,
	SettingsCurrencies,
	SettingsPeople,
	Staged,
	SupportedSourcesCatalog
} from '#lib/types.js';
import { defaultWelcomeOwner } from '#lib/welcome/onboarding.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, url, parent, depends }) => {
	depends('api:welcome');
	depends('api:import');
	const { session } = await parent();
	const askedOwner = url.searchParams.get('owner');
	const selectedOwner =
		askedOwner && session.typing.includes(askedOwner) ? askedOwner : defaultWelcomeOwner(session);
	const canLoadImport = !session.read_only && session.typing.length > 0 && selectedOwner !== null;

	const [currencies, people, categories, catalog, staged] = await Promise.all([
		get<SettingsCurrencies>(fetch, '/api/settings/currencies'),
		get<SettingsPeople>(fetch, '/api/settings/people'),
		get<SettingsCategories>(fetch, '/api/settings/categories'),
		get<SupportedSourcesCatalog>(fetch, '/api/sources'),
		canLoadImport
			? get<Staged>(fetch, '/api/import', new URLSearchParams([['owner', selectedOwner]]))
			: Promise.resolve(null)
	]);

	return {
		currencies,
		people,
		categories,
		catalog,
		staged,
		selectedOwner
	};
};
