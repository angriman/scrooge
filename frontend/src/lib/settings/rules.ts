// The rules on the settings page: by the file they are kept in, in the order they are tried,
// and what a change of one sends.

import { t } from '#lib/i18n/index.svelte.js';
import { kindName } from '#lib/transactions/filter.js';
import { fold } from '#lib/transactions/merchants.js';
import type { Headed, Rule, RulesFile } from '#lib/types.js';

/** Filter choices for rule direction: `all` means no filter, `both` matches bidirectional rules (`''`). */
export type RuleDirectionFilter = 'all' | 'out' | 'in' | 'both';

/** Client-side search and facet filters on Settings → Rules. */
export interface RuleFilters {
	query: string;
	category: string;
	direction: RuleDirectionFilter;
	file: string;
}

export const DEFAULT_RULE_FILTERS: Readonly<RuleFilters> = {
	query: '',
	category: '',
	direction: 'all',
	file: ''
};

/** One category option offered in the Rules category filter, with its count of rules. */
export interface RuleCategoryOption {
	name: string;
	count: number;
}

/** What a rule can be changed to there. */
export interface Draft {
	match: string;
	category: string;
	direction: Rule['direction'];
	account: string;
	kind: string;
}

/** What creating a new rule in Settings needs. */
export interface NewRuleDraft extends Draft {
	file: string;
	first: boolean;
}

export interface FileRules {
	file: RulesFile;
	rules: Rule[];
}

/** Each file with its rules, in the order an import tries them; a file without rules too. */
export function byFile(files: readonly RulesFile[], rules: readonly Rule[]): FileRules[] {
	return files.map((file) => ({ file, rules: rules.filter((rule) => rule.file === file.key) }));
}

/** Rule groups to display in Settings. In single-person setups, empty personal files (such as
 * one kept only to report broken YAML) are omitted so they never show a misleading "No rules yet"
 * section beneath the error banner. */
export function visibleRuleGroups(
	files: readonly RulesFile[],
	rules: readonly Rule[],
	singlePerson: boolean
): FileRules[] {
	const groups = byFile(files, rules);
	if (!singlePerson) return groups;
	return groups.filter((group) => group.file.owner === null || group.rules.length > 0);
}

/** Whether single-person rules should render as one flat list without section headings. */
export function isFlatSingleRules(groups: readonly FileRules[], singlePerson: boolean): boolean {
	return singlePerson && groups.length === 1 && groups[0].file.owner === null;
}

/** Whether any search query or facet filter is currently active. */
export function isRuleFilterActive(filters: RuleFilters): boolean {
	return (
		filters.query.trim().length > 0 ||
		filters.category.length > 0 ||
		filters.direction !== 'all' ||
		filters.file.length > 0
	);
}

/** Whether `rule` matches the active file, direction, category, and accent-folded query filters. */
export function matchesRuleFilter(rule: Rule, filters: RuleFilters): boolean {
	if (filters.file && rule.file !== filters.file) return false;
	if (filters.direction !== 'all') {
		const wantedDirection = filters.direction === 'both' ? '' : filters.direction;
		if (rule.direction !== wantedDirection) return false;
	}
	if (filters.category && rule.category !== filters.category) return false;

	const wanted = fold(filters.query);
	if (!wanted) return true;
	const fields = [fold(rule.match), fold(rule.category), fold(rule.account)];
	if (rule.kind) fields.push(fold(rule.kind), fold(kindName(rule.kind)));
	return wanted.split(' ').every((token) => fields.some((field) => field.includes(token)));
}

/** Filter rule groups client-side. Unfiltered returns all groups as-is (preserving empty personal
 * sections in multi-person mode); filtered omits zero-match sections to reduce noise. */
export function filterRuleGroups(groups: readonly FileRules[], filters: RuleFilters): FileRules[] {
	if (!isRuleFilterActive(filters)) return [...groups];
	const filtered: FileRules[] = [];
	for (const group of groups) {
		const matched = group.rules.filter((rule) => matchesRuleFilter(rule, filters));
		if (matched.length > 0) filtered.push({ file: group.file, rules: matched });
	}
	return filtered;
}

/** Total number of rules across `groups`. */
export function totalRulesCount(groups: readonly FileRules[]): number {
	return groups.reduce((sum, group) => sum + group.rules.length, 0);
}

/** Distinct categories currently targeted by `rules`, with counts, ordered by taxonomy leaves
 * (deduplicating dual-side names) followed by any remaining rule categories alphabetically. */
export function ruleCategoryOptions(
	rules: readonly Rule[],
	leaves: readonly Headed[]
): RuleCategoryOption[] {
	const counts = new Map<string, number>();
	for (const rule of rules) {
		if (!rule.category) continue;
		counts.set(rule.category, (counts.get(rule.category) ?? 0) + 1);
	}
	const options: RuleCategoryOption[] = [];
	for (const group of leaves) {
		for (const name of group.names) {
			const count = counts.get(name);
			if (count === undefined) continue;
			options.push({ name, count });
			counts.delete(name);
		}
	}
	const extras = [...counts.entries()].sort(([a], [b]) => a.localeCompare(b));
	for (const [name, count] of extras) {
		options.push({ name, count });
	}
	return options;
}

/** Filter category options accent- and case-insensitively by all whitespace tokens in `query`. */
export function filterCategoryOptions(
	options: readonly RuleCategoryOption[],
	query: string
): RuleCategoryOption[] {
	const wanted = fold(query);
	if (!wanted) return [...options];
	const tokens = wanted.split(' ');
	return options.filter((option) => {
		const folded = fold(option.name);
		return tokens.every((token) => folded.includes(token));
	});
}

/** Localized summary of visible rules while filtering (e.g. `Showing 12 of 84 rules`). */
export function rulesMatchSummary(shown: number, total: number): string {
	return total === 1
		? t('settings.rulesShowingOne', { shown })
		: t('settings.rulesShowingMany', { shown, total });
}

/** What a file is, for people. */
export function fileTitle(file: RulesFile): string {
	return file.owner
		? t('settings.ownRulesTitle', { owner: file.owner })
		: t('settings.sharedRulesTitle');
}

/** What a file is for, under its title. */
export function fileNote(file: RulesFile): string {
	return file.owner
		? t('settings.ownRulesNote', { owner: file.owner })
		: t('settings.sharedRulesNote');
}

/** Other rules files `rule` can be moved to: personal files for a shared rule, or the primary
 * shared file and any other person's file for a personal rule. Multiple shared files collapse
 * to the primary one so the picker never repeats "Shared rules". In single-person setups,
 * rules never move into a personal file — only out of a leftover personal file into shared. */
export function moveTargets(
	rule: Rule,
	files: readonly RulesFile[],
	singlePerson = false
): RulesFile[] {
	const personal = singlePerson
		? []
		: files.filter((file) => file.owner !== null && file.key !== rule.file);
	if (rule.owner === null) return personal;
	const primaryShared = files.find((file) => file.owner === null);
	return primaryShared ? [primaryShared, ...personal] : personal;
}

/** A rule's key among all: its file and place. */
export const ruleKey = (rule: Rule): string => `${rule.file}#${rule.position}`;

/** What it says about money in or out. */
export function directionName(direction: string): string {
	if (direction === 'in') return t('settings.dirIn');
	if (direction === 'out') return t('settings.dirOut');
	return t('settings.dirBoth');
}

/** How many committed rows it would match on its own, in words: a rule before it may take
 * some of them first. */
export function matchesName(matches: number | null, counted = true): string {
	if (!counted) return t('settings.matchesNotCounted');
	if (matches === null) return t('settings.matchesInvalidPattern');
	if (matches === 0) return t('settings.matchesNone');
	return matches === 1 ? t('settings.matchesOne') : t('settings.matchesMany', { count: matches });
}

/** Distinct selectable account names from known accounts plus any existing rule scopes,
 * deduplicated case-insensitively while preserving booked/configured casing, sorted alphabetically. */
export function ruleAccountOptions(
	accounts: readonly string[],
	rules: readonly Pick<Rule, 'account'>[]
): string[] {
	const seen = new Map<string, string>();
	for (const raw of accounts) {
		const cleaned = raw.trim();
		if (!cleaned) continue;
		const key = cleaned.toLowerCase();
		if (!seen.has(key)) seen.set(key, cleaned);
	}
	for (const rule of rules) {
		const cleaned = rule.account.trim();
		if (!cleaned) continue;
		const key = cleaned.toLowerCase();
		if (!seen.has(key)) seen.set(key, cleaned);
	}
	return [...seen.values()].sort((a, b) => a.localeCompare(b));
}

/** Filter account options accent- and case-insensitively by all whitespace tokens in `query`. */
export function filterAccountOptions(accounts: readonly string[], query: string): string[] {
	const wanted = fold(query);
	if (!wanted) return [...accounts];
	const tokens = wanted.split(' ');
	return accounts.filter((account) => {
		const folded = fold(account);
		return tokens.every((token) => folded.includes(token));
	});
}

/** Return the trimmed custom account name when `query` is non-empty and not already in `accounts`
 * (case-insensitively), or null otherwise. */
export function customAccountOption(accounts: readonly string[], query: string): string | null {
	const cleaned = query.trim();
	if (!cleaned) return null;
	const lower = cleaned.toLowerCase();
	return accounts.some((account) => account.toLowerCase() === lower) ? null : cleaned;
}

/** A draft of `rule` as it is. */
export const draftOf = (rule: Rule): Draft => ({
	match: rule.match,
	category: rule.category,
	direction: rule.direction,
	account: rule.account,
	kind: rule.kind ?? ''
});

/** Whether `draft` changes `rule`. */
export function changes(rule: Rule, draft: Draft): boolean {
	return (
		draft.match !== rule.match ||
		draft.category !== rule.category ||
		draft.direction !== rule.direction ||
		draft.account.trim() !== rule.account ||
		draft.kind !== (rule.kind ?? '')
	);
}

/** Which rule a change is about, as it was shown: a rule changed since is refused. */
export function seen(rule: Rule) {
	return { file: rule.file, position: rule.position, version: rule.version };
}

/** What `/api/settings/rules/move` takes: the rule, and the one it passes as shown. */
export const moved = (rule: Rule, by: -1 | 1, beside: Rule | undefined) => ({
	...seen(rule),
	by,
	beside: beside?.version ?? ''
});

/** What `/api/settings/rules/file` takes: the rule as shown, and the key of its destination. */
export const movedTo = (rule: Rule, to: string) => ({ ...seen(rule), to });

/** Files a new rule can be added to, collapsing extra shared files to the primary one.
 * In single-person setups, new rules always target the main shared file when one exists. */
export function addRuleTargets(files: readonly RulesFile[], singlePerson = false): RulesFile[] {
	const hasShared = files.some((file) => file.owner === null);
	let sawShared = false;
	return files.filter((file) => {
		if (file.owner !== null) return !(singlePerson && hasShared);
		if (sawShared) return false;
		sawShared = true;
		return true;
	});
}

/** Default target rules file when opening the Add rule dialog. */
export function defaultRuleFile(files: readonly RulesFile[], owner: string): string {
	if (owner) {
		const own = files.find((file) => file.owner === owner);
		if (own) return own.key;
	}
	const shared = files.find((file) => file.owner === null);
	return shared?.key ?? files[0]?.key ?? '';
}

/** What `/api/settings/rules/add` takes. */
export const addedRulePayload = (draft: NewRuleDraft, apply = true) => ({
	file: draft.file,
	match: draft.match,
	category: draft.category,
	direction: draft.direction,
	account: draft.account.trim(),
	kind: draft.kind || null,
	first: draft.first,
	apply
});

/** What `/api/settings/rules/edit` takes. Preserves an unchanged hand-edited non-editable `kind`
 * by omitting it from the payload so editing pattern/category/account never fails validation. */
export function edited(
	rule: Rule,
	draft: Draft,
	apply = true,
	allowedKinds: readonly string[] = ['expense', 'income', 'transfer']
) {
	const preserveUnsupportedKind =
		draft.kind !== '' && draft.kind === rule.kind && !allowedKinds.includes(draft.kind);
	const payload: {
		file: string;
		position: number;
		version: string;
		match: string;
		category: string;
		direction: Rule['direction'];
		account: string;
		kind?: string | null;
		apply: boolean;
	} = {
		...seen(rule),
		match: draft.match,
		category: draft.category,
		direction: draft.direction,
		account: draft.account.trim(),
		apply
	};
	if (!preserveUnsupportedKind) {
		payload.kind = draft.kind || null;
	}
	return payload;
}

/** Status sentence after a rule change updates existing transactions, or null when none changed. */
export function appliedStatus(rows: number | undefined): string | null {
	if (!rows) return null;
	return rows === 1 ? t('settings.ruleUpdatedOne') : t('settings.ruleUpdatedMany', { count: rows });
}

/** The query of `/api/settings/rules/test` for a pattern. */
export function testQuery(
	match: string,
	direction: string,
	owner: string,
	account = ''
): URLSearchParams {
	const query = new URLSearchParams({ match });
	if (direction) query.set('direction', direction);
	if (owner) query.set('owner', owner);
	if (account) query.set('account', account);
	return query;
}

/** Owner name for a rules file key, or empty string for shared/unknown files. */
export function fileOwner(files: readonly RulesFile[], key: string): string {
	return files.find((file) => file.key === key)?.owner ?? '';
}

/** Secondary description line when both counterparty and description are present and differ. */
export function distinctDescription(counterparty: string, description: string): string | null {
	const cp = counterparty.trim();
	const desc = description.trim();
	return cp && desc && cp !== desc ? desc : null;
}

/** Metadata suffix for a PatternTest result row without stray separators. */
export function patternRowMeta(
	owner: string,
	category: string | null,
	showOwner: boolean,
	mode: 'rule' | 'person'
): string {
	const parts: string[] = [];
	if (showOwner && owner) parts.push(owner);
	if (mode === 'rule') parts.push(category ?? t('settings.noCategoryTag'));
	return parts.join(' · ');
}

/** Localized scope subtitle for a personal and/or account-restricted rule, or null when unscoped. */
export function ruleScope(owner: string | null, account: string): string | null {
	const parts = [owner?.trim() ?? '', account.trim()].filter(Boolean);
	return parts.length ? t('settings.ruleScope', { scope: parts.join(' · ') }) : null;
}

/** Default debounce delay for live pattern preview in embedded rule dialogs. */
export const LIVE_TEST_DEBOUNCE_MS = 300;

export interface LatestRunner<T> {
	/** Run immediately, cancelling any pending timer and superseding earlier requests. */
	run: (task: () => Promise<T>) => Promise<void>;
	/** Schedule `task` after `delayMs`, superseding any previous timer or in-flight request. */
	schedule: (task: () => Promise<T>, delayMs?: number) => void;
	/** Cancel any pending timer and ignore any in-flight responses. */
	cancel: () => void;
}

/** Debounced async runner that guarantees out-of-order responses never overwrite newer results. */
export function createLatestRunner<T>(callbacks: {
	onStart: () => void;
	onResult: (value: T) => void;
	onFinish: () => void;
}): LatestRunner<T> {
	let seq = 0;
	let active = false;
	let timer: ReturnType<typeof setTimeout> | null = null;

	function clearTimer() {
		if (timer !== null) {
			clearTimeout(timer);
			timer = null;
		}
	}

	function cancel() {
		clearTimer();
		seq += 1;
		if (active) {
			active = false;
			callbacks.onFinish();
		}
	}

	async function run(task: () => Promise<T>) {
		clearTimer();
		const id = ++seq;
		active = true;
		callbacks.onStart();
		try {
			const value = await task();
			if (id !== seq) return;
			callbacks.onResult(value);
		} finally {
			if (id === seq) {
				active = false;
				callbacks.onFinish();
			}
		}
	}

	function schedule(task: () => Promise<T>, delayMs = LIVE_TEST_DEBOUNCE_MS) {
		clearTimer();
		if (active) {
			seq += 1;
			active = false;
			callbacks.onFinish();
		}
		timer = setTimeout(() => {
			timer = null;
			void run(task);
		}, delayMs);
	}

	return { run, schedule, cancel };
}
