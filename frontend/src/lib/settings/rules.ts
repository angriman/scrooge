// The rules on the settings page: by the file they are kept in, in the order they are tried,
// and what a change of one sends.

import { t } from '#lib/i18n/index.svelte.js';
import type { Rule, RulesFile } from '#lib/types.js';

/** What a rule can be changed to there. */
export interface Draft {
	match: string;
	category: string;
	direction: Rule['direction'];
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

/** A draft of `rule` as it is. */
export const draftOf = (rule: Rule): Draft => ({
	match: rule.match,
	category: rule.category,
	direction: rule.direction
});

/** Whether `draft` changes `rule`. */
export function changes(rule: Rule, draft: Draft): boolean {
	return (
		draft.match !== rule.match ||
		draft.category !== rule.category ||
		draft.direction !== rule.direction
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
	first: draft.first,
	apply
});

/** What `/api/settings/rules/edit` takes. */
export const edited = (rule: Rule, draft: Draft, apply = true) => ({
	...seen(rule),
	...draft,
	apply
});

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
