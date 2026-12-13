import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Headed } from '#lib/types.js';
import CategoryFilterPicker from './CategoryFilterPicker.svelte';
import {
	CATEGORY_VALUE_SEP,
	EMPTY_CATEGORY_VALUE,
	buildCategoryFilterGroups,
	categoryItemValue,
	findActiveCategoryValue,
	firstCategoryValue,
	isActiveCategory,
	searchCategoryFilter
} from './categoryFilter.js';
import { tokenizeText } from './merchants.js';

afterEach(() => {
	setLanguage('en');
});

const enSideLabels = { income: 'Income', transfer: 'Between accounts' };
const itSideLabels = { income: 'Entrate', transfer: 'Tra conti' };

const enCategories: Headed[] = [
	{ heading: 'Home', names: ['Home', 'Rent', 'Utilities', 'Household', 'Cleaning'] },
	{ heading: 'Food', names: ['Food', 'Groceries'] },
	{ heading: 'Car', names: ['Car', 'Car insurance', 'Parking and tolls', 'Fuel'] },
	{ heading: 'Leisure & sport', names: ['Leisure & sport', 'Activities', 'Sport'] },
	{
		heading: 'Health',
		names: ['Health', 'Health insurance', 'Dentist', 'Doctor/Pharmacy', 'Personal care']
	},
	{ heading: 'Taxes & insurance', names: ['Taxes & insurance', 'Insurance', 'Taxes', 'Paperwork'] },
	{ heading: 'Banking', names: ['Banking', 'Fees', 'Withholding tax', 'Interest charged'] },
	{ heading: 'Investments', names: ['Investments', 'Trading'] },
	{ heading: 'Uncategorized', names: ['Uncategorized'] },
	{
		heading: 'Income',
		names: ['Salary', 'Dividends', 'Interest', 'Trading', 'Fees', 'Investments', 'Uncategorized']
	},
	{
		heading: 'Transfer',
		names: ['Revolut top-up', 'IBKR top-up', 'Buy EUR', 'Withdrawals', 'Own transfer']
	}
];

const itCategories: Headed[] = [
	{ heading: 'Casa', names: ['Casa', 'Affitto', 'Utenze'] },
	{ heading: 'Alimentari', names: ['Alimentari', 'Spesa', 'Caffè'] },
	{ heading: 'Svago e sport', names: ['Svago e sport', 'Attività/Svago', 'Sport'] },
	{ heading: 'Salute', names: ['Salute', 'Assicurazione sanitaria', 'Medico/Farmacia'] },
	{ heading: 'Banca e broker', names: ['Banca e broker', 'Commissioni', 'Ritenute'] },
	{ heading: 'Non classificato', names: ['Non classificato'] },
	{ heading: 'Income', names: ['Stipendio', 'Commissioni', 'Non classificato'] },
	{ heading: 'Transfer', names: ['Topup Revolut', 'Prelievi', 'Giroconto'] }
];

describe('categoryFilter taxonomy normalization and helpers', () => {
	it('localizes Income/Transfer headings, skips empty groups, and marks only multi-leaf expense parents as groups', () => {
		const groups = buildCategoryFilterGroups(
			[
				...enCategories,
				{ heading: 'Empty group', names: [] },
				{ heading: 'Pets', names: ['Pets'] }
			],
			enSideLabels
		);

		expect(groups.map((g) => g.label)).not.toContain('Empty group');
		expect(groups.find((g) => g.side === 'income')?.label).toBe('Income');
		expect(groups.find((g) => g.side === 'transfer')?.label).toBe('Between accounts');

		// Multi-leaf expense parents carry isGroup = true.
		const homeEntries = groups.find((g) => g.heading === 'Home')?.entries ?? [];
		expect(homeEntries[0]).toMatchObject({ name: 'Home', isGroup: true });
		expect(homeEntries.slice(1).every((e) => !e.isGroup)).toBe(true);

		const investmentsEntries = groups.find((g) => g.heading === 'Investments')?.entries ?? [];
		expect(investmentsEntries.find((e) => e.name === 'Investments')?.isGroup).toBe(true);
		expect(investmentsEntries.find((e) => e.name === 'Trading')?.isGroup).toBe(false);

		// Single-item groups (Uncategorized, custom single-leaf Pets) omit the group hint.
		expect(groups.find((g) => g.heading === 'Uncategorized')?.entries[0]?.isGroup).toBe(false);
		expect(groups.find((g) => g.heading === 'Pets')?.entries[0]?.isGroup).toBe(false);

		// Income and Transfer entries never get isGroup even if named like their heading.
		const syntheticIncome = buildCategoryFilterGroups(
			[{ heading: 'Income', names: ['Income', 'Salary'] }],
			enSideLabels
		);
		expect(syntheticIncome[0].entries.every((e) => !e.isGroup)).toBe(true);
	});

	it('suppresses isGroup on leaf-only callers when markParentGroups is false', () => {
		const groups = buildCategoryFilterGroups(
			[
				{ heading: 'Investments', side: 'expenses', names: ['Investments', 'Trading'] },
				{ heading: 'Pets', side: 'expenses', names: ['Pets'] },
				{ heading: 'Income', side: 'income', names: ['Salary', 'Trading'] }
			],
			enSideLabels,
			{ markParentGroups: false }
		);

		expect(groups.flatMap((g) => g.entries).every((e) => !e.isGroup)).toBe(true);
		const values = groups.flatMap((g) => g.entries.map((e) => e.value));
		expect(values).toContain('Investments^@Investments');
		expect(values).toContain('Investments^@Trading');
		expect(values).toContain('Income^@Trading');
		expect(EMPTY_CATEGORY_VALUE).not.toContain('\u0000');
		expect(values).not.toContain(EMPTY_CATEGORY_VALUE);
	});

	it('localizes raw Income and Transfer headings in Italian while preserving expense headings', () => {
		const groups = buildCategoryFilterGroups(itCategories, itSideLabels);
		expect(groups.find((g) => g.heading === 'Casa')?.label).toBe('Casa');
		expect(groups.find((g) => g.side === 'income')?.label).toBe('Entrate');
		expect(groups.find((g) => g.side === 'transfer')?.label).toBe('Tra conti');
	});

	it('builds unique CSS.escape-safe composite item values so dual-side names never collide', () => {
		const groups = buildCategoryFilterGroups(enCategories, enSideLabels);
		const allValues = groups.flatMap((g) => g.entries.map((e) => e.value));

		expect(new Set(allValues).size).toBe(allValues.length);
		expect(allValues.every((v) => !v.includes('\u0000'))).toBe(true);
		expect(categoryItemValue('Banking', 'Fees')).toBe(`Banking${CATEGORY_VALUE_SEP}Fees`);
		expect(allValues).toContain('Banking^@Fees');
		expect(allValues).toContain('Income^@Fees');
		expect(allValues).toContain('Investments^@Trading');
		expect(allValues).toContain('Income^@Trading');
		expect(allValues).toContain('Investments^@Investments');
		expect(allValues).toContain('Income^@Investments');
		expect(allValues).toContain('Uncategorized^@Uncategorized');
		expect(allValues).toContain('Income^@Uncategorized');
	});

	it('locates active and first category values case-insensitively', () => {
		const groups = buildCategoryFilterGroups(enCategories, enSideLabels);

		expect(firstCategoryValue(groups)).toBe('Home^@Home');
		expect(firstCategoryValue([])).toBe('');
		expect(findActiveCategoryValue(groups, 'groceries')).toBe('Food^@Groceries');
		expect(findActiveCategoryValue(groups, '  FEES ')).toBe('Banking^@Fees');
		expect(findActiveCategoryValue(groups, 'nonexistent')).toBe('');
		expect(findActiveCategoryValue(groups, '   ')).toBe('');

		expect(isActiveCategory('Groceries', 'groceries')).toBe(true);
		expect(isActiveCategory('Fees', '  FEES ')).toBe(true);
		expect(isActiveCategory('Rent', '')).toBe(false);
		expect(isActiveCategory('Rent', 'Groceries')).toBe(false);
	});

	it('tokenizes text across spaces and /, &, - punctuation while folding diacritics', () => {
		expect(tokenizeText('Doctor/Pharmacy')).toEqual(['doctor', 'pharmacy']);
		expect(tokenizeText('Leisure & sport')).toEqual(['leisure', 'sport']);
		expect(tokenizeText('Revolut top-up')).toEqual(['revolut', 'top', 'up']);
		expect(tokenizeText('Attività/Svago')).toEqual(['attivita', 'svago']);
		expect(tokenizeText('   ')).toEqual([]);
		expect(tokenizeText('/')).toEqual([]);
		expect(tokenizeText('& - /')).toEqual([]);
	});
});

describe('categoryFilter 6-tier search and ranking', () => {
	const enGroups = buildCategoryFilterGroups(enCategories, enSideLabels);
	const itGroups = buildCategoryFilterGroups(itCategories, itSideLabels);

	it('ranks exact -> prefix -> word-start -> substring -> cross-field -> group-only, keeping taxonomy order inside each tier', () => {
		// Exact name ("home") comes before group-only leaves ("Rent", "Utilities", ...).
		expect(searchCategoryFilter(enGroups, 'home').map((h) => h.name)).toEqual([
			'Home',
			'Rent',
			'Utilities',
			'Household',
			'Cleaning'
		]);

		// Prefix ("groc") finds Groceries immediately.
		expect(searchCategoryFilter(enGroups, 'groc').map((h) => h.name)).toEqual(['Groceries']);

		// Prefix ("Insurance") before word-start ("Car insurance", "Health insurance", "Taxes & insurance")
		// before group-only ("Taxes", "Paperwork").
		expect(searchCategoryFilter(enGroups, 'ins').map((h) => h.name)).toEqual([
			'Insurance',
			'Car insurance',
			'Health insurance',
			'Taxes & insurance',
			'Taxes',
			'Paperwork'
		]);

		// Word-start ("taxes & insurance") before cross-field ("Insurance", "Taxes") before group-only ("Paperwork").
		expect(searchCategoryFilter(enGroups, 'taxes ins').map((h) => h.name)).toEqual([
			'Taxes & insurance',
			'Insurance',
			'Taxes',
			'Paperwork'
		]);

		// Substring ("ance") ranks name matches ahead of group-only leaves.
		expect(searchCategoryFilter(enGroups, 'ance').map((h) => h.name)).toEqual([
			'Car insurance',
			'Health insurance',
			'Taxes & insurance',
			'Insurance',
			'Taxes',
			'Paperwork'
		]);
	});

	it('matches word starts across /, &, and - separators', () => {
		expect(searchCategoryFilter(enGroups, 'pharmacy').map((h) => h.name)).toEqual([
			'Doctor/Pharmacy'
		]);
		expect(searchCategoryFilter(enGroups, 'top-up').map((h) => h.name)).toEqual([
			'Revolut top-up',
			'IBKR top-up'
		]);
		// "Leisure & sport" (word-start) before "Sport" (cross-field: group + name) before "Activities" (group-only).
		expect(searchCategoryFilter(enGroups, 'leisure sport').map((h) => h.name)).toEqual([
			'Leisure & sport',
			'Sport',
			'Activities'
		]);
	});

	it('supports cross-field queries and both localized and raw English group headings', () => {
		// Cross-field "income fees" narrows strictly to Income -> Fees, excluding Banking -> Fees.
		const incomeFees = searchCategoryFilter(enGroups, 'income fees');
		expect(incomeFees.map((h) => h.value)).toEqual(['Income^@Fees']);

		// "transfer" matches Own transfer (word-start) first, then the rest of Transfer (group-only).
		expect(searchCategoryFilter(enGroups, 'transfer').map((h) => h.name)).toEqual([
			'Own transfer',
			'Revolut top-up',
			'IBKR top-up',
			'Buy EUR',
			'Withdrawals'
		]);

		// Localized English transfer heading ("Between accounts") matches all Transfer items.
		expect(searchCategoryFilter(enGroups, 'between').map((h) => h.name)).toEqual([
			'Revolut top-up',
			'IBKR top-up',
			'Buy EUR',
			'Withdrawals',
			'Own transfer'
		]);

		// In Italian, "tra conti", "transfer", and "between" all match Transfer items.
		for (const query of ['tra conti', 'transfer', 'between']) {
			expect(
				searchCategoryFilter(itGroups, query).map((h) => h.name),
				query
			).toEqual(['Topup Revolut', 'Prelievi', 'Giroconto']);
		}

		// Cross-field in Italian: "entrate commissioni" narrows strictly to Income -> Commissioni.
		expect(searchCategoryFilter(itGroups, 'entrate commissioni').map((h) => h.value)).toEqual([
			'Income^@Commissioni'
		]);
	});

	it('handles accents, whitespace-only, punctuation-only, and unmatched queries cleanly', () => {
		expect(searchCategoryFilter(itGroups, 'attivita').map((h) => h.name)).toEqual([
			'Attività/Svago'
		]);
		expect(searchCategoryFilter(itGroups, 'caffe').map((h) => h.name)).toEqual(['Caffè']);
		expect(searchCategoryFilter(enGroups, '')).toEqual([]);
		expect(searchCategoryFilter(enGroups, '   ')).toEqual([]);
		expect(searchCategoryFilter(enGroups, 'zzzzz')).toEqual([]);

		// Punctuation-only queries fall back to foldedQuery so literal separators match.
		expect(searchCategoryFilter(enGroups, '/').map((h) => h.name)).toEqual(['Doctor/Pharmacy']);
		expect(searchCategoryFilter(enGroups, '-').map((h) => h.name)).toEqual([
			'Revolut top-up',
			'IBKR top-up'
		]);
		expect(searchCategoryFilter(enGroups, '&').map((h) => h.name)).toEqual([
			'Leisure & sport',
			'Taxes & insurance',
			'Activities',
			'Sport',
			'Insurance',
			'Taxes',
			'Paperwork'
		]);
	});
});

describe('CategoryFilterPicker.svelte SSR and design invariants', () => {
	it('renders grouped Browse view in English with Group hints, active highlight, and unique dual-side values', () => {
		const { body } = render(CategoryFilterPicker, {
			props: {
				current: 'groceries',
				categories: enCategories,
				onpick: () => {}
			}
		});

		expect(body).toContain('placeholder="Search categories…"');
		expect(body).toContain('aria-label="Categories"');
		expect(body).toContain('Between accounts');
		// Multi-leaf parent group shows subtle Group hint; single-item Uncategorized does not.
		expect(body).toContain('>Group<');
		const uncatBlock =
			body.match(/data-value="Uncategorized\^@Uncategorized"[\s\S]*?<\/div>/)?.[0] ?? '';
		expect(uncatBlock).toContain('Uncategorized');
		expect(uncatBlock).not.toContain('>Group<');

		// Dual-side Fees rows have distinct composite values.
		expect(body).toContain('data-value="Banking^@Fees"');
		expect(body).toContain('data-value="Income^@Fees"');

		// Active category ("groceries" matched case-insensitively) is highlighted with chosen sr-only text.
		const groceriesItem =
			body.match(/<div[^>]*data-value="Food\^@Groceries"[^>]*role="option"[\s\S]*?<\/div>/)?.[0] ??
			body.match(/<div[^>]*role="option"[^>]*data-value="Food\^@Groceries"[\s\S]*?<\/div>/)?.[0] ??
			'';
		expect(groceriesItem).toContain('aria-selected="true"');
		expect(groceriesItem).toContain('(chosen)');
	});

	it('renders localized Italian headings, Group hint, aria labels, and chosen indicator', () => {
		setLanguage('it');
		const { body } = render(CategoryFilterPicker, {
			props: {
				current: 'Spesa',
				categories: itCategories,
				onpick: () => {}
			}
		});

		expect(body).toContain('placeholder="Cerca categorie…"');
		expect(body).toContain('aria-label="Categorie"');
		expect(body).toContain('Entrate');
		expect(body).toContain('Tra conti');
		expect(body).toContain('>Gruppo<');
		expect(body).toContain('(selezionato)');
		// Raw untranslated English headings do not leak into visible group headings.
		expect(body).not.toContain('>Income<');
		expect(body).not.toContain('>Transfer<');
	});

	it('enforces scrooge-ui touch targets, focus rings, viewport clamping, and keyboard/pointer hygiene', () => {
		const source = readFileSync(new URL('./CategoryFilterPicker.svelte', import.meta.url), 'utf8');
		const inputSource = readFileSync(
			new URL('./CommandSearchInput.svelte', import.meta.url),
			'utf8'
		);
		const markup = source.slice(source.indexOf('</script>'));

		expect(source).toContain('<CommandSearchInput');
		expect(source).toContain('scheduleCommandHighlightRestore');
		expect(source).toContain('shouldFilter={false}');
		expect(source).toContain('loop');
		expect(source).toContain('--bits-popover-content-available-height');
		expect(source).toContain('overscroll-contain');
		expect(source).toContain('min-h-11');
		expect(source).toContain('motion-reduce:transition-none');
		expect(source).toContain('role="status"');
		expect(source).toContain("t('transactions.pickerNoMatches')");
		expect(inputSource).toContain('size-11');
		expect(inputSource).toContain('sm:size-7');
		expect(inputSource).toContain('focus-visible:ring-2');
		expect(inputSource).toContain('focus-visible:ring-focus');
		expect(inputSource).toContain('focusIfFinePointer');
		expect(inputSource).toContain("event.key === 'Enter'");
		expect(inputSource).toContain('event.stopPropagation()');
		// Never wraps input and clear button inside one <label>.
		expect(markup).not.toMatch(/<label[\s>]/);
	});

	it('supports leaf-only mode without Group badges and optional empty/default row selection in EN and IT', () => {
		const unsetEn = render(CategoryFilterPicker, {
			props: {
				current: '',
				categories: enCategories,
				markParentGroups: false,
				emptyLabel: 'Groceries',
				emptyHint: 'Default',
				selectEmptyOnUnset: true,
				onpick: () => {}
			}
		}).body;

		expect(unsetEn).not.toContain('>Group<');
		expect(unsetEn).toContain(`data-value="${EMPTY_CATEGORY_VALUE}"`);
		expect(unsetEn).toContain('data-command-separator');
		const emptyPattern = new RegExp(
			`<div[^>]*data-value="${EMPTY_CATEGORY_VALUE.replace('^', '\\^')}"[^>]*>[\\s\\S]*?<\\/div>`
		);
		const emptyOptionEn = unsetEn.match(emptyPattern)?.[0] ?? '';
		expect(emptyOptionEn).toContain('aria-selected="true"');
		expect(emptyOptionEn).toContain('Groceries');
		expect(emptyOptionEn).toContain('Default');
		expect(emptyOptionEn).toContain('(chosen)');

		const overriddenEn = render(CategoryFilterPicker, {
			props: {
				current: 'Rent',
				categories: enCategories,
				markParentGroups: false,
				emptyLabel: 'Groceries',
				emptyHint: 'Default',
				selectEmptyOnUnset: true,
				onpick: () => {}
			}
		}).body;
		const emptyOptionOverridden = overriddenEn.match(emptyPattern)?.[0] ?? '';
		expect(emptyOptionOverridden).toContain('aria-selected="false"');
		expect(emptyOptionOverridden).not.toContain('(chosen)');
		expect(overriddenEn).toContain('data-value="Home^@Rent"');

		setLanguage('it');
		const unsetIt = render(CategoryFilterPicker, {
			props: {
				current: '',
				categories: itCategories,
				markParentGroups: false,
				emptyLabel: 'Spesa',
				emptyHint: 'Predefinita',
				selectEmptyOnUnset: true,
				onpick: () => {}
			}
		}).body;
		expect(unsetIt).not.toContain('>Gruppo<');
		const emptyOptionIt = unsetIt.match(emptyPattern)?.[0] ?? '';
		expect(emptyOptionIt).toContain('aria-selected="true"');
		expect(emptyOptionIt).toContain('Predefinita');
		expect(emptyOptionIt).toContain('(selezionato)');

		// Empty categories list with emptyLabel omits the separator cleanly.
		const noGroups = render(CategoryFilterPicker, {
			props: {
				current: '',
				categories: [],
				markParentGroups: false,
				emptyLabel: 'Nessuna',
				selectEmptyOnUnset: true,
				onpick: () => {}
			}
		}).body;
		expect(noGroups).toContain(`data-value="${EMPTY_CATEGORY_VALUE}"`);
		expect(noGroups).not.toContain('data-command-separator');
	});
});
