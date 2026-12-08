// The subpages of Settings, in the order the left rail and the phone picker list them.

import type { MessageKey } from '#lib/i18n/index.svelte.js';

export type SettingsSectionKey =
	| 'categories'
	| 'rules'
	| 'people'
	| 'accounts'
	| 'currencies'
	| 'benchmarks'
	| 'instruments'
	| 'logos'
	| 'appearance'
	| 'system';

export type SettingsPath =
	| '/settings/categories'
	| '/settings/rules'
	| '/settings/people'
	| '/settings/accounts'
	| '/settings/currencies'
	| '/settings/benchmarks'
	| '/settings/instruments'
	| '/settings/logos'
	| '/settings/appearance'
	| '/settings/system';

export type SettingsGroupKey = 'general' | 'classification' | 'portfolio';

export interface SettingsSection {
	readonly key: SettingsSectionKey;
	readonly path: SettingsPath;
	readonly labelKey: MessageKey;
	readonly group: SettingsGroupKey;
}

export interface SettingsGroup {
	readonly key: SettingsGroupKey;
	readonly labelKey: MessageKey;
	readonly sections: readonly SettingsSection[];
}

export const SETTINGS_SECTIONS: readonly SettingsSection[] = [
	{
		key: 'categories',
		path: '/settings/categories',
		labelKey: 'settings.sectionCategories',
		group: 'classification'
	},
	{
		key: 'rules',
		path: '/settings/rules',
		labelKey: 'settings.sectionRules',
		group: 'classification'
	},
	{
		key: 'people',
		path: '/settings/people',
		labelKey: 'settings.sectionPeople',
		group: 'general'
	},
	{
		key: 'accounts',
		path: '/settings/accounts',
		labelKey: 'settings.sectionAccounts',
		group: 'general'
	},
	{
		key: 'currencies',
		path: '/settings/currencies',
		labelKey: 'settings.sectionCurrencies',
		group: 'general'
	},
	{
		key: 'benchmarks',
		path: '/settings/benchmarks',
		labelKey: 'settings.sectionBenchmarks',
		group: 'portfolio'
	},
	{
		key: 'instruments',
		path: '/settings/instruments',
		labelKey: 'settings.sectionInstruments',
		group: 'portfolio'
	},
	{
		key: 'logos',
		path: '/settings/logos',
		labelKey: 'settings.sectionLogos',
		group: 'portfolio'
	},
	{
		key: 'appearance',
		path: '/settings/appearance',
		labelKey: 'settings.sectionAppearance',
		group: 'general'
	},
	{
		key: 'system',
		path: '/settings/system',
		labelKey: 'settings.sectionSystem',
		group: 'general'
	}
];

const byKey = new Map<SettingsSectionKey, SettingsSection>(
	SETTINGS_SECTIONS.map((section) => [section.key, section])
);

const pickSections = (keys: readonly SettingsSectionKey[]): readonly SettingsSection[] =>
	keys.map((key) => byKey.get(key)!);

/** The three sidebar / picker groups, putting everyday preferences first. */
export const SETTINGS_GROUPS: readonly SettingsGroup[] = [
	{
		key: 'general',
		labelKey: 'settings.groupGeneral',
		sections: pickSections(['appearance', 'people', 'accounts', 'currencies', 'system'])
	},
	{
		key: 'classification',
		labelKey: 'settings.groupClassification',
		sections: pickSections(['categories', 'rules'])
	},
	{
		key: 'portfolio',
		labelKey: 'settings.groupPortfolio',
		sections: pickSections(['instruments', 'benchmarks', 'logos'])
	}
];

export const DEFAULT_SECTION: SettingsSectionKey = 'appearance';

/** Which settings section `pathname` is on (with or without a `/app` base prefix); defaults
 * to `appearance` when on `/settings` itself or anything unrecognised. */
export function activeSection(pathname: string, base = ''): SettingsSectionKey {
	const trimmed = pathname.replace(/\/+$/, '');
	const prefix = base.replace(/\/+$/, '');
	const relative = prefix && trimmed.startsWith(prefix) ? trimmed.slice(prefix.length) : trimmed;
	for (const section of SETTINGS_SECTIONS) {
		if (
			relative === section.path ||
			relative.startsWith(`${section.path}/`) ||
			trimmed.endsWith(section.path)
		) {
			return section.key;
		}
	}
	return DEFAULT_SECTION;
}

export function sectionByKey(key: string): SettingsSection | undefined {
	return SETTINGS_SECTIONS.find((section) => section.key === key);
}
