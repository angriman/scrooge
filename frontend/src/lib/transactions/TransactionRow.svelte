<!--
@component
One transaction row: fixed-width columns on desktop (date · description · category · account ·
amount) and a compact two-line layout on mobile. Clicking a merchant or category opens its
details in the side panel; changing a row's category opens a modal dialog.
-->
<script lang="ts">
	import FileText from '@lucide/svelte/icons/file-text';
	import Pencil from '@lucide/svelte/icons/pencil';
	import { day, dayOfYear } from '#lib/format/date.js';
	import { currencySymbol } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Transaction } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import CadenceChip from '#lib/ui/CadenceChip.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { formatDetail, type DetailKind } from './detail.js';
	import { kindName } from './filter.js';
	import { ROW_GRID, SELECTABLE_ROW_GRID } from './summary.js';

	interface Props {
		row: Transaction;
		/** Whether the list is ordered by booking date rather than occurrence date. */
		booking: boolean;
		thisYear: number;
		/** Whether to say whose the account is: the household is shown. */
		people: boolean;
		/** Whether anything can be changed here: not over a copy. */
		changeable: boolean;
		/** Whether any row in the list shows a category edit icon, keeping desktop category pills
		 * aligned vertically when a row is not editable. */
		hasEditable?: boolean;
		/** Whether any row in the list has an original statement link, keeping desktop account
		 * names aligned vertically when a row has no statement file. */
		hasOriginals?: boolean;
		/** Whether any row in the list uses a multi-character currency code (e.g. `CHF`), keeping
		 * a wider fixed currency slot so amounts align vertically across rows. */
		wideCurrency?: boolean;
		/** Whether this row is currently selected for bulk editing. */
		selected?: boolean;
		/** Whether bulk selection mode is active (at least one row selected, or mobile Select mode). */
		inSelectionMode?: boolean;
		/** Currently open detail param (`category:...` or `merchant:...`), if any. */
		activeDetail: string | null;
		ondetail: (kind: DetailKind, name: string, trigger: HTMLElement) => void;
		onedit: (row: Transaction, trigger: HTMLElement) => void;
		ontoggle?: (id: string, shiftKey: boolean) => void;
	}

	let {
		row,
		booking,
		thisYear,
		people,
		changeable,
		hasEditable = changeable,
		hasOriginals = Boolean(row.original),
		wideCurrency = true,
		selected = false,
		inSelectionMode = false,
		activeDetail,
		ondetail,
		onedit,
		ontoggle
	}: Props = $props();

	let shiftPending = false;

	const who = $derived(row.counterparty || row.description);
	const what = $derived(
		row.counterparty && row.description !== row.counterparty ? row.description : ''
	);
	const rowDate = $derived(booking ? row.booking_date : row.date);
	const dateLabel = $derived(
		Number(rowDate.slice(0, 4)) === thisYear ? dayOfYear(rowDate) : day(rowDate)
	);
	const tone = $derived(
		row.kind === 'internal' || row.kind === 'transfer'
			? 'text-ink-secondary'
			: row.amount.startsWith('-')
				? 'text-ink'
				: 'text-gain'
	);

	const merchantActive = $derived(
		Boolean(row.merchant && activeDetail === formatDetail('merchant', row.merchant))
	);
	const categoryActive = $derived(
		Boolean(
			row.category &&
			row.category_context &&
			activeDetail === formatDetail('category', row.category)
		)
	);
</script>

<li
	class={cn(
		'group/row border-t border-line transition-colors first:border-t-0',
		selected && 'bg-brand-soft/45'
	)}
>
	<div
		class={cn(
			'grid items-center gap-y-0 px-3 pt-0 pb-1 md:gap-x-3 md:gap-y-0.5 md:py-1.5',
			hasEditable && inSelectionMode
				? 'grid-cols-[2rem_minmax(0,1fr)_auto] gap-x-2'
				: 'grid-cols-[minmax(0,1fr)_auto] gap-x-3',
			hasEditable ? SELECTABLE_ROW_GRID : ROW_GRID
		)}
	>
		<!-- 0. Selection checkbox (hover/focus-revealed on desktop, explicit Select mode on mobile) -->
		{#if hasEditable}
			<div
				class={cn(
					'items-center justify-center md:row-span-1 md:flex',
					inSelectionMode ? 'row-span-2 flex' : 'hidden'
				)}
			>
				{#if row.changeable && changeable}
					<label
						onpointerdown={(event) => {
							shiftPending = event.shiftKey;
						}}
						class={cn(
							'-ml-2 inline-flex size-11 cursor-pointer items-center justify-center rounded-control transition-opacity md:ml-0 md:size-6',
							inSelectionMode || selected
								? 'opacity-100'
								: 'md:opacity-0 md:group-hover/row:opacity-100 md:focus-within:opacity-100'
						)}
					>
						<input
							type="checkbox"
							checked={selected}
							onclick={(event) => {
								if (event.shiftKey) shiftPending = true;
							}}
							onkeydown={(event) => {
								if (event.key === ' ') shiftPending = event.shiftKey;
							}}
							onblur={() => {
								shiftPending = false;
							}}
							onchange={(event) => {
								const shift = shiftPending;
								shiftPending = false;
								ontoggle?.(row.id, shift);
								event.currentTarget.checked = selected;
							}}
							aria-label={t('transactions.selectRowAria', { description: who })}
							class="size-4 cursor-pointer rounded-[3px] accent-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-1 focus-visible:ring-offset-panel"
						/>
					</label>
				{:else}
					<span class="block size-6" aria-hidden="true"></span>
				{/if}
			</div>
		{/if}

		<!-- 1. Date (desktop column; mobile shows the day header directly above) -->
		<div class="hidden text-caption whitespace-nowrap text-ink-muted tabular-nums md:block">
			{dateLabel}
		</div>

		<!-- 2. Description (who / merchant + muted what subtitle + right-aligned recurring badge) -->
		<div
			class={cn(
				'min-w-0',
				row.recurring &&
					'grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-2 md:items-center'
			)}
		>
			<div class="flex min-w-0">
				{#if row.merchant}
					<button
						type="button"
						aria-haspopup="dialog"
						aria-expanded={merchantActive}
						onclick={(event) => ondetail('merchant', row.merchant!, event.currentTarget)}
						title={t('transactions.merchantDetailsTitle', { merchant: row.merchant })}
						class={cn(
							'inline-flex min-h-11 max-w-full min-w-0 items-end pt-2.5 pb-0.5 text-left text-body transition-colors hover:text-brand hover:underline hover:decoration-line-strong hover:underline-offset-2 md:min-h-0 md:items-baseline md:py-0',
							merchantActive ? 'font-medium text-brand' : 'text-ink'
						)}
					>
						<span class="truncate">{who}</span>
					</button>
				{:else}
					<span class="min-w-0 truncate pt-2.5 pb-0.5 text-body text-ink md:py-0">
						{who}
					</span>
				{/if}
			</div>

			{#if row.recurring}
				<CadenceChip
					every={row.recurring}
					compact
					class={cn('justify-self-end', what && 'md:row-span-2')}
				/>
			{/if}

			{#if what}
				<p
					class={cn(
						'min-w-0 truncate text-caption text-ink-muted',
						row.recurring && 'col-span-full md:col-span-1'
					)}
					title={what}
				>
					{what}
				</p>
			{/if}
		</div>

		<!-- 3. Category (aligned fixed-width column on desktop; row 2 left on mobile) -->
		<div class="order-3 flex min-w-0 items-center gap-0 md:order-none md:justify-start md:gap-1">
			{#if row.category && row.category_context}
				<button
					type="button"
					aria-haspopup="dialog"
					aria-expanded={categoryActive}
					onclick={(event) => ondetail('category', row.category!, event.currentTarget)}
					title={t('transactions.categoryDetailsTitle', { category: row.category })}
					class="group inline-flex min-h-11 max-w-full min-w-0 items-center py-2 text-caption md:min-h-7 md:py-0.5"
				>
					<span
						class={cn(
							'inline-flex max-w-full min-w-0 items-center truncate rounded-full border px-2 py-0.5 transition-colors',
							categoryActive
								? 'border-transparent bg-brand-soft font-medium text-brand'
								: 'border-transparent bg-sunken text-ink-secondary group-hover:border-line-strong group-hover:text-ink dark:group-hover:border-transparent dark:group-hover:bg-raised'
						)}
					>
						<span class="truncate">{row.category}</span>
					</span>
				</button>
			{:else}
				<span class="inline-flex min-h-9 max-w-full min-w-0 items-center py-2 md:min-h-0 md:py-0">
					<span
						class="inline-flex max-w-full min-w-0 items-center truncate rounded-full bg-sunken/60 px-2 py-0.5 text-caption text-ink-muted"
					>
						<span class="truncate">{row.category ?? kindName(row.kind)}</span>
					</span>
				</span>
			{/if}

			{#if row.changeable && changeable}
				<button
					type="button"
					aria-haspopup="dialog"
					onclick={(event) => onedit(row, event.currentTarget)}
					title={t('transactions.changeCategoryTitle')}
					aria-label={t('transactions.changeCategoryAria', { category: row.category ?? '' })}
					class="inline-flex size-11 shrink-0 items-center justify-center rounded-control text-ink-muted transition-[opacity,color,background-color] hover:bg-sunken hover:text-ink focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus md:order-first md:size-7 md:opacity-50 md:group-hover/row:opacity-100 dark:hover:bg-raised"
				>
					<Pencil class="size-3.5" aria-hidden="true" />
				</button>
			{:else if hasEditable}
				<span class="hidden md:order-first md:inline-block md:size-7 md:shrink-0" aria-hidden="true"
				></span>
			{/if}
		</div>

		<!-- 4. Account (aligned fixed-width column on desktop; row 2 right on mobile) -->
		<div
			class="order-4 flex max-w-36 min-w-0 items-center justify-end justify-self-end gap-1 text-caption text-ink-muted md:order-none md:max-w-none md:justify-start md:justify-self-auto"
		>
			<span class="truncate">
				{row.account}{#if people}, {row.owner}{/if}
			</span>
			{#if row.original}
				<a
					href={row.original}
					data-sveltekit-reload
					class="relative -mr-3.5 inline-flex size-11 shrink-0 items-center justify-center rounded-control text-ink-muted transition-[opacity,color,background-color] hover:bg-sunken hover:text-brand focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus md:order-first md:mr-0 md:size-7 md:opacity-50 md:group-hover/row:opacity-100 dark:hover:bg-raised"
					title={t('transactions.statementFileTitle')}
					aria-label={t('transactions.statementFileAria', { account: row.account })}
				>
					<FileText class="size-3.5" aria-hidden="true" />
				</a>
			{:else if hasOriginals}
				<span class="hidden md:order-first md:inline-block md:size-7 md:shrink-0" aria-hidden="true"
				></span>
			{/if}
		</div>

		<!-- 5. Amount (right-aligned with fixed-width currency slot so digits line up) -->
		<div class="order-2 pt-2.5 pb-0.5 text-right md:order-none md:py-0">
			<span
				class={cn('inline-flex items-baseline justify-end whitespace-nowrap tabular-nums', tone)}
			>
				<Amount value={row.amount} class="text-body" />
				<span
					class={cn(
						'ml-1.5 inline-block text-left text-[max(0.6em,0.6875rem)] font-normal text-ink-muted',
						wideCurrency ? 'w-[3.2ch]' : 'w-[1.5ch]'
					)}
				>
					{currencySymbol(row.currency)}
				</span>
			</span>
		</div>
	</div>
</li>
