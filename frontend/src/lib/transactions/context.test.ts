import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setCurrencyDisplay } from '#lib/format/currency.svelte.js';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Transaction, TransactionsContext } from '#lib/types.js';
import Context from './Context.svelte';
import {
	barIndexAt,
	contextValueText,
	draw,
	flow,
	formatContextSpan,
	periodComparison,
	shortPeriodLabel
} from './context.js';

const here = dirname(fileURLToPath(import.meta.url));

afterEach(() => {
	setLanguage('en');
	setCurrencyDisplay('symbol');
});

const months = (...amounts: string[]) =>
	amounts.map((amount, index) => ({ month: `2026-${String(index + 1).padStart(2, '0')}`, amount }));

describe('the chart of one category, merchant or account', () => {
	it('gives each month a bar of its share of the largest, side by side', () => {
		const drawn = draw(months('50.00', '100.00', '0.00', '25.00'), null, false, 400, 80);
		expect(drawn.top).toBe(100);
		expect(drawn.bars.map((bar) => bar.height)).toEqual([40, 80, 0, 20]);
		expect(drawn.bars.map((bar) => bar.y)).toEqual([40, 0, 80, 60]);
		expect(drawn.bars.map((bar) => bar.x)).toEqual([15, 115, 215, 315]);
		expect(drawn.bars.every((bar) => bar.width === 70 && !bar.partial)).toBe(true);
		expect(drawn.usual).toBeNull();
	});

	it('runs the usual month across, and reaches higher when it is the largest', () => {
		const drawn = draw(months('100.00', '50.00'), '200.00', false, 200, 100);
		expect(drawn.top).toBe(200);
		expect(drawn.usual).toBe(0);
		expect(drawn.bars.map((bar) => bar.height)).toEqual([50, 25]);
		expect(draw(months('100.00'), '25.00', false, 10, 100).usual).toBe(75);
	});

	it('marks the last month when it is not over', () => {
		const drawn = draw(months('10.00', '20.00', '5.00'), null, true, 300, 60);
		expect(drawn.bars.map((bar) => bar.partial)).toEqual([false, false, true]);
	});

	it('draws a month where more came back than went out as nothing, and a tiny one as a line', () => {
		const drawn = draw(months('-30.00', '0.01', '1000.00'), '-5.00', false, 300, 100);
		expect(drawn.bars.map((bar) => bar.height)).toEqual([0, 1, 100]);
		expect(drawn.usual).toBe(100);
	});

	it('marks active-range bars inRange and dims out-of-range bars when range is supplied', () => {
		const unscoped = draw(months('10.00', '20.00', '30.00'), null, false, 300, 60);
		expect(unscoped.bars.map((bar) => bar.inRange)).toEqual([true, true, true]);

		const scoped = draw(months('10.00', '20.00', '30.00', '40.00'), null, false, 400, 60, false, {
			first: '2026-02-01',
			last: '2026-03-31'
		});
		expect(scoped.bars.map((bar) => bar.inRange)).toEqual([false, true, true, false]);
	});

	it('computes periodComparison deltas, percents, zero-prior guards, and semantic tones', () => {
		// Spending rose +20%: caution tone.
		expect(periodComparison('1200.00', '1000.00', false, 'CHF', '2025')).toEqual({
			priorLabel: '2025',
			priorAmount: '1000.00',
			delta: '200.00',
			signed: true,
			deltaText: '+200 Fr.',
			percentText: '+20%',
			tone: 'text-caution'
		});
		// Income rose +20%: gain tone.
		expect(periodComparison('6000.00', '5000.00', true, 'CHF', '2025')).toEqual({
			priorLabel: '2025',
			priorAmount: '5000.00',
			delta: '1000.00',
			signed: true,
			deltaText: '+1’000 Fr.',
			percentText: '+20%',
			tone: 'text-gain'
		});
		// Zero prior avoids division by zero and omits percentage.
		expect(periodComparison('350.00', '0.00', false, 'CHF', '2025')).toEqual({
			priorLabel: '2025',
			priorAmount: '0.00',
			delta: '350.00',
			signed: true,
			deltaText: '+350 Fr.',
			percentText: null,
			tone: 'text-caution'
		});
		expect(periodComparison('0.00', '0.00', false, 'CHF', '2025')).toEqual({
			priorLabel: '2025',
			priorAmount: '0.00',
			delta: '0.00',
			signed: false,
			deltaText: '0 Fr.',
			percentText: null,
			tone: 'text-ink-secondary'
		});
		expect(periodComparison('1000.00', null, false, 'CHF', '2025')).toBeNull();
	});

	it('formats fallback context spans and shortens composite range labels', () => {
		expect(formatContextSpan('2025-01-01', '2025-12-31')).toBe('2025');
		expect(formatContextSpan('2026-01-01', '2026-08-20')).toBe('1 Jan – 20 Aug 2026');
		expect(formatContextSpan('2026-05-15', '2026-05-15')).toBe('15 May 2026');
		expect(shortPeriodLabel('Year to date · 1 Jan – 20 Aug 2026')).toBe('Year to date');
		expect(shortPeriodLabel('2025')).toBe('2025');
		expect(shortPeriodLabel(null)).toBeNull();
	});

	it('draws nothing at all without a month spent, and never divides by nothing', () => {
		const drawn = draw(months('0.00', '0.00'), '0.00', false, 100, 50);
		expect(drawn.top).toBe(1);
		expect(drawn.bars.map((bar) => bar.height)).toEqual([0, 0]);
		expect(drawn.usual).toBe(50);
		expect(draw([], null, true, 100, 50).bars).toEqual([]);
	});
});

describe('the net flow of an account', () => {
	it('draws a month below nothing down from the line of nothing', () => {
		const drawn = draw(months('300.00', '-100.00', '0.00'), '100.00', false, 300, 80, true);
		expect(drawn.top).toBe(300);
		expect(drawn.zero).toBe(60);
		expect(drawn.bars.map((bar) => [bar.y, bar.height, bar.negative])).toEqual([
			[0, 60, false],
			[60, 20, true],
			[60, 0, false]
		]);
		expect(drawn.usual).toBe(40);
	});

	it('reaches the bottom with the usual month when it is the smallest', () => {
		const drawn = draw(months('-10.00'), '-40.00', false, 10, 40, true);
		expect([drawn.zero, drawn.usual, drawn.top]).toEqual([0, 40, 0]);
		expect(drawn.bars.map((bar) => [bar.y, bar.height])).toEqual([[0, 10]]);
	});

	it('keeps the line of nothing at the bottom when nothing is below it', () => {
		const drawn = draw(months('50.00', '0.00'), null, true, 200, 50, true);
		expect(drawn.zero).toBe(50);
		expect(drawn.bars.map((bar) => bar.height)).toEqual([50, 0]);
		expect(draw(months('0.00'), '0.00', false, 10, 50, true).zero).toBe(50);
	});

	it('says what was put aside, or taken out, without its sign', () => {
		expect(flow('1200.50')).toEqual({ said: 'Put aside', amount: '1200.50' });
		expect(flow('0.00')).toEqual({ said: 'Put aside', amount: '0.00' });
		expect(flow('-80.00')).toEqual({ said: 'Taken out', amount: '80.00' });

		setLanguage('it');
		try {
			expect(flow('1200.50')).toEqual({ said: 'Accantonato', amount: '1200.50' });
			expect(flow('-80.00')).toEqual({ said: 'Prelevato', amount: '80.00' });
		} finally {
			setLanguage('en');
		}
	});
});

describe('contextValueText and Context component', () => {
	function makeContext(overrides: Partial<TransactionsContext> = {}): TransactionsContext {
		return {
			kind: 'account',
			name: 'Migros Bank',
			currency: 'CHF',
			net: true,
			earned: false,
			balance: '12345.67',
			months: [
				{ month: '2026-09', amount: '-100.40' },
				{ month: '2026-10', amount: '1234.60' }
			],
			usual: '500.00',
			this_month: '1234.60',
			through: '2026-10-31',
			partial: false,
			merchants: [{ name: 'Coop', amount: '450.00', count: 5 }],
			errors: [],
			...overrides
		};
	}

	it('formats aria-valuetext with rounded Swiss grouping and currency display mode', () => {
		expect(contextValueText('2026-10', '1234.60', 'CHF')).toBe('October 2026: 1’235 Fr.');
		expect(contextValueText('2026-10', '1234.50', 'EUR')).toBe('October 2026: 1’234 €');
		expect(contextValueText('2026-01', '-100.40', 'USD')).toBe('January 2026: −100 $');

		setCurrencyDisplay('code');
		expect(contextValueText('2026-10', '1234.60', 'CHF')).toBe('October 2026: 1’235 CHF');

		setCurrencyDisplay('symbol');
		setLanguage('it');
		expect(contextValueText('2026-10', '1234.60', 'CHF')).toBe('Ottobre 2026: 1’235 Fr.');
	});

	it('aligns standalone Context card with Panel grammar, formats aria-valuetext, and lifts Night hover', () => {
		const { body } = render(Context, {
			props: {
				context: makeContext(),
				merchant: (name) => `/transactions?merchant=${encodeURIComponent(name)}`
			}
		});

		expect(body).toContain('p-4 sm:p-5');
		expect(body).toContain('<header class="mb-4 min-w-0">');
		// Title precedes caption and left-aligned balance inside header
		expect(body.indexOf('<h2')).toBeLessThan(body.indexOf('Account, money in less money out'));
		expect(body.indexOf('Account, money in less money out')).toBeLessThan(body.indexOf('Holds'));
		expect(body).toContain('aria-valuetext="October 2026: 1’235 Fr."');
		expect(body).not.toContain('1234.60 CHF');
		expect(body).toContain('dark:hover:bg-raised');
	});

	it('avoids trailing whitespace in Italian holdsNowAfter and lifts hover on embedded merchant buttons', () => {
		setLanguage('it');
		const standalone = render(Context, {
			props: { context: makeContext({ merchants: [] }) }
		}).body;
		expect(standalone).toContain('Saldo attuale');
		expect(standalone).toContain('Mese abituale:');
		expect(standalone).not.toContain('Media mensile');
		expect(standalone).not.toMatch(/Fr\.<\/span><\/span>\s+<\/p>/);

		const embedded = render(Context, {
			props: {
				context: makeContext({
					kind: 'category',
					net: false,
					balance: null,
					months: [{ month: '2026-10', amount: '450.00' }]
				}),
				embedded: true,
				onmerchant: () => {}
			}
		}).body;
		expect(embedded).not.toContain('<header');
		expect(embedded).toContain('role="img"');
		expect(embedded).not.toContain('aria-valuetext=');
		expect(embedded).toContain('dark:hover:bg-raised');
		expect(embedded).toContain('h-24');
		expect(embedded).toContain('viewBox="0 0 480 96"');
		expect(embedded).toContain('border-t border-line pt-4');
		expect(embedded).toContain('text-small font-medium text-ink-secondary');
		expect(embedded).toContain('-mx-1.5');
		expect(embedded).toContain('w-[calc(100%+0.75rem)]');
		expect(embedded).toContain('inline-flex items-center gap-1.5');
		expect(embedded).toContain('select-none');
	});

	it('maps pointer offsets to clamped bar indices and guards empty or invalid charts', () => {
		expect(barIndexAt(0, 240, 24)).toBe(0);
		expect(barIndexAt(9.9, 240, 24)).toBe(0);
		expect(barIndexAt(10, 240, 24)).toBe(1);
		expect(barIndexAt(239.9, 240, 24)).toBe(23);
		expect(barIndexAt(-20, 240, 24)).toBe(0);
		expect(barIndexAt(300, 240, 24)).toBe(23);
		expect(barIndexAt(50, 240, 0)).toBeNull();
		expect(barIndexAt(50, 0, 24)).toBeNull();
		expect(barIndexAt(50, -10, 24)).toBeNull();
		expect(barIndexAt(Number.NaN, 240, 24)).toBeNull();
		expect(barIndexAt(Number.POSITIVE_INFINITY, 240, 24)).toBeNull();
	});

	it('keeps standalone chart at h-16, wires pointer scrubbing, and resets selection on subject switch', () => {
		const standalone = render(Context, {
			props: {
				context: makeContext(),
				merchant: (name) => `/transactions?merchant=${encodeURIComponent(name)}`
			}
		}).body;
		expect(standalone).toContain('h-16');
		expect(standalone).toContain('viewBox="0 0 480 64"');
		expect(standalone).not.toContain('border-t border-line pt-4');
		expect(standalone).toContain('-mx-1.5');
		expect(standalone).toContain('inline-flex items-center gap-1.5');

		const source = readFileSync(resolve(here, 'Context.svelte'), 'utf8');
		expect(source).toContain('onpointerdown={inspect}');
		expect(source).toContain('onpointermove={inspect}');
		expect(source).toContain('onpointercancel={() => (shown = null)}');
		expect(source).toContain('$effect.pre(() => {\n\t\tvoid context;\n\t\tshown = null;\n\t});');
	});

	function makeTransaction(overrides: Partial<Transaction> = {}): Transaction {
		return {
			id: 'tx-1',
			owner: 'Lukas',
			account: 'Migros',
			date: '2026-08-12',
			booking_date: '2026-08-12',
			amount: '-45.50',
			currency: 'CHF',
			description: 'Groceries purchase',
			counterparty: 'FRISCHMARKT ZENTRUM',
			kind: 'expense',
			category: 'Groceries',
			category_parent: 'Food',
			file: 1,
			original: '/statements/1/original',
			recurring: null,
			changeable: true,
			merchant: 'FRISCHMARKT ZENTRUM',
			category_context: true,
			...overrides
		};
	}

	it('renders Latest transactions in embedded merchant view matching HoldingDetails grammar', () => {
		const rows: Transaction[] = [
			makeTransaction({ id: 'tx-1', amount: '-45.50', original: '/statements/1/original' }),
			makeTransaction({
				id: 'tx-2',
				owner: 'Anna',
				account: 'Revolut CHF',
				date: '2026-08-09',
				amount: '20.00',
				counterparty: '',
				description: 'Bottle deposit refund',
				category: 'Groceries',
				original: null
			}),
			makeTransaction({
				id: 'tx-3',
				date: '2026-08-01',
				amount: '-10.00',
				kind: 'transfer',
				category: null,
				original: null
			})
		];
		const merchantContext = makeContext({
			kind: 'merchant',
			name: 'FRISCHMARKT ZENTRUM',
			net: false,
			balance: null,
			merchants: null,
			transactions: rows,
			total_transactions: 12
		});

		const household = render(Context, {
			props: {
				context: merchantContext,
				embedded: true,
				people: true,
				transactionsHref: '/app/transactions?merchant=FRISCHMARKT+ZENTRUM'
			}
		}).body;
		const plain = (html: string) =>
			html
				.replace(/<!--[\s\S]*?-->/g, '')
				.replace(/<[^>]+>/g, ' ')
				.replace(/\s+/g, ' ');
		const householdText = plain(household);

		expect(household).toContain('border-t border-line pt-4');
		expect(householdText).toContain('Latest transactions');
		expect(householdText).toContain('See all 12 transactions');
		expect(household).toContain('href="/app/transactions?merchant=FRISCHMARKT+ZENTRUM"');
		expect(householdText).toContain('FRISCHMARKT ZENTRUM');
		expect(householdText).toContain('Bottle deposit refund');
		expect(householdText).toContain('12 Aug 2026 · Groceries · Migros, Lukas');
		expect(householdText).toContain('9 Aug 2026 · Groceries · Revolut CHF, Anna');
		expect(householdText).toContain('1 Aug 2026 · Transfers · Migros, Lukas');
		expect(household).toContain('text-ink');
		expect(household).toContain('text-gain');
		expect(household).toContain('text-ink-secondary');
		// Flush mobile tap target for original statement download link only on tx-1.
		expect(household).toContain('href="/statements/1/original"');
		expect(household).toContain('-mr-3.5');
		expect(household).toContain('min-h-11 min-w-11');
		expect(household).toContain('sm:mr-0');
		expect(household.match(/data-sveltekit-reload/g)?.length).toBe(1);

		// Single-person mode hides owner, and exact count shows "See all transactions".
		const single = render(Context, {
			props: {
				context: { ...merchantContext, total_transactions: rows.length },
				embedded: true,
				people: false,
				transactionsHref: '/app/transactions?merchant=FRISCHMARKT+ZENTRUM'
			}
		}).body;
		const singleText = plain(single);
		expect(singleText).toContain('See all transactions');
		expect(singleText).not.toContain('See all 3 transactions');
		expect(singleText).toContain('12 Aug 2026 · Groceries · Migros');
		expect(singleText).not.toContain('Migros, Lukas');
	});

	it('handles empty merchant transactions, standalone suppression, Italian copy, and ContextPanel wiring', () => {
		const emptyMerchant = makeContext({
			kind: 'merchant',
			name: 'Nowhere',
			net: false,
			balance: null,
			merchants: null,
			transactions: [],
			total_transactions: 0
		});

		const emptyBody = render(Context, {
			props: {
				context: emptyMerchant,
				embedded: true,
				transactionsHref: '/app/transactions?merchant=Nowhere'
			}
		}).body;
		expect(emptyBody).toContain('Latest transactions');
		expect(emptyBody).toContain('No transactions yet.');
		expect(emptyBody).not.toContain('See all');

		// Standalone Context omits Latest transactions even when transactions are present.
		const standalone = render(Context, {
			props: {
				context: {
					...emptyMerchant,
					transactions: [makeTransaction()],
					total_transactions: 1
				},
				embedded: false
			}
		}).body;
		expect(standalone).not.toContain('Latest transactions');

		// Italian localization for header, count link, and empty copy.
		setLanguage('it');
		const italian = render(Context, {
			props: {
				context: {
					...emptyMerchant,
					transactions: [makeTransaction()],
					total_transactions: 12
				},
				embedded: true,
				transactionsHref: '/app/transactions?merchant=Nowhere'
			}
		}).body;
		expect(italian).toContain('Ultimi movimenti');
		expect(italian).toContain('Vedi tutti i 12 movimenti');

		const italianEmpty = render(Context, {
			props: { context: emptyMerchant, embedded: true }
		}).body;
		expect(italianEmpty).toContain('Nessun movimento.');

		const panelSource = readFileSync(resolve(here, 'ContextPanel.svelte'), 'utf8');
		expect(panelSource).toContain('people = false');
		expect(panelSource).toContain('transactionsHref={href}');
	});

	it('renders range-scoped KPI strip, active-range bars, subcategories, sort toggle, and category transactions', () => {
		const plain = (html: string) =>
			html
				.replace(/<!--[\s\S]*?-->/g, '')
				.replace(/<[^>]+>/g, ' ')
				.replace(/\s+/g, ' ');
		const scopedCategory = makeContext({
			kind: 'category',
			key: 'home',
			name: 'Home',
			net: false,
			earned: false,
			balance: null,
			range_first: '2026-01-01',
			range_last: '2026-02-28',
			months: [
				{ month: '2025-12', amount: '1500.00' },
				{ month: '2026-01', amount: '1600.00' },
				{ month: '2026-02', amount: '1780.00' }
			],
			period: {
				first: '2026-01-01',
				last: '2026-02-28',
				total: '3380.00',
				count: 4,
				monthly: '1690.00',
				usual: '1500.00',
				year_before: '3000.00'
			},
			leaves: [
				{ key: 'rent', name: 'Rent', count: 2, amount: '3200.00' },
				{ key: 'utilities', name: 'Utilities', count: 2, amount: '180.00' }
			],
			merchants: [
				{ name: 'Landlord AG', amount: '3200.00', count: 2 },
				{ name: 'EWZ', amount: '180.00', count: 2 }
			],
			transactions: [
				makeTransaction({
					id: 'tx-rent',
					counterparty: 'Landlord AG',
					category: 'Rent',
					amount: '-1600.00',
					date: '2026-02-01'
				}),
				makeTransaction({
					id: 'tx-util',
					counterparty: 'EWZ',
					category: 'Utilities',
					amount: '-180.00',
					date: '2026-02-10',
					original: null
				})
			],
			total_transactions: 4
		});

		const rendered = render(Context, {
			props: {
				context: scopedCategory,
				embedded: true,
				people: true,
				rangeLabel: 'Year to date · 1 Jan – 28 Feb 2026',
				sort: 'largest',
				onsort: () => {},
				oncategory: () => {},
				onmerchant: () => {},
				transactionsHref: '/app/transactions?category=Home&from=2026-01-01'
			}
		}).body;
		const text = plain(rendered);

		// KPI strip: total, count, monthly average, vs usual, and concrete prior-year comparison.
		expect(rendered).toContain('data-context-period-kpi');
		expect(text).toContain('3’380 Fr.');
		expect(text).toContain('4 transactions');
		expect(text).toContain('1’690 Fr. a month');
		expect(text).toContain('+13% usual');
		expect(text).toContain('2025: 3’000 Fr.');
		expect(text).toContain('+380 Fr. (+13%)');

		// Chart marks out-of-range December 2025 as dimmed and Jan/Feb 2026 as in-range.
		expect(rendered).toContain('opacity="0.3" data-in-range="false"');
		expect(rendered).toContain('opacity="1" data-in-range="true"');

		// Subcategories rendered with clickable drill buttons.
		expect(rendered).toContain('data-context-leaves');
		expect(text).toContain('Subcategories');
		expect(text).toContain('Rent');
		expect(text).toContain('Utilities');

		// Category transactions rendered with period heading, Largest | Latest toggle, and footer link.
		expect(rendered).toContain('data-context-transactions');
		expect(text).toContain('Transactions · Year to date');
		expect(text).toContain('Largest');
		expect(text).toContain('Latest');
		expect(text).toContain('Landlord AG');
		expect(text).toContain('See all 4 in Transactions');

		// Self-key leaf inside parent group (Gifts -> [Gifts, Donations]) renders only sibling as button.
		const giftsHtml = render(Context, {
			props: {
				context: {
					...scopedCategory,
					key: 'gifts',
					name: 'Gifts',
					leaves: [
						{ key: 'gifts', name: 'Gifts', count: 1, amount: '90.00' },
						{ key: 'donations', name: 'Donations', count: 1, amount: '50.00' }
					]
				},
				embedded: true,
				oncategory: () => {}
			}
		}).body;
		const leavesSection = giftsHtml.slice(
			giftsHtml.indexOf('data-context-leaves'),
			giftsHtml.indexOf('</section>', giftsHtml.indexOf('data-context-leaves'))
		);
		expect(leavesSection.match(/<button/g)?.length).toBe(1);
		expect(leavesSection).toContain('Donations');

		// Italian localization for subcategories, sort switcher, empty period copy, and zero usual pct.
		setLanguage('it');
		const italian = render(Context, {
			props: {
				context: {
					...scopedCategory,
					period: {
						...scopedCategory.period!,
						monthly: '1500.00',
						usual: '1500.00'
					},
					transactions: [],
					total_transactions: 0
				},
				embedded: true,
				rangeLabel: '2025',
				sort: 'largest',
				onsort: () => {}
			}
		}).body;
		const itText = plain(italian);
		expect(itText).toContain('0% abituale');
		expect(itText).not.toContain('+0% abituale');
		expect(itText).toContain('Sottocategorie');
		expect(itText).toContain('Movimenti · 2025');
		expect(itText).toContain('Nessun movimento in questo periodo.');
	});
});
