import { afterEach, describe, expect, it, vi } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Headed, Rule, RulesFile } from '#lib/types.js';
import {
	DEFAULT_RULE_FILTERS,
	LIVE_TEST_DEBOUNCE_MS,
	addRuleTargets,
	addedRulePayload,
	appliedStatus,
	byFile,
	changes,
	createLatestRunner,
	customAccountOption,
	defaultRuleFile,
	directionName,
	distinctDescription,
	draftOf,
	edited,
	fileNote,
	fileOwner,
	fileTitle,
	filterAccountOptions,
	filterCategoryOptions,
	filterRuleGroups,
	isFlatSingleRules,
	isRuleFilterActive,
	matchesName,
	matchesRuleFilter,
	moveTargets,
	moved,
	movedTo,
	patternRowMeta,
	ruleAccountOptions,
	ruleCategoryOptions,
	ruleKey,
	ruleScope,
	rulesMatchSummary,
	testQuery,
	totalRulesCount,
	visibleRuleGroups
} from './rules.js';

const own: RulesFile = { key: 'rules.lukas.yaml', owner: 'Lukas' };
const anna: RulesFile = { key: 'rules.anna.yaml', owner: 'Anna' };
const shared: RulesFile = { key: 'rules.yaml', owner: null };
const extraShared: RulesFile = { key: 'more/rules.yaml', owner: null };

const rule = (file: RulesFile, position: number, match = 'KONSUM'): Rule => ({
	file: file.key,
	owner: file.owner,
	position,
	match,
	category: 'Groceries',
	direction: '',
	account: '',
	kind: null,
	matches: 2,
	version: `v${position}`,
	fixed: null,
	counted: true
});

describe('byFile', () => {
	it('keeps the order of the files, and a file without rules', () => {
		const rules = [rule(shared, 1), rule(shared, 2, 'ACME')];
		expect(byFile([own, shared], rules)).toEqual([
			{ file: own, rules: [] },
			{ file: shared, rules }
		]);
	});
});

describe('single-person grouping helpers', () => {
	it('hides empty personal groups for single-person setups while keeping multi-person empty groups', () => {
		const sharedRules = [rule(shared, 1)];
		const ownRules = [rule(own, 1, 'ANNA')];

		// Single-person: broken/empty personal file omitted from groups; shared kept even when empty.
		expect(visibleRuleGroups([own, shared], sharedRules, true)).toEqual([
			{ file: shared, rules: sharedRules }
		]);
		expect(visibleRuleGroups([own, shared], [], true)).toEqual([{ file: shared, rules: [] }]);

		// Single-person: leftover personal file with rules stays visible ahead of shared.
		expect(visibleRuleGroups([own, shared], [...ownRules, ...sharedRules], true)).toEqual([
			{ file: own, rules: ownRules },
			{ file: shared, rules: sharedRules }
		]);

		// Multi-person: empty personal files remain visible.
		expect(visibleRuleGroups([own, anna, shared], sharedRules, false)).toEqual([
			{ file: own, rules: [] },
			{ file: anna, rules: [] },
			{ file: shared, rules: sharedRules }
		]);
	});

	it('flattens only when single-person and a single main shared file is visible', () => {
		const sharedOnly = visibleRuleGroups([shared], [rule(shared, 1)], true);
		const sharedEmpty = visibleRuleGroups([shared], [], true);
		const withLeftover = visibleRuleGroups([own, shared], [rule(own, 1), rule(shared, 1)], true);
		const multipleShared = visibleRuleGroups([shared, extraShared], [rule(shared, 1)], true);

		expect(isFlatSingleRules(sharedOnly, true)).toBe(true);
		expect(isFlatSingleRules(sharedEmpty, true)).toBe(true);
		expect(isFlatSingleRules(sharedOnly, false)).toBe(false);
		expect(isFlatSingleRules(withLeftover, true)).toBe(false);
		expect(isFlatSingleRules(multipleShared, true)).toBe(false);
		expect(isFlatSingleRules([], true)).toBe(false);
	});
});

describe('names', () => {
	it('says whose a file is without showing internal YAML filenames', () => {
		expect(fileTitle(own)).toBe('Lukas’s own rules');
		expect(fileTitle(shared)).toBe('Shared rules');
		expect(fileNote(own)).toBe('For rows of Lukas’s accounts, tried before the shared rules.');
		expect(fileNote(own)).not.toContain('rules.lukas.yaml');
		expect(fileNote(shared)).toBe('For everybody’s rows.');
		expect(fileNote(shared)).not.toContain('rules.yaml');
	});

	it('says the direction and the matches in words', () => {
		expect(directionName('in')).toBe('money in');
		expect(directionName('out')).toBe('money out');
		expect(directionName('')).toBe('in and out');
		expect(matchesName(null)).toBe('not a pattern');
		expect(matchesName(null, false)).toBe('not counted: counting took too long');
		expect(matchesName(0)).toBe('would match no rows');
		expect(matchesName(1)).toBe('would match 1 row on its own');
		expect(matchesName(12)).toBe('would match 12 rows on its own');
	});

	it('keys a rule by its file and place', () => {
		expect(ruleKey(rule(own, 3))).toBe('rules.lukas.yaml#3');
	});

	it('translates rule file and match labels into Italian', () => {
		setLanguage('it');
		try {
			expect(fileTitle(own)).toBe('Regole personali di Lukas');
			expect(fileTitle(shared)).toBe('Regole condivise');
			expect(fileNote(own)).toBe('Per i conti di Lukas, valutate prima delle regole condivise.');
			expect(fileNote(own)).not.toContain('rules.lukas.yaml');
			expect(fileNote(shared)).toBe('Per i movimenti di tutti.');
			expect(fileNote(shared)).not.toContain('rules.yaml');
			expect(directionName('in')).toBe('in entrata');
			expect(matchesName(1)).toBe('abbinerebbe 1 movimento');
			expect(matchesName(5)).toBe('abbinerebbe 5 movimenti');
		} finally {
			setLanguage('en');
		}
	});
});

describe('a change', () => {
	it('is only one when something differs, including account scope or kind override', () => {
		const shown = { ...rule(shared, 1), account: 'Revolut CHF', kind: 'transfer' };
		expect(changes(shown, draftOf(shown))).toBe(false);
		expect(changes(shown, { ...draftOf(shown), account: ' Revolut CHF ' })).toBe(false);
		expect(changes(shown, { ...draftOf(shown), direction: 'out' })).toBe(true);
		expect(changes(shown, { ...draftOf(shown), account: '' })).toBe(true);
		expect(changes(shown, { ...draftOf(shown), account: 'Migros' })).toBe(true);
		expect(changes(shown, { ...draftOf(shown), kind: '' })).toBe(true);
		expect(changes(shown, { ...draftOf(shown), kind: 'expense' })).toBe(true);
	});

	it('sends the rule as it was shown, and what it becomes (trimming account and normalizing kind)', () => {
		const draft = {
			match: 'KONSUM|COOP',
			category: 'Groceries',
			direction: 'out' as const,
			account: ' Revolut CHF ',
			kind: 'transfer'
		};
		expect(edited(rule(shared, 2), draft)).toEqual({
			file: 'rules.yaml',
			position: 2,
			version: 'v2',
			match: 'KONSUM|COOP',
			category: 'Groceries',
			direction: 'out',
			account: 'Revolut CHF',
			kind: 'transfer',
			apply: true
		});
		expect(edited(rule(shared, 2), { ...draft, account: '', kind: '' }, false)).toEqual({
			file: 'rules.yaml',
			position: 2,
			version: 'v2',
			match: 'KONSUM|COOP',
			category: 'Groceries',
			direction: 'out',
			account: '',
			kind: null,
			apply: false
		});
	});

	it('omits an unchanged hand-edited non-editable kind while still sending explicit clears or editable changes', () => {
		const handEdited = { ...rule(shared, 1), kind: 'commission' };
		const unchangedKind = edited(
			handEdited,
			{ ...draftOf(handEdited), match: 'UPDATED', account: 'Migros' },
			true,
			['expense', 'income', 'transfer']
		);
		expect('kind' in unchangedKind).toBe(false);
		expect(unchangedKind).toEqual({
			file: 'rules.yaml',
			position: 1,
			version: 'v1',
			match: 'UPDATED',
			category: 'Groceries',
			direction: '',
			account: 'Migros',
			apply: true
		});
		expect(
			edited(handEdited, { ...draftOf(handEdited), kind: '' }, true, [
				'expense',
				'income',
				'transfer'
			]).kind
		).toBeNull();
		expect(
			edited(handEdited, { ...draftOf(handEdited), kind: 'transfer' }, true, [
				'expense',
				'income',
				'transfer'
			]).kind
		).toBe('transfer');
	});
});

describe('moved', () => {
	it('sends the rule passed as it was shown', () => {
		expect(moved(rule(shared, 2), -1, rule(shared, 1))).toEqual({
			file: 'rules.yaml',
			position: 2,
			version: 'v2',
			by: -1,
			beside: 'v1'
		});
		expect(moved(rule(shared, 2), 1, undefined).beside).toBe('');
	});
});

describe('moveTargets and movedTo', () => {
	it('picks valid destination files for single-person and owner-filtered lists', () => {
		const files = [own, shared];
		expect(moveTargets(rule(shared, 1), files)).toEqual([own]);
		expect(moveTargets(rule(own, 1), files)).toEqual([shared]);
	});

	it('picks personal targets for shared rules and shared plus other personal files for own rules', () => {
		const files = [own, anna, shared];
		expect(moveTargets(rule(shared, 1), files)).toEqual([own, anna]);
		expect(moveTargets(rule(own, 1), files)).toEqual([shared, anna]);
		expect(moveTargets(rule(anna, 1), files)).toEqual([shared, own]);
	});

	it('deduplicates multiple shared files to the primary shared file', () => {
		const files = [own, anna, shared, extraShared];
		expect(moveTargets(rule(shared, 1), files)).toEqual([own, anna]);
		expect(moveTargets(rule(extraShared, 1), files)).toEqual([own, anna]);
		expect(moveTargets(rule(own, 1), files)).toEqual([shared, anna]);
	});

	it('returns no targets when there are no people configured', () => {
		expect(moveTargets(rule(shared, 1), [shared])).toEqual([]);
	});

	it('blocks moving shared rules into personal files in single-person setups while allowing moving leftover personal rules out', () => {
		expect(moveTargets(rule(shared, 1), [own, shared], true)).toEqual([]);
		expect(moveTargets(rule(own, 1), [own, shared], true)).toEqual([shared]);
		expect(moveTargets(rule(shared, 1), [shared], true)).toEqual([]);
	});

	it('builds the /api/settings/rules/file payload', () => {
		expect(movedTo(rule(shared, 2), 'rules.lukas.yaml')).toEqual({
			file: 'rules.yaml',
			position: 2,
			version: 'v2',
			to: 'rules.lukas.yaml'
		});
	});
});

describe('testQuery', () => {
	it('leaves out what is not set and serializes account when given', () => {
		expect(testQuery('acme', '', '').toString()).toBe('match=acme');
		expect(testQuery('acme', '', '', '').toString()).toBe('match=acme');
		expect(testQuery('a b', 'in', 'Anna').toString()).toBe('match=a+b&direction=in&owner=Anna');
		expect(testQuery('konsum', 'out', 'Lukas', 'Revolut CHF').toString()).toBe(
			'match=konsum&direction=out&owner=Lukas&account=Revolut+CHF'
		);
	});
});

describe('pattern preview helpers', () => {
	it('resolves fileOwner for personal, shared, and unknown rule files', () => {
		const files = [own, anna, shared];
		expect(fileOwner(files, 'rules.lukas.yaml')).toBe('Lukas');
		expect(fileOwner(files, 'rules.anna.yaml')).toBe('Anna');
		expect(fileOwner(files, 'rules.yaml')).toBe('');
		expect(fileOwner(files, 'missing.yaml')).toBe('');
	});

	it('returns distinctDescription only when both counterparty and description are non-empty and differ', () => {
		expect(distinctDescription('KONSUM', 'KONSUM ZURICH #42')).toBe('KONSUM ZURICH #42');
		expect(distinctDescription('KONSUM', ' KONSUM ZURICH ')).toBe('KONSUM ZURICH');
		expect(distinctDescription('KONSUM', 'KONSUM')).toBeNull();
		expect(distinctDescription(' KONSUM ', 'KONSUM')).toBeNull();
		expect(distinctDescription('', 'KONSUM ZURICH')).toBeNull();
		expect(distinctDescription('KONSUM', '')).toBeNull();
		expect(distinctDescription('   ', '   ')).toBeNull();
	});

	it('formats patternRowMeta without stray separators in rule and person modes', () => {
		expect(patternRowMeta('Lukas', 'Groceries', true, 'rule')).toBe('Lukas · Groceries');
		expect(patternRowMeta('Lukas', null, true, 'rule')).toBe('Lukas · no category');
		expect(patternRowMeta('Lukas', 'Groceries', false, 'rule')).toBe('Groceries');
		expect(patternRowMeta('Lukas', null, false, 'rule')).toBe('no category');
		expect(patternRowMeta('Lukas', 'Groceries', true, 'person')).toBe('Lukas');
		expect(patternRowMeta('Lukas', 'Groceries', false, 'person')).toBe('');
	});

	it('formats ruleScope in English and Italian when scoped by owner and/or account', () => {
		expect(ruleScope(null, '')).toBeNull();
		expect(ruleScope('Lukas', '')).toBe('Scoped to Lukas');
		expect(ruleScope(null, 'Revolut CHF')).toBe('Scoped to Revolut CHF');
		expect(ruleScope('Lukas', 'Revolut CHF')).toBe('Scoped to Lukas · Revolut CHF');

		setLanguage('it');
		try {
			expect(ruleScope('Lukas', 'Revolut CHF')).toBe('Limitato a Lukas · Revolut CHF');
			expect(ruleScope(null, '')).toBeNull();
		} finally {
			setLanguage('en');
		}
	});
});

function deferred<T>() {
	let resolve!: (value: T) => void;
	const promise = new Promise<T>((res) => {
		resolve = res;
	});
	return { promise, resolve };
}

describe('createLatestRunner', () => {
	afterEach(() => {
		vi.useRealTimers();
	});

	it('debounces rapid schedule calls by 300ms and runs only the latest', async () => {
		vi.useFakeTimers();
		const started: number[] = [];
		const results: string[] = [];
		let active = false;

		const runner = createLatestRunner<string>({
			onStart: () => {
				active = true;
				started.push(1);
			},
			onResult: (value) => results.push(value),
			onFinish: () => {
				active = false;
			}
		});

		const first = vi.fn(async () => 'first');
		const second = vi.fn(async () => 'second');

		runner.schedule(first);
		await vi.advanceTimersByTimeAsync(LIVE_TEST_DEBOUNCE_MS - 50);
		runner.schedule(second);
		await vi.advanceTimersByTimeAsync(LIVE_TEST_DEBOUNCE_MS - 1);
		expect(first).not.toHaveBeenCalled();
		expect(second).not.toHaveBeenCalled();

		await vi.advanceTimersByTimeAsync(1);
		expect(first).not.toHaveBeenCalled();
		expect(second).toHaveBeenCalledTimes(1);
		expect(started).toHaveLength(1);
		expect(results).toEqual(['second']);
		expect(active).toBe(false);
	});

	it('ignores out-of-order responses and keeps active state until the newest request settles', async () => {
		const results: string[] = [];
		let active = false;
		const runner = createLatestRunner<string>({
			onStart: () => {
				active = true;
			},
			onResult: (value) => results.push(value),
			onFinish: () => {
				active = false;
			}
		});

		const slow = deferred<string>();
		const fast = deferred<string>();

		const p1 = runner.run(() => slow.promise);
		const p2 = runner.run(() => fast.promise);
		expect(active).toBe(true);

		// Newer request finishes first.
		fast.resolve('new');
		await p2;
		expect(results).toEqual(['new']);
		expect(active).toBe(false);

		// Stale older request finishes later and must be ignored.
		slow.resolve('stale');
		await p1;
		expect(results).toEqual(['new']);
		expect(active).toBe(false);
	});

	it('ignores stale responses when an older request resolves while a newer one is still in flight', async () => {
		const results: string[] = [];
		let active = false;
		const runner = createLatestRunner<string>({
			onStart: () => {
				active = true;
			},
			onResult: (value) => results.push(value),
			onFinish: () => {
				active = false;
			}
		});

		const first = deferred<string>();
		const second = deferred<string>();

		const p1 = runner.run(() => first.promise);
		const p2 = runner.run(() => second.promise);

		first.resolve('old');
		await p1;
		// Active must remain true while `second` is still pending.
		expect(results).toEqual([]);
		expect(active).toBe(true);

		second.resolve('latest');
		await p2;
		expect(results).toEqual(['latest']);
		expect(active).toBe(false);
	});

	it('cancels pending timers and invalidates in-flight requests on cancel()', async () => {
		vi.useFakeTimers();
		const results: string[] = [];
		let active = false;
		const runner = createLatestRunner<string>({
			onStart: () => {
				active = true;
			},
			onResult: (value) => results.push(value),
			onFinish: () => {
				active = false;
			}
		});

		const inflight = deferred<string>();
		const p = runner.run(() => inflight.promise);
		expect(active).toBe(true);

		runner.cancel();
		expect(active).toBe(false);

		inflight.resolve('late');
		await p;
		expect(results).toEqual([]);

		const scheduled = vi.fn(async () => 'never');
		runner.schedule(scheduled);
		runner.cancel();
		await vi.advanceTimersByTimeAsync(LIVE_TEST_DEBOUNCE_MS * 2);
		expect(scheduled).not.toHaveBeenCalled();
	});

	it('supersedes an in-flight request when schedule() is called for a newer edit', async () => {
		vi.useFakeTimers();
		const results: string[] = [];
		let active = false;
		const runner = createLatestRunner<string>({
			onStart: () => {
				active = true;
			},
			onResult: (value) => results.push(value),
			onFinish: () => {
				active = false;
			}
		});

		const stale = deferred<string>();
		const p = runner.run(() => stale.promise);
		expect(active).toBe(true);

		runner.schedule(async () => 'fresh');
		expect(active).toBe(false);

		stale.resolve('stale');
		await p;
		expect(results).toEqual([]);

		await vi.advanceTimersByTimeAsync(LIVE_TEST_DEBOUNCE_MS);
		expect(results).toEqual(['fresh']);
		expect(active).toBe(false);
	});
});

describe('add rule helpers', () => {
	it('deduplicates extra shared files when choosing targets for new rules', () => {
		expect(addRuleTargets([own, anna, shared, extraShared])).toEqual([own, anna, shared]);
		expect(addRuleTargets([shared])).toEqual([shared]);
	});

	it('omits personal files from addRuleTargets in single-person setups', () => {
		expect(addRuleTargets([own, shared], true)).toEqual([shared]);
		expect(addRuleTargets([own, shared, extraShared], true)).toEqual([shared]);
		expect(addRuleTargets([shared], true)).toEqual([shared]);
		expect(addRuleTargets([], true)).toEqual([]);
	});

	it('defaults to the filtered owner file, otherwise the shared file', () => {
		expect(defaultRuleFile([own, anna, shared], 'Anna')).toBe('rules.anna.yaml');
		expect(defaultRuleFile([own, anna, shared], '')).toBe('rules.yaml');
		expect(defaultRuleFile([own, anna], '')).toBe('rules.lukas.yaml');
		expect(defaultRuleFile([], '')).toBe('');
	});

	it('builds the /api/settings/rules/add payload with account and kind normalization', () => {
		const draft = {
			file: 'rules.yaml',
			match: 'KONSUM',
			category: 'Groceries',
			direction: 'out' as const,
			account: ' Migros ',
			kind: 'expense',
			first: true
		};
		expect(addedRulePayload(draft)).toEqual({
			file: 'rules.yaml',
			match: 'KONSUM',
			category: 'Groceries',
			direction: 'out',
			account: 'Migros',
			kind: 'expense',
			first: true,
			apply: true
		});
		expect(addedRulePayload({ ...draft, account: '', kind: '' }, false)).toEqual({
			file: 'rules.yaml',
			match: 'KONSUM',
			category: 'Groceries',
			direction: 'out',
			account: '',
			kind: null,
			first: true,
			apply: false
		});
	});

	it('merges, deduplicates, filters, and builds custom account options', () => {
		const options = ruleAccountOptions(
			['Revolut CHF', 'Migros', '  ', 'revolut chf'],
			[{ account: 'Neon CHF' }, { account: 'migros' }, { account: '' }]
		);
		expect(options).toEqual(['Migros', 'Neon CHF', 'Revolut CHF']);

		expect(filterAccountOptions(options, '')).toEqual(options);
		expect(filterAccountOptions(options, 'chf rev')).toEqual(['Revolut CHF']);
		expect(filterAccountOptions(['Café Bank'], 'cafe')).toEqual(['Café Bank']);

		expect(customAccountOption(options, '')).toBeNull();
		expect(customAccountOption(options, '   ')).toBeNull();
		expect(customAccountOption(options, 'migros')).toBeNull();
		expect(customAccountOption(options, ' PostFinance CHF ')).toBe('PostFinance CHF');
		expect(customAccountOption(['Migros Bank'], 'Migros')).toBe('Migros');
	});
});

describe('appliedStatus', () => {
	it('formats updated row counts in English and Italian and omits zero', () => {
		expect(appliedStatus(undefined)).toBeNull();
		expect(appliedStatus(0)).toBeNull();
		expect(appliedStatus(1)).toBe('Updated 1 transaction.');
		expect(appliedStatus(12)).toBe('Updated 12 transactions.');

		setLanguage('it');
		try {
			expect(appliedStatus(0)).toBeNull();
			expect(appliedStatus(1)).toBe('Aggiornato 1 movimento.');
			expect(appliedStatus(12)).toBe('Aggiornati 12 movimenti.');
		} finally {
			setLanguage('en');
		}
	});
});

describe('rule search and facet filtering helpers', () => {
	const customRule = (file: RulesFile, position: number, overrides: Partial<Rule> = {}): Rule => ({
		...rule(file, position),
		...overrides
	});

	it('detects when any search or facet filter is active', () => {
		expect(isRuleFilterActive({ ...DEFAULT_RULE_FILTERS })).toBe(false);
		expect(isRuleFilterActive({ ...DEFAULT_RULE_FILTERS, query: '   \t ' })).toBe(false);
		expect(isRuleFilterActive({ ...DEFAULT_RULE_FILTERS, query: 'cafe' })).toBe(true);
		expect(isRuleFilterActive({ ...DEFAULT_RULE_FILTERS, category: 'Groceries' })).toBe(true);
		expect(isRuleFilterActive({ ...DEFAULT_RULE_FILTERS, direction: 'out' })).toBe(true);
		expect(isRuleFilterActive({ ...DEFAULT_RULE_FILTERS, direction: 'in' })).toBe(true);
		expect(isRuleFilterActive({ ...DEFAULT_RULE_FILTERS, direction: 'both' })).toBe(true);
		expect(isRuleFilterActive({ ...DEFAULT_RULE_FILTERS, file: shared.key })).toBe(true);
	});

	it('matches queries accent- and case-insensitively across match, category, and account without cross-field boundary false positives', () => {
		const r = customRule(shared, 1, {
			match: 'CAFÉ|ZÜRICH',
			category: 'Eating out',
			account: 'Revolut CHF',
			direction: 'out'
		});

		expect(matchesRuleFilter(r, { ...DEFAULT_RULE_FILTERS, query: 'cafe zurich' })).toBe(true);
		expect(matchesRuleFilter(r, { ...DEFAULT_RULE_FILTERS, query: 'EATING revolut' })).toBe(true);
		expect(matchesRuleFilter(r, { ...DEFAULT_RULE_FILTERS, query: 'chf café' })).toBe(true);
		expect(matchesRuleFilter(r, { ...DEFAULT_RULE_FILTERS, query: '   ' })).toBe(true);
		expect(matchesRuleFilter(r, { ...DEFAULT_RULE_FILTERS, query: 'zurich migros' })).toBe(false);

		// Cross-field boundary check: 'FOO' + 'BAR' must not match 'ooba'.
		const boundary = customRule(shared, 2, { match: 'FOO', category: 'BAR', account: 'BAZ' });
		expect(matchesRuleFilter(boundary, { ...DEFAULT_RULE_FILTERS, query: 'ooba' })).toBe(false);
		expect(matchesRuleFilter(boundary, { ...DEFAULT_RULE_FILTERS, query: 'arbaz' })).toBe(false);
		expect(matchesRuleFilter(boundary, { ...DEFAULT_RULE_FILTERS, query: 'foo bar baz' })).toBe(
			true
		);

		// Matches kind raw token and localized kind label in EN and IT.
		const kindRule = customRule(shared, 3, {
			match: 'WIRE',
			category: 'Gifts',
			kind: 'transfer'
		});
		expect(matchesRuleFilter(kindRule, { ...DEFAULT_RULE_FILTERS, query: 'transfer' })).toBe(true);
		expect(matchesRuleFilter(kindRule, { ...DEFAULT_RULE_FILTERS, query: 'transfers' })).toBe(true);
		setLanguage('it');
		try {
			expect(matchesRuleFilter(kindRule, { ...DEFAULT_RULE_FILTERS, query: 'trasferimenti' })).toBe(
				true
			);
		} finally {
			setLanguage('en');
		}
	});

	it('distinguishes All, Money out, Money in, and Both directions and combines facets', () => {
		const outRule = customRule(shared, 1, {
			match: 'KONSUM',
			category: 'Groceries',
			direction: 'out'
		});
		const inRule = customRule(shared, 2, { match: 'ACME', category: 'Salary', direction: 'in' });
		const bothRule = customRule(own, 1, {
			match: 'TWINT',
			category: 'Eating out',
			direction: '',
			account: 'Migros'
		});

		for (const candidate of [outRule, inRule, bothRule]) {
			expect(matchesRuleFilter(candidate, { ...DEFAULT_RULE_FILTERS, direction: 'all' })).toBe(
				true
			);
		}
		expect(matchesRuleFilter(outRule, { ...DEFAULT_RULE_FILTERS, direction: 'out' })).toBe(true);
		expect(matchesRuleFilter(inRule, { ...DEFAULT_RULE_FILTERS, direction: 'out' })).toBe(false);
		expect(matchesRuleFilter(bothRule, { ...DEFAULT_RULE_FILTERS, direction: 'out' })).toBe(false);

		expect(matchesRuleFilter(inRule, { ...DEFAULT_RULE_FILTERS, direction: 'in' })).toBe(true);
		expect(matchesRuleFilter(bothRule, { ...DEFAULT_RULE_FILTERS, direction: 'in' })).toBe(false);

		expect(matchesRuleFilter(bothRule, { ...DEFAULT_RULE_FILTERS, direction: 'both' })).toBe(true);
		expect(matchesRuleFilter(outRule, { ...DEFAULT_RULE_FILTERS, direction: 'both' })).toBe(false);
		expect(matchesRuleFilter(inRule, { ...DEFAULT_RULE_FILTERS, direction: 'both' })).toBe(false);

		// Combined facets (file + category + direction + query)
		expect(
			matchesRuleFilter(bothRule, {
				query: 'migros',
				category: 'Eating out',
				direction: 'both',
				file: own.key
			})
		).toBe(true);
		expect(
			matchesRuleFilter(bothRule, {
				query: 'migros',
				category: 'Eating out',
				direction: 'both',
				file: shared.key
			})
		).toBe(false);
	});

	it('preserves empty personal groups when unfiltered and hides zero-match groups when filtering', () => {
		const sharedRules = [
			customRule(shared, 1, { match: 'KONSUM', category: 'Groceries', direction: 'out' }),
			customRule(shared, 2, { match: 'ACME', category: 'Salary', direction: 'in' })
		];
		const lukasRules = [
			customRule(own, 1, { match: 'KONSUM CITY', category: 'Groceries', direction: 'out' })
		];
		const multiGroups = visibleRuleGroups(
			[own, anna, shared],
			[...lukasRules, ...sharedRules],
			false
		);

		// Unfiltered keeps Anna's empty personal section intact.
		expect(filterRuleGroups(multiGroups, { ...DEFAULT_RULE_FILTERS })).toEqual(multiGroups);
		expect(totalRulesCount(multiGroups)).toBe(3);

		// Query filter omits Anna's empty section and non-matching rules.
		const groceries = filterRuleGroups(multiGroups, {
			...DEFAULT_RULE_FILTERS,
			query: 'konsum'
		});
		expect(groceries).toEqual([
			{ file: own, rules: [lukasRules[0]] },
			{ file: shared, rules: [sharedRules[0]] }
		]);
		expect(totalRulesCount(groceries)).toBe(2);

		// File filter isolates Lukas's file even if Anna is empty.
		expect(filterRuleGroups(multiGroups, { ...DEFAULT_RULE_FILTERS, file: anna.key })).toEqual([]);
		expect(filterRuleGroups(multiGroups, { ...DEFAULT_RULE_FILTERS, file: own.key })).toEqual([
			{ file: own, rules: lukasRules }
		]);

		// Single-person flat and leftover personal setups filter cleanly.
		const singleFlat = visibleRuleGroups([shared], sharedRules, true);
		expect(filterRuleGroups(singleFlat, { ...DEFAULT_RULE_FILTERS, direction: 'in' })).toEqual([
			{ file: shared, rules: [sharedRules[1]] }
		]);

		const singleLeftover = visibleRuleGroups([own, shared], [...lukasRules, ...sharedRules], true);
		expect(
			filterRuleGroups(singleLeftover, { ...DEFAULT_RULE_FILTERS, category: 'Salary' })
		).toEqual([{ file: shared, rules: [sharedRules[1]] }]);
	});

	it('derives ruleCategoryOptions in taxonomy order, deduplicates dual-side leaves, and filters accent-insensitively', () => {
		const leaves: Headed[] = [
			{ heading: 'Food', side: 'expenses', names: ['Groceries', 'Eating out', 'Café & Bars'] },
			{ heading: 'Other', side: 'expenses', names: ['Refunds'] },
			{ heading: 'Income', side: 'income', names: ['Salary', 'Refunds'] }
		];
		const list = [
			customRule(shared, 1, { category: 'Salary' }),
			customRule(shared, 2, { category: 'Groceries' }),
			customRule(shared, 3, { category: 'Groceries' }),
			customRule(shared, 4, { category: 'Refunds' }),
			customRule(shared, 5, { category: 'Café & Bars' }),
			customRule(shared, 6, { category: 'Zebra custom' }),
			customRule(shared, 7, { category: 'Alpha custom' })
		];

		const options = ruleCategoryOptions(list, leaves);
		expect(options).toEqual([
			{ name: 'Groceries', count: 2 },
			{ name: 'Café & Bars', count: 1 },
			{ name: 'Refunds', count: 1 },
			{ name: 'Salary', count: 1 },
			{ name: 'Alpha custom', count: 1 },
			{ name: 'Zebra custom', count: 1 }
		]);

		expect(filterCategoryOptions(options, '')).toEqual(options);
		expect(filterCategoryOptions(options, '   ')).toEqual(options);
		expect(filterCategoryOptions(options, 'cafe')).toEqual([{ name: 'Café & Bars', count: 1 }]);
		expect(filterCategoryOptions(options, 'bars cafe')).toEqual([
			{ name: 'Café & Bars', count: 1 }
		]);
		expect(filterCategoryOptions(options, 'unknown')).toEqual([]);
	});

	it('formats localized rulesMatchSummary in English and Italian', () => {
		expect(rulesMatchSummary(0, 1)).toBe('Showing 0 of 1 rule');
		expect(rulesMatchSummary(1, 1)).toBe('Showing 1 of 1 rule');
		expect(rulesMatchSummary(1, 84)).toBe('Showing 1 of 84 rules');
		expect(rulesMatchSummary(12, 84)).toBe('Showing 12 of 84 rules');

		setLanguage('it');
		try {
			expect(rulesMatchSummary(0, 1)).toBe('Regole visibili: 0 su 1');
			expect(rulesMatchSummary(1, 1)).toBe('Regole visibili: 1 su 1');
			expect(rulesMatchSummary(1, 84)).toBe('Regole visibili: 1 su 84');
			expect(rulesMatchSummary(12, 84)).toBe('Regole visibili: 12 su 84');
		} finally {
			setLanguage('en');
		}
	});
});
