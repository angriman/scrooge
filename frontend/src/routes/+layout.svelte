<script lang="ts">
	import '../app.css';
	import ArrowLeftRight from '@lucide/svelte/icons/arrow-left-right';
	import ChartPie from '@lucide/svelte/icons/chart-pie';
	import Files from '@lucide/svelte/icons/files';
	import House from '@lucide/svelte/icons/house';
	import LogOut from '@lucide/svelte/icons/log-out';
	import ReceiptText from '@lucide/svelte/icons/receipt-text';
	import Settings from '@lucide/svelte/icons/settings';
	import Upload from '@lucide/svelte/icons/upload';
	import { navigating, page } from '$app/state';
	import { resolve } from '$app/paths';
	import { coveredUpTo } from '#lib/coverage/covered.js';
	import { setCurrencyDisplay } from '#lib/format/currency.svelte.js';
	import { day, dayOfYear } from '#lib/format/date.js';
	import Choice from '#lib/ui/Choice.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { here, show, withQuery } from '#lib/view.js';
	import {
		isCurrentNavPath,
		NAV_PAGES,
		preservedNavQuery,
		type NavPageKey,
		type NavPagePath
	} from '#lib/nav.js';
	import type { LayoutProps } from './$types';
	import { beforeNavigate, goto, invalidateAll, preloadData } from '$app/navigation';
	import { post } from '#lib/api.js';
	import { formatBuildLabel } from '#lib/build.js';
	import { getLanguage, setLanguage, t, type Language } from '#lib/i18n/index.svelte.js';
	import { asked, stepTo } from '#lib/moved.js';
	import { renamed } from '#lib/renamed.js';
	import { initTheme } from '#lib/theme.svelte.js';

	let { data, children }: LayoutProps = $props();

	$effect(() => initTheme());

	$effect(() => {
		setLanguage(data.session.language);
		setCurrencyDisplay(data.session.ui.currency_display);
	});

	async function chooseLanguage(chosen: string) {
		const language = chosen.toLowerCase() as Language;
		if (language === getLanguage()) return;
		await post('/api/language', { language }, data.session.token);
		setLanguage(language);
		await invalidateAll();
	}

	// A step inside the app to a renamed page's old address goes to the new one before anything
	// loads, with the hash (`#checks`), which the old address's load cannot read. A link or form
	// keeps what it asks (replace, reset); what a `goto` asked is not told to `beforeNavigate`,
	// so that step to an old address is taken with goto's defaults.
	beforeNavigate((step) => {
		const moved = stepTo(step, location.origin, renamed);
		if (!moved) return;
		step.cancel();
		const from = step.type === 'link' || step.type === 'form' ? step.event.target : null;
		const element = from instanceof Element ? (from.closest('a') ?? from) : null;
		void goto(moved, asked(element));
	});

	const EVERYONE = '';

	const owner = $derived(page.url.searchParams.get('owner') ?? EVERYONE);
	const currency = $derived(page.url.searchParams.get('currency') ?? data.session.currency);
	const buildLabel = $derived(formatBuildLabel(data.session.build, __BUILD_DATE__));
	// Up to when the statements of whose figures are shown are all in.
	const covered = $derived(coveredUpTo(data.session.people, owner));
	const people = $derived([
		{ value: EVERYONE, label: t('nav.household') },
		...data.session.people.map((person) => ({ value: person.name, label: person.name }))
	]);

	const navIcons: Record<NavPageKey, typeof House> = {
		overview: House,
		investments: ChartPie,
		cashflow: ArrowLeftRight,
		transactions: ReceiptText,
		accounts: Files
	};

	const along = $derived(preservedNavQuery(here()));
	const ours = (path: NavPagePath | '/import') => {
		const resolved = resolve(path);
		return {
			href: resolved + along,
			current: isCurrentNavPath(page.url.pathname, resolved)
		};
	};
	const pages = $derived(
		NAV_PAGES.map((item) => ({
			key: item.key,
			label: t(item.labelKey),
			icon: navIcons[item.key],
			...ours(item.path)
		}))
	);
	let showProgress = $state(false);
	$effect(() => {
		if (!navigating.to) {
			showProgress = false;
			return;
		}
		const timer = setTimeout(() => {
			showProgress = true;
		}, 120);
		return () => clearTimeout(timer);
	});

	function preloadOwner(chosen: string) {
		if (chosen === owner) return;
		void preloadData(withQuery(here(), { owner: chosen || null }));
	}
</script>

<svelte:head>
	<title>scrooge</title>
</svelte:head>

<div class="flex min-h-dvh flex-col">
	<a
		href="#content"
		class="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-control focus:bg-brand focus:px-3 focus:py-2 focus:text-small focus:font-medium focus:text-on-brand focus:shadow-float"
	>
		{t('nav.skipToContent')}
	</a>
	<header
		data-sveltekit-preload-data="hover"
		class="sticky top-0 z-40 border-b border-line bg-page"
	>
		{#if showProgress}
			<div
				aria-hidden="true"
				class="pointer-events-none absolute inset-x-0 top-0 h-0.5 animate-pulse bg-brand"
			></div>
		{/if}
		<div
			class="mx-auto flex max-w-[1440px] flex-wrap items-center gap-x-6 gap-y-2 px-4 py-2 sm:px-6"
		>
			<a
				href={resolve('/')}
				class="-my-2 flex min-h-11 items-center gap-2 text-title font-medium text-ink sm:my-0 sm:min-h-0"
			>
				<span class="size-3 rounded-[3px] bg-brand" aria-hidden="true"></span>
				scrooge
			</a>

			<nav
				aria-label={t('nav.pages')}
				class="order-last -mx-1 flex w-full [scrollbar-width:none] overflow-x-auto md:order-none md:w-auto"
			>
				{#each pages as item (item.key)}
					<a
						href={item.href}
						aria-current={item.current ? 'page' : undefined}
						class={cn(
							'relative flex min-h-11 items-center gap-1.5 px-2.5 py-2.5 text-body whitespace-nowrap text-ink-secondary hover:text-ink md:min-h-0 md:py-2',
							item.current &&
								'text-ink after:absolute after:inset-x-2.5 after:-bottom-2 after:h-0.5 after:rounded-full after:bg-brand'
						)}
					>
						<item.icon class="size-4" aria-hidden="true" />
						{item.label}
					</a>
				{/each}
			</nav>

			<!-- Right before the switches, or on a phone at the end of the first line, by the name. -->
			{#if covered}
				<div class="flex-1 text-right">
					<a
						href={ours('/accounts').href}
						aria-label={t('nav.statementsCompleteLabel', { date: day(covered) })}
						title={t('nav.statementsCompleteTitle')}
						class="-my-2 inline-flex min-h-11 items-center text-caption whitespace-nowrap text-ink-muted hover:text-ink-secondary sm:my-0 sm:min-h-0"
					>
						<span class="hidden md:inline">{t('nav.statementsUpTo', { date: day(covered) })}</span>
						<span class="md:hidden">{t('nav.upTo', { date: dayOfYear(covered) })}</span>
					</a>
				</div>
			{/if}

			<!-- On a phone the switches wrap to a line of their own rather than widen the page. -->
			<div class="ml-auto flex flex-wrap items-center justify-end gap-2">
				{#if data.session.people.length > 1}
					<Segmented
						label={t('nav.whoseFigures')}
						value={owner}
						options={people}
						onhover={preloadOwner}
						onchange={(chosen) => show(here(), { owner: chosen || null })}
					/>
				{/if}
				{#if data.session.ui.top_bar_selectors}
					<Choice
						label={t('nav.currency')}
						value={currency}
						options={data.session.currencies}
						onchange={(chosen) => show(here(), { currency: chosen })}
					/>
					<Choice
						label={t('nav.language')}
						value={getLanguage().toUpperCase()}
						options={data.session.languages.map((lang) => lang.toUpperCase())}
						onchange={chooseLanguage}
						class="hidden sm:inline-flex"
					/>
				{/if}
				<a
					href={resolve('/settings') + along}
					aria-label={t('nav.settingsLabel')}
					title={t('nav.settingsTitle')}
					aria-current={page.url.pathname.startsWith(resolve('/settings')) ? 'page' : undefined}
					class="inline-flex size-11 items-center justify-center rounded-control text-ink-secondary hover:bg-sunken hover:text-ink aria-[current=page]:text-brand sm:size-8"
				>
					<Settings class="size-4" aria-hidden="true" />
				</a>
				{#if !data.session.read_only}
					<a
						href={ours('/import').href}
						aria-label={t('nav.importLabel')}
						class="inline-flex h-11 min-w-11 items-center justify-center gap-1.5 rounded-control bg-brand px-3 text-small font-medium text-on-brand hover:bg-brand-hover sm:h-8 sm:min-w-0"
					>
						<Upload class="size-4" aria-hidden="true" />
						<span class="hidden sm:inline">{t('nav.import')}</span>
					</a>
				{/if}
				{#if data.session.signing}
					<form method="post" action="/logout" class="inline-flex">
						<input type="hidden" name="token" value={data.session.token} />
						<button
							type="submit"
							aria-label={t('nav.signOut')}
							title={t('nav.signOut')}
							class="inline-flex size-11 items-center justify-center rounded-control text-ink-secondary hover:bg-sunken hover:text-ink sm:size-8"
						>
							<LogOut class="size-4" aria-hidden="true" />
						</button>
					</form>
				{/if}
			</div>
		</div>
	</header>

	<main
		id="content"
		tabindex="-1"
		class="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 focus:outline-none sm:px-6"
	>
		{@render children()}
	</main>

	{#if buildLabel}
		<footer
			aria-label={t('footer.buildLabel')}
			class="mx-auto w-full max-w-[1440px] px-4 py-3 text-right text-caption text-ink-muted tabular-nums sm:px-6"
		>
			{buildLabel}
		</footer>
	{/if}
</div>
