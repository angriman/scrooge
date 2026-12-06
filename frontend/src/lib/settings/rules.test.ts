import { afterEach, describe, expect, it, vi } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Rule, RulesFile } from '#lib/types.js';
import {
	LIVE_TEST_DEBOUNCE_MS,
	addRuleTargets,
	addedRulePayload,
	appliedStatus,
	byFile,
	changes,
	createLatestRunner,
	defaultRuleFile,
	directionName,
	distinctDescription,
	draftOf,
	edited,
	fileNote,
	fileOwner,
	fileTitle,
	isFlatSingleRules,
	matchesName,
	moveTargets,
	moved,
	movedTo,
	patternRowMeta,
	ruleKey,
	ruleScope,
	testQuery,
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
	it('is only one when something differs', () => {
		const shown = rule(shared, 1);
		expect(changes(shown, draftOf(shown))).toBe(false);
		expect(changes(shown, { ...draftOf(shown), direction: 'out' })).toBe(true);
	});

	it('sends the rule as it was shown, and what it becomes', () => {
		const draft = { match: 'KONSUM|COOP', category: 'Groceries', direction: 'out' as const };
		expect(edited(rule(shared, 2), draft)).toEqual({
			file: 'rules.yaml',
			position: 2,
			version: 'v2',
			...draft,
			apply: true
		});
		expect(edited(rule(shared, 2), draft, false)).toEqual({
			file: 'rules.yaml',
			position: 2,
			version: 'v2',
			...draft,
			apply: false
		});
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

	it('builds the /api/settings/rules/add payload', () => {
		const draft = {
			file: 'rules.yaml',
			match: 'KONSUM',
			category: 'Groceries',
			direction: 'out' as const,
			first: true
		};
		expect(addedRulePayload(draft)).toEqual({
			...draft,
			apply: true
		});
		expect(addedRulePayload(draft, false)).toEqual({
			...draft,
			apply: false
		});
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
