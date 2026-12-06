import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Rule, RulesFile } from '#lib/types.js';
import {
	addRuleTargets,
	addedRulePayload,
	appliedStatus,
	byFile,
	changes,
	defaultRuleFile,
	directionName,
	draftOf,
	edited,
	fileNote,
	fileTitle,
	isFlatSingleRules,
	matchesName,
	moveTargets,
	moved,
	movedTo,
	ruleKey,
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
	it('leaves out what is not set', () => {
		expect(testQuery('acme', '', '').toString()).toBe('match=acme');
		expect(testQuery('a b', 'in', 'Anna').toString()).toBe('match=a+b&direction=in&owner=Anna');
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
