import { readFileSync } from 'node:fs';
import RefreshCw from '@lucide/svelte/icons/refresh-cw';
import { createRawSnippet } from 'svelte';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import SeriesLegend from '#lib/charts/SeriesLegend.svelte';
import BrandMark from './BrandMark.svelte';
import Button from './Button.svelte';
import Choice from './Choice.svelte';
import ColumnHint from './ColumnHint.svelte';
import EmptyState from './EmptyState.svelte';
import Notice from './Notice.svelte';
import Panel from './Panel.svelte';
import PriceFreshnessControl from './PriceFreshnessControl.svelte';
import PriceFreshnessDetails from './PriceFreshnessDetails.svelte';
import PriceUpdatedCaption from './PriceUpdatedCaption.svelte';

const choiceSource = readFileSync(new URL('./Choice.svelte', import.meta.url), 'utf8');
const columnHintSource = readFileSync(new URL('./ColumnHint.svelte', import.meta.url), 'utf8');

describe('BrandMark.svelte rendering', () => {
	it('renders the decorative Ledger Hat mark using semantic theme token classes and merges custom classes', () => {
		const { body } = render(BrandMark, {
			props: { class: 'h-6 w-7' }
		});
		expect(body).toContain('aria-hidden="true"');
		expect(body).toContain('fill-brand');
		expect(body).toContain('fill-gain');
		expect(body).toContain('fill-ink');
		expect(body).toContain('h-6 w-7');
		expect(body).not.toContain('h-[18px]');
	});
});

describe('Button.svelte rendering', () => {
	const label = createRawSnippet(() => ({
		render: () => 'Save'
	}));

	it('respects prefers-reduced-motion and preserves 44px mobile / 32px desktop touch targets', () => {
		const defaultHtml = render(Button, {
			props: { children: label }
		}).body;
		expect(defaultHtml).toContain('transition-colors');
		expect(defaultHtml).toContain('motion-reduce:transition-none');
		expect(defaultHtml).toContain('h-11');
		expect(defaultHtml).toContain('sm:h-8');

		const iconHtml = render(Button, {
			props: { variant: 'ghost', size: 'icon', 'aria-label': 'Close', children: label }
		}).body;
		expect(iconHtml).toContain('size-11');
		expect(iconHtml).toContain('sm:size-8');
		expect(iconHtml).toContain('motion-reduce:transition-none');
	});

	it('applies primary and danger semantic variants', () => {
		const primaryHtml = render(Button, {
			props: { variant: 'primary', children: label }
		}).body;
		expect(primaryHtml).toContain('bg-brand');
		expect(primaryHtml).toContain('text-on-brand');

		const dangerHtml = render(Button, {
			props: { variant: 'danger', children: label }
		}).body;
		expect(dangerHtml).toContain('bg-loss');
		expect(dangerHtml).toContain('text-on-brand');
	});
});

describe('Panel.svelte rendering', () => {
	const children = createRawSnippet(() => ({
		render: () => '<p>Body</p>'
	}));
	const actions = createRawSnippet(() => ({
		render: () => '<button type="button">Add entry</button>'
	}));

	it('keeps title/note flexible and actions non-shrinking top-aligned when note is present', () => {
		const { body } = render(Panel, {
			props: {
				title: 'Instruments',
				note: 'Custom overrides in instruments.yaml for asset tabs, display tickers, and T-bill maturities.',
				info: 'Additional details',
				infoLabel: 'Instruments info',
				actions,
				children
			}
		});
		expect(body).toContain('items-start');
		expect(body).toContain('min-w-[min(12rem,100%)] flex-1');
		expect(body).toContain('max-w-full shrink-0');
		expect(body).toContain('dark:hover:bg-raised');
		expect(body).toContain('motion-reduce:transition-none');
		expect(body).toContain('aria-label="Instruments info"');
	});

	it('centers single-line headers without note and right-aligns actions when title and note are omitted', () => {
		const withTitleOnly = render(Panel, {
			props: { title: 'Allocation', actions, children }
		}).body;
		expect(withTitleOnly).toContain('items-center');
		expect(withTitleOnly).not.toContain('ml-auto');

		const withActionsOnly = render(Panel, {
			props: { actions, children }
		}).body;
		expect(withActionsOnly).toContain('ml-auto');
		expect(withActionsOnly).not.toContain('min-w-[min(12rem,100%)] flex-1');
	});
});

describe('Choice.svelte rendering', () => {
	it('truncates long labels beside a non-shrinking chevron and bounds popover height', () => {
		const defaultHtml = render(Choice, {
			props: {
				label: 'Whose figures',
				value: 'Alexandria-Bartholomew',
				options: ['Household', 'Alexandria-Bartholomew'],
				onchange: () => {}
			}
		}).body;
		expect(defaultHtml).toContain('max-w-full');
		expect(defaultHtml).toContain('<span class="min-w-0 truncate">Alexandria-Bartholomew</span>');
		expect(defaultHtml).toContain('shrink-0 text-ink-secondary');

		const boundedHtml = render(Choice, {
			props: {
				label: 'Whose figures',
				value: 'Alexandria-Bartholomew',
				options: ['Household', 'Alexandria-Bartholomew'],
				onchange: () => {},
				class: 'max-w-28'
			}
		}).body;
		expect(boundedHtml).toContain('max-w-28');
		expect(choiceSource).toContain('max-h-72');
		expect(choiceSource).toContain('overflow-y-auto overscroll-contain');
	});
});

describe('ColumnHint.svelte rendering', () => {
	it('uses concise aria-label without stuffing the multi-sentence hint and raises mobile hit target', () => {
		const hint = 'Compared with the usual month (median of the 12 preceding months)';
		const { body } = render(ColumnHint, {
			props: {
				label: 'vs usual',
				hint,
				class: 'justify-self-end text-right'
			}
		});
		expect(body).toContain('aria-label="vs usual"');
		expect(body).not.toContain(hint);
		expect(body).toContain('-my-3.5');
		expect(body).toContain('min-h-11');
		expect(body).toContain('min-w-11');
		expect(body).toContain('sm:my-0 sm:min-h-0 sm:min-w-0 sm:py-0');
		expect(body).toContain('justify-end');
		expect(body).toContain('motion-reduce:transition-none');
		expect(body).toContain(
			'<span class="underline decoration-line-strong decoration-dotted underline-offset-4">vs usual</span>'
		);
	});

	it('supports custom infoLabel and start/center alignment', () => {
		const startHtml = render(ColumnHint, {
			props: {
				label: 'YoY',
				hint: 'Compared with the same dates a year earlier',
				infoLabel: 'Year-over-year explanation',
				align: 'start'
			}
		}).body;
		expect(startHtml).toContain('aria-label="Year-over-year explanation"');
		expect(startHtml).toContain('justify-start');

		const centerHtml = render(ColumnHint, {
			props: {
				label: 'YoY',
				hint: 'Compared with the same dates a year earlier',
				align: 'center'
			}
		}).body;
		expect(centerHtml).toContain('justify-center');
	});

	it('accepts an optional concrete summary line rendered prominently above hint in the popover', () => {
		const { body } = render(ColumnHint, {
			props: {
				label: '+12% YoY',
				summary: '2025: 82’400 Fr. · +4’120 Fr.',
				hint: 'Compared with the same dates a year earlier'
			}
		});
		expect(body).toContain('aria-label="+12% YoY"');
		expect(columnHintSource).toContain('{#if summary}');
		expect(columnHintSource).toContain(
			'<p class="font-medium text-ink tabular-nums">{summary}</p>'
		);
		expect(columnHintSource).toContain('<p class="mt-1">{hint}</p>');
	});
});

describe('EmptyState.svelte rendering', () => {
	it('defaults heading level to h2 and still accepts explicit h1', () => {
		const defaultHtml = render(EmptyState, {
			props: { heading: 'Nothing here', body: 'Import a statement.' }
		}).body;
		expect(defaultHtml).toContain('<h2');
		expect(defaultHtml).not.toContain('<h1');
		expect(defaultHtml).toContain('rounded-lead border border-line bg-panel');

		const h1Html = render(EmptyState, {
			props: { heading: 'Nothing here', body: 'Import a statement.', level: 'h1' }
		}).body;
		expect(h1Html).toContain('<h1');
		expect(h1Html).not.toContain('<h2');

		const inlineHtml = render(EmptyState, {
			props: {
				heading: 'No backups yet',
				body: 'Create a verified SQLite copy.',
				level: 'h3',
				variant: 'inline'
			}
		}).body;
		expect(inlineHtml).toContain('<h3');
		expect(inlineHtml).not.toContain('<section');
		expect(inlineHtml).not.toContain('rounded-lead');
		expect(inlineHtml).not.toContain('border-line');

		const defaultCtaHtml = render(EmptyState, {
			props: { heading: 'Nothing here', body: 'Import a statement.', importCta: true }
		}).body;
		expect(defaultCtaHtml).toContain('href="/app/import"');

		const ownerCtaHtml = render(EmptyState, {
			props: {
				heading: 'Nothing here',
				body: 'Import a statement.',
				importCta: true,
				importHref: '/app/import?owner=Anna'
			}
		}).body;
		expect(ownerCtaHtml).toContain('href="/app/import?owner=Anna"');

		const withSecondaryHtml = render(EmptyState, {
			props: {
				heading: 'Nothing here',
				body: 'Import a statement.',
				importCta: true,
				secondaryHref: '/app/welcome',
				secondaryLabel: 'Open setup guide'
			}
		}).body;
		expect(withSecondaryHtml).toContain('href="/app/import"');
		expect(withSecondaryHtml).toContain('href="/app/welcome"');
		expect(withSecondaryHtml).toContain('Open setup guide');
	});
});

describe('SeriesLegend.svelte rendering', () => {
	it('gives series toggle buttons and Show all >=44px mobile touch targets while keeping compact desktop sizing', () => {
		const { body } = render(SeriesLegend, {
			props: {
				items: [
					{ key: 'Cash', label: 'Cash', color: 'var(--asset-cash)' },
					{ key: 'ETFs', label: 'ETFs', color: 'var(--asset-etfs)' }
				],
				hidden: new Set(['ETFs']),
				onchange: () => {}
			}
		});
		expect(body).toContain('data-legend-key="Cash"');
		expect(body).toContain('min-h-11');
		expect(body).toContain('sm:min-h-0');
		expect(body).toMatch(
			/class="flex min-h-11 items-center rounded-control px-2 py-1 text-small text-brand hover:text-brand-hover sm:min-h-0"[^>]*>\s*Show all\s*<\/button>/
		);
	});
});

describe('Notice.svelte rendering', () => {
	const text = createRawSnippet(() => ({
		render: () => 'Market prices only go up to 18 Sep 2026.'
	}));

	it('renders both link actions and focus-preserving 44px button actions with aria-busy', () => {
		const linkHtml = render(Notice, {
			props: {
				tone: 'caution',
				icon: RefreshCw,
				action: { label: 'Review them', href: '/app/accounts#checks' },
				children: text
			}
		}).body;
		expect(linkHtml).toContain('href="/app/accounts#checks"');
		expect(linkHtml).toContain('focus-visible:ring-2 focus-visible:ring-focus');

		const buttonHtml = render(Notice, {
			props: {
				tone: 'caution',
				icon: RefreshCw,
				role: 'status',
				action: { label: 'Fetching prices…', onclick: () => {}, busy: true },
				children: text
			}
		}).body;
		expect(buttonHtml).toContain('<button');
		expect(buttonHtml).toContain('aria-busy="true"');
		expect(buttonHtml).not.toContain('disabled');
		expect(buttonHtml).toContain('min-h-11 min-w-11');
		expect(buttonHtml).toContain('focus-visible:ring-2 focus-visible:ring-focus');
		expect(buttonHtml).toContain('motion-reduce:transition-none');
	});
});

describe('PriceFreshnessControl.svelte and PriceUpdatedCaption.svelte rendering', () => {
	it('renders freshness popover details, Settings link, last error, and spinning RefreshCw with 44px mobile hit targets', () => {
		const now = new Date('2026-10-12T10:00:00Z');
		const status = {
			refreshing: true,
			auto_refresh: true,
			refresh_interval: '6h' as const,
			auto_logos: true,
			last_checked_at: '2026-10-12T09:50:00Z',
			last_succeeded_at: '2026-10-11T08:00:00Z',
			last_error: 'Rate limit exceeded'
		};

		const controlWritable = render(PriceFreshnessControl, {
			props: {
				latestPriceDate: '2026-10-11',
				status,
				canFetch: true,
				refreshing: true,
				statementNote: 'Statements up to 30 Sep 2026.',
				settingsHref: '/app/settings/system?currency=CHF',
				now,
				timeZone: 'UTC'
			}
		}).body;
		expect(controlWritable).toContain('aria-label="Market price freshness"');
		expect(controlWritable).toContain('aria-label="Refreshing market prices…"');
		expect(controlWritable).toContain('aria-busy="true"');
		expect(controlWritable).not.toContain('disabled');
		expect(controlWritable).toContain('size-11');
		expect(controlWritable).toContain('sm:size-6');
		expect(controlWritable).toContain('animate-spin motion-reduce:animate-none');

		const detailsPopulated = render(PriceFreshnessDetails, {
			props: {
				latestPriceDate: '2026-10-11',
				status,
				statementNote: 'Statements up to 30 Sep 2026.',
				settingsHref: '/app/settings/system?currency=CHF',
				now,
				timeZone: 'UTC'
			}
		}).body;
		expect(detailsPopulated).toContain('Prices through 11 Oct 2026');
		expect(detailsPopulated).toContain('Statements up to 30 Sep 2026.');
		expect(detailsPopulated).toContain('Last checked 10 min ago');
		expect(detailsPopulated).toContain('Auto-updates every 6h');
		expect(detailsPopulated).toContain('href="/app/settings/system?currency=CHF"');
		expect(detailsPopulated).toContain('Change in Settings');
		expect(detailsPopulated).toContain('Rate limit exceeded');

		const controlReadOnly = render(PriceFreshnessControl, {
			props: {
				latestPriceDate: null,
				canFetch: false
			}
		}).body;
		expect(controlReadOnly).toContain('aria-label="Market price freshness"');
		expect(controlReadOnly).not.toContain('aria-label="Refresh market prices"');
		expect(controlReadOnly).not.toContain('animate-spin');

		const detailsEmptyManual = render(PriceFreshnessDetails, {
			props: {
				latestPriceDate: null,
				status: {
					refreshing: false,
					auto_refresh: false,
					refresh_interval: '24h',
					auto_logos: false,
					last_checked_at: null,
					last_succeeded_at: null,
					last_error: null
				},
				now,
				timeZone: 'UTC'
			}
		}).body;
		expect(detailsEmptyManual).toContain('No market prices stored yet');
		expect(detailsEmptyManual).toContain('Not checked yet');
		expect(detailsEmptyManual).toContain('Manual updates only');

		const caption = render(PriceUpdatedCaption, {
			props: { ondismiss: () => {} }
		}).body;
		expect(caption).toContain('role="status"');
		expect(caption).toContain('Prices updated');
		expect(caption).toContain('aria-label="Dismiss price update notice"');
		expect(caption).toContain('size-11');
		expect(caption).toContain('sm:size-6');
	});
});
