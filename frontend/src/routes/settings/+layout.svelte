<script lang="ts">
	import Coins from '@lucide/svelte/icons/coins';
	import Image from '@lucide/svelte/icons/image';
	import Landmark from '@lucide/svelte/icons/landmark';
	import Layers from '@lucide/svelte/icons/layers';
	import ListFilter from '@lucide/svelte/icons/list-filter';
	import Lock from '@lucide/svelte/icons/lock';
	import SunMoon from '@lucide/svelte/icons/sun-moon';
	import Tag from '@lucide/svelte/icons/tag';
	import TrendingUp from '@lucide/svelte/icons/trending-up';
	import Users from '@lucide/svelte/icons/users';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { t } from '#lib/i18n/index.svelte.js';
	import {
		SETTINGS_GROUPS,
		activeSection,
		sectionByKey,
		type SettingsSectionKey
	} from '#lib/settings/sections.js';
	import Notice from '#lib/ui/Notice.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { controlClass } from '#lib/ui/field.js';
	import { here, pick } from '#lib/view.js';
	import type { LayoutProps } from './$types';

	let { data, children }: LayoutProps = $props();

	const icons: Record<SettingsSectionKey, typeof Tag> = {
		categories: Tag,
		rules: ListFilter,
		people: Users,
		accounts: Landmark,
		currencies: Coins,
		benchmarks: TrendingUp,
		instruments: Layers,
		logos: Image,
		appearance: SunMoon
	};

	const along = $derived.by(() => {
		const query = pick(here(), ['owner', 'currency', 'range']).toString();
		return query ? `?${query}` : '';
	});

	const current = $derived(activeSection(page.url.pathname, resolve('/')));

	function pickSection(event: Event) {
		const select = event.currentTarget as HTMLSelectElement;
		const chosen = sectionByKey(select.value);
		if (!chosen || chosen.key === current) return;
		void goto(resolve(chosen.path) + along);
	}
</script>

<div class="flex flex-col gap-6">
	<header class="flex flex-col gap-3">
		<h1 class="text-heading font-medium text-ink">{t('settings.title')}</h1>
		{#if data.session.read_only}
			<Notice tone="caution" icon={Lock}>{t('settings.readOnlyBanner')}</Notice>
		{/if}
	</header>

	<div class="md:hidden">
		<label class="flex flex-col gap-1 text-caption font-medium text-ink-secondary">
			{t('settings.sectionLabel')}
			<select
				aria-label={t('settings.sectionsAria')}
				value={current}
				onchange={pickSection}
				class={controlClass({ className: 'w-full bg-panel text-body' })}
			>
				{#each SETTINGS_GROUPS as group (group.key)}
					<optgroup label={t(group.labelKey)}>
						{#each group.sections as section (section.key)}
							<option value={section.key}>{t(section.labelKey)}</option>
						{/each}
					</optgroup>
				{/each}
			</select>
		</label>
	</div>

	<div class="grid grid-cols-1 items-start gap-6 md:grid-cols-[13.5rem_minmax(0,1fr)]">
		<nav aria-label={t('settings.sectionsAria')} class="hidden md:flex md:flex-col md:gap-5">
			{#each SETTINGS_GROUPS as group (group.key)}
				<div class="flex flex-col gap-0.5">
					<p
						class="mb-1 px-3 text-[11px] font-medium tracking-wider text-ink-muted uppercase"
						aria-hidden="true"
					>
						{t(group.labelKey)}
					</p>
					{#each group.sections as section (section.key)}
						{@const Icon = icons[section.key]}
						{@const isCurrent = section.key === current}
						<a
							href={resolve(section.path) + along}
							aria-current={isCurrent ? 'page' : undefined}
							class={cn(
								'flex items-center gap-2 rounded-control px-3 py-2 text-body transition-colors',
								isCurrent
									? 'bg-brand-soft font-medium text-brand'
									: 'text-ink-secondary hover:bg-sunken hover:text-ink'
							)}
						>
							<Icon class="size-4 shrink-0" aria-hidden="true" />
							<span class="truncate">{t(section.labelKey)}</span>
						</a>
					{/each}
				</div>
			{/each}
		</nav>

		<div class="min-w-0">
			{@render children()}
		</div>
	</div>
</div>
