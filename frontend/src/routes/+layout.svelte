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
	import { applyAssetPalette } from '#lib/design/palettes.js';
	import { setCurrencyDisplay } from '#lib/format/currency.svelte.js';
	import BrandMark from '#lib/ui/BrandMark.svelte';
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
	import { createReactivePriceSync, setPriceSync } from '#lib/priceSync.svelte.js';
	import { renamed } from '#lib/renamed.js';
	import { initTheme } from '#lib/theme.svelte.js';

	let { data, children }: LayoutProps = $props();

	const priceSync = setPriceSync(createReactivePriceSync());

	$effect(() => initTheme());

	$effect(() => {
		priceSync.syncFromSession(data.session, { suppressNudge: onWelcome });
	});

	$effect(() => {
		const onVisibility = () => {
			priceSync.handleVisibilityChange(document.visibilityState === 'visible');
		};
		document.addEventListener('visibilitychange', onVisibility);
		return () => {
			document.removeEventListener('visibilitychange', onVisibility);
			priceSync.dispose();
		};
	});

	$effect(() => {
		setLanguage(data.session.language);
		setCurrencyDisplay(data.session.ui.currency_display);
		applyAssetPalette(data.session.ui.asset_palette, data.session.ui.asset_colors);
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
	const onSettings = $derived(page.url.pathname.startsWith(resolve('/settings')));
	const onWelcome = $derived(isCurrentNavPath(page.url.pathname, resolve('/welcome')));
	const showOwnerPicker = $derived(data.session.people.length > 1 && !onSettings);
	const people = $derived([
		{ value: EVERYONE, label: t('nav.household') },
		...data.session.people.map((person) => ({ value: person.name, label: person.name }))
	]);
	const ownerLabel = $derived(
		people.find((person) => person.value === owner)?.label ?? t('nav.household')
	);
	const peopleLabels = $derived(people.map((person) => person.label));

	function chooseOwnerByLabel(chosenLabel: string) {
		const match = people.find((person) => person.label === chosenLabel);
		if (!match) return;
		void show(here(), { owner: match.value || null });
	}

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
			mobileLabel: t(item.mobileLabelKey),
			icon: navIcons[item.key],
			...ours(item.path)
		}))
	);
	const importNav = $derived(ours('/import'));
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
		class="sticky top-0 z-40 border-b border-line bg-page pt-[env(safe-area-inset-top)]"
	>
		{#if showProgress}
			<div
				aria-hidden="true"
				class="pointer-events-none absolute inset-x-0 top-0 h-0.5 animate-pulse bg-brand motion-reduce:animate-none"
			></div>
		{/if}
		<div
			class="mx-auto flex h-14 max-w-[1440px] items-center justify-between gap-2 px-4 sm:gap-3 sm:px-6 md:h-13 md:gap-6"
		>
			<div class="flex min-w-0 items-center gap-6">
				<a
					href={ours('/').href}
					translate="no"
					class="flex min-h-11 shrink-0 items-center gap-2 rounded-control text-title font-semibold tracking-tight text-ink transition-colors hover:text-ink/90 motion-reduce:transition-none md:min-h-0"
				>
					<BrandMark />
					scrooge
				</a>

				<nav aria-label={t('nav.pages')} class="hidden items-center gap-0.5 md:flex">
					{#each pages as item (item.key)}
						<a
							href={item.href}
							aria-current={item.current ? 'page' : undefined}
							class={cn(
								'relative flex h-13 items-center gap-1.5 px-2.5 text-body whitespace-nowrap transition-colors motion-reduce:transition-none',
								item.current
									? 'font-medium text-ink after:absolute after:inset-x-2.5 after:bottom-0 after:h-0.5 after:rounded-full after:bg-brand'
									: 'text-ink-secondary hover:text-ink'
							)}
						>
							<item.icon class="size-4 shrink-0" aria-hidden="true" />
							{item.label}
						</a>
					{/each}
				</nav>
			</div>

			<div class="ml-auto flex min-w-0 items-center gap-1.5 sm:gap-2">
				{#if showOwnerPicker}
					<div class="hidden md:block">
						<Segmented
							label={t('nav.whoseFigures')}
							value={owner}
							options={people}
							onhover={preloadOwner}
							onchange={(chosen) => show(here(), { owner: chosen || null })}
						/>
					</div>
					<div class="min-w-0 md:hidden">
						<Choice
							label={t('nav.whoseFigures')}
							value={ownerLabel}
							options={peopleLabels}
							onchange={chooseOwnerByLabel}
							class="h-11 max-w-[min(7rem,100%)] px-2.5 text-small"
						/>
					</div>
				{/if}
				{#if data.session.ui.top_bar_selectors}
					<Choice
						label={t('nav.currency')}
						value={currency}
						options={data.session.currencies}
						onchange={(chosen) => show(here(), { currency: chosen })}
						class="hidden shrink-0 sm:inline-flex"
					/>
					<Choice
						label={t('nav.language')}
						value={getLanguage().toUpperCase()}
						options={data.session.languages.map((lang) => lang.toUpperCase())}
						onchange={chooseLanguage}
						class="hidden shrink-0 sm:inline-flex"
					/>
				{/if}
				<a
					href={resolve('/settings') + along}
					aria-label={t('nav.settingsLabel')}
					title={t('nav.settingsTitle')}
					aria-current={onSettings ? 'page' : undefined}
					class={cn(
						'inline-flex size-11 shrink-0 items-center justify-center rounded-control transition-colors motion-reduce:transition-none sm:size-8',
						onSettings
							? 'bg-brand-soft text-brand'
							: 'text-ink-secondary hover:bg-sunken hover:text-ink'
					)}
				>
					<Settings class="size-4" aria-hidden="true" />
				</a>
				{#if !data.session.read_only}
					<a
						href={importNav.href}
						aria-label={t('nav.importLabel')}
						aria-current={importNav.current ? 'page' : undefined}
						class={cn(
							'inline-flex h-11 min-w-11 shrink-0 items-center justify-center gap-1.5 rounded-control px-3 text-small font-medium transition-colors motion-reduce:transition-none sm:h-8 sm:min-w-0',
							importNav.current
								? 'bg-brand-soft text-brand ring-1 ring-brand/40 ring-inset'
								: 'bg-brand text-on-brand hover:bg-brand-hover'
						)}
					>
						<Upload class="size-4" aria-hidden="true" />
						<span class="hidden sm:inline">{t('nav.import')}</span>
					</a>
				{/if}
				{#if data.session.signing}
					<form method="post" action="/logout" class="inline-flex shrink-0">
						<input type="hidden" name="token" value={data.session.token} />
						<button
							type="submit"
							aria-label={t('nav.signOut')}
							title={t('nav.signOut')}
							class="inline-flex size-11 items-center justify-center rounded-control text-ink-secondary transition-colors hover:bg-sunken hover:text-ink motion-reduce:transition-none sm:size-8"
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
		class="mx-auto w-full max-w-[1440px] flex-1 px-4 pt-5 pb-22 focus:outline-none sm:px-6 md:py-6"
	>
		{@render children()}
	</main>

	{#if buildLabel}
		<footer
			aria-label={t('footer.buildLabel')}
			class="mx-auto hidden w-full max-w-[1440px] px-4 py-3 text-right text-caption text-ink-muted tabular-nums sm:px-6 md:block"
		>
			{buildLabel}
		</footer>
	{/if}

	<nav
		aria-label={t('nav.pages')}
		data-sveltekit-preload-data="hover"
		class="fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 border-t border-line bg-panel pb-[env(safe-area-inset-bottom)] md:hidden"
	>
		{#each pages as item (item.key)}
			<a
				href={item.href}
				aria-current={item.current ? 'page' : undefined}
				class={cn(
					'relative flex min-h-14 min-w-0 flex-col items-center justify-center gap-0.5 px-1 text-[10px] leading-tight transition-colors motion-reduce:transition-none',
					item.current
						? 'font-medium text-brand before:absolute before:top-0 before:inset-x-3 before:h-0.5 before:rounded-full before:bg-brand'
						: 'text-ink-muted hover:text-ink'
				)}
			>
				<item.icon class="size-4 shrink-0" aria-hidden="true" />
				<span class="max-w-full truncate">{item.mobileLabel}</span>
			</a>
		{/each}
	</nav>
</div>
