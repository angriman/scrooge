<!--
@component
Reusable visual calendar range picker built on Bits UI `RangeCalendar`. Provides month/year
jump dropdowns, previous/next month buttons, Monday-first localized weekday headers, keyboard
navigation (Arrows, PageUp/PageDown, Shift+PageUp/PageDown), and semantic Night/Alpine tokens.
-->
<script lang="ts">
	import { CalendarDate, type DateValue } from '@internationalized/date';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import { RangeCalendar, type DateRange } from 'bits-ui';
	import { tick, untrack } from 'svelte';
	import { fullMonth } from '#lib/format/date.js';
	import { getLanguage, t } from '#lib/i18n/index.svelte.js';
	import { cn } from './cn.js';
	import {
		calendarYears,
		formatIsoDay,
		fromCalendarRange,
		parseIsoDay,
		toCalendarRange
	} from './dateRange.js';

	interface Props {
		/** Selected start day (`YYYY-MM-DD`), or empty when unset. */
		from?: string;
		/** Selected end day (`YYYY-MM-DD`), or empty when unset. */
		to?: string;
		/** Reference day (`YYYY-MM-DD`) used for the default visible month and year window. */
		today: string;
		/** Optional day (`YYYY-MM-DD`) to jump the visible month to (e.g. when typing `To`). */
		focusDate?: string;
		/** Called whenever the user picks a range start or end on the calendar. */
		onchange: (range: { from: string; to: string }) => void;
		class?: string;
	}

	let { from = '', to = '', today, focusDate = '', onchange, class: className }: Props = $props();

	const WEEKDAY_KEYS = [
		{ short: 'calendar.weekdayMonShort', full: 'calendar.weekdayMon' },
		{ short: 'calendar.weekdayTueShort', full: 'calendar.weekdayTue' },
		{ short: 'calendar.weekdayWedShort', full: 'calendar.weekdayWed' },
		{ short: 'calendar.weekdayThuShort', full: 'calendar.weekdayThu' },
		{ short: 'calendar.weekdayFriShort', full: 'calendar.weekdayFri' },
		{ short: 'calendar.weekdaySatShort', full: 'calendar.weekdaySat' },
		{ short: 'calendar.weekdaySunShort', full: 'calendar.weekdaySun' }
	] as const;

	const language = $derived(getLanguage());
	const todayDate = $derived(parseIsoDay(today) ?? new CalendarDate(2026, 1, 1));

	let rootRef = $state<HTMLElement | null>(null);
	let rangeValue = $state<DateRange>(untrack(() => toCalendarRange(from, to)));
	let placeholder = $state<DateValue>(
		untrack(
			() =>
				parseIsoDay(focusDate) ??
				parseIsoDay(from) ??
				parseIsoDay(to) ??
				parseIsoDay(today) ??
				new CalendarDate(2026, 1, 1)
		)
	);
	let lastFocus = untrack(() => focusDate);

	// Sync external draft edits (e.g. typing or clearing From/To) into the calendar without
	// clobbering the user's visible month while browsing.
	$effect(() => {
		const desired = toCalendarRange(from, to);
		const current = untrack(() => fromCalendarRange(rangeValue));
		const next = fromCalendarRange(desired);
		const rangeChanged = current.from !== next.from || current.to !== next.to;
		const focusChanged = focusDate !== lastFocus;
		lastFocus = focusDate;

		if (rangeChanged) {
			rangeValue = desired;
		}
		if (focusChanged || rangeChanged) {
			const target =
				(focusChanged ? parseIsoDay(focusDate) : null) ?? parseIsoDay(from) ?? parseIsoDay(to);
			if (target) {
				// Schedule after Bits UI's internal `value.start` watcher so typing `To` still jumps
				// to the edited month instead of snapping back to `From`.
				void tick().then(() => {
					placeholder = target;
				});
			}
		}
	});

	// When only `to` is set, Bits UI keeps an empty selection; mark that end day visually so the
	// upper bound remains obvious on the grid.
	const boundEnd = $derived(!parseIsoDay(from) && parseIsoDay(to) ? to.trim() : '');

	const years = $derived(
		calendarYears(todayDate.year, parseIsoDay(from)?.year, parseIsoDay(to)?.year, placeholder?.year)
	);

	function handleValueChange(next: DateRange) {
		const visibleMonth = placeholder;
		onchange(fromCalendarRange(next));
		// If the user paged to a later month and clicked the end date there, keep that month in
		// view instead of letting Bits UI jump back to `start`'s month.
		if (
			next.start &&
			next.end &&
			next.end.year === visibleMonth.year &&
			next.end.month === visibleMonth.month &&
			(next.start.year !== visibleMonth.year || next.start.month !== visibleMonth.month)
		) {
			const stay = next.end;
			void tick().then(() => {
				placeholder = stay;
			});
		}
	}

	async function handleKeydown(event: KeyboardEvent) {
		if (event.key !== 'PageUp' && event.key !== 'PageDown') return;
		const target = event.target as HTMLElement | null;
		if (!target?.hasAttribute('data-bits-day')) return;
		event.preventDefault();
		const delta = event.key === 'PageUp' ? -1 : 1;
		placeholder = event.shiftKey
			? placeholder.add({ years: delta })
			: placeholder.add({ months: delta });
		await tick();
		rootRef?.querySelector<HTMLElement>('[data-bits-day][tabindex="0"]')?.focus();
	}

	const navButton =
		'grid size-11 shrink-0 place-items-center rounded-control text-ink-secondary transition-colors motion-reduce:transition-none hover:bg-sunken hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:pointer-events-none disabled:opacity-40 sm:size-8';
	const selectControl =
		'h-11 appearance-none rounded-control border border-line bg-sunken pr-7 pl-2.5 text-small font-medium text-ink transition-colors motion-reduce:transition-none hover:border-line-strong focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8';
</script>

<RangeCalendar.Root
	bind:ref={rootRef}
	bind:value={rangeValue}
	bind:placeholder
	onValueChange={handleValueChange}
	onkeydown={handleKeydown}
	locale={language}
	weekStartsOn={1}
	fixedWeeks={true}
	preventDeselect={true}
	calendarLabel={t('calendar.label')}
	class={cn('w-full', className)}
>
	{#snippet children({ months })}
		<RangeCalendar.Header class="mb-2 flex items-center justify-between gap-1.5">
			<RangeCalendar.PrevButton>
				{#snippet child({ props })}
					<button {...props} aria-label={t('calendar.prevMonth')} class={navButton}>
						<ChevronLeft class="size-4" aria-hidden="true" />
					</button>
				{/snippet}
			</RangeCalendar.PrevButton>

			<div class="flex min-w-0 flex-1 items-center gap-1.5">
				<div class="relative min-w-0 flex-1">
					<RangeCalendar.MonthSelect
						aria-label={t('calendar.selectMonth')}
						monthFormat={(month) => fullMonth(month, language)}
						class={cn(selectControl, 'w-full')}
					/>
					<ChevronDown
						class="pointer-events-none absolute top-1/2 right-2 size-3.5 -translate-y-1/2 text-ink-secondary"
						aria-hidden="true"
					/>
				</div>
				<div class="relative shrink-0">
					<RangeCalendar.YearSelect
						aria-label={t('calendar.selectYear')}
						{years}
						class={cn(selectControl, 'w-[4.75rem] tabular-nums')}
					/>
					<ChevronDown
						class="pointer-events-none absolute top-1/2 right-2 size-3.5 -translate-y-1/2 text-ink-secondary"
						aria-hidden="true"
					/>
				</div>
			</div>

			<RangeCalendar.NextButton>
				{#snippet child({ props })}
					<button {...props} aria-label={t('calendar.nextMonth')} class={navButton}>
						<ChevronRight class="size-4" aria-hidden="true" />
					</button>
				{/snippet}
			</RangeCalendar.NextButton>
		</RangeCalendar.Header>

		{#each months as month (month.value.toString())}
			<RangeCalendar.Grid class="w-full border-collapse">
				<RangeCalendar.GridHead>
					<RangeCalendar.GridRow>
						{#each WEEKDAY_KEYS as weekday (weekday.short)}
							<RangeCalendar.HeadCell
								class="pb-1.5 text-center text-caption font-medium text-ink-muted"
							>
								<span aria-hidden="true">{t(weekday.short)}</span>
								<span class="sr-only">{t(weekday.full)}</span>
							</RangeCalendar.HeadCell>
						{/each}
					</RangeCalendar.GridRow>
				</RangeCalendar.GridHead>
				<RangeCalendar.GridBody>
					{#each month.weeks as weekDates (weekDates[0].toString())}
						<RangeCalendar.GridRow>
							{#each weekDates as date (date.toString())}
								{@const outsideMonth =
									date.year !== month.value.year || date.month !== month.value.month}
								{@const iso = formatIsoDay(date)}
								{@const isBoundEnd = !outsideMonth && Boolean(boundEnd && iso === boundEnd)}
								{@const isCap =
									isBoundEnd ||
									(rangeValue.start && formatIsoDay(rangeValue.start) === iso) ||
									(rangeValue.end && formatIsoDay(rangeValue.end) === iso)}
								<RangeCalendar.Cell
									{date}
									month={month.value}
									class={cn(
										'p-0 text-center',
										!outsideMonth &&
											'first:rounded-l-control last:rounded-r-control data-[highlighted]:bg-brand-soft/60 data-[range-end]:rounded-r-control data-[range-start]:rounded-l-control data-[selected]:bg-brand-soft'
									)}
								>
									<RangeCalendar.Day
										data-bound-end={isBoundEnd ? '' : undefined}
										class={cn(
											'mx-auto flex size-11 items-center justify-center rounded-control text-small tabular-nums select-none sm:size-8 sm:w-full',
											outsideMonth
												? 'pointer-events-none text-ink-muted/45'
												: cn(
														'cursor-pointer text-ink hover:bg-brand-soft focus:outline-none focus-visible:ring-2 focus-visible:ring-focus',
														'data-[disabled]:pointer-events-none data-[disabled]:opacity-40',
														!isCap &&
															iso === today &&
															'font-semibold ring-1 ring-inset ring-brand/50',
														'data-[selection-start]:bg-brand data-[selection-start]:font-medium data-[selection-start]:text-on-brand data-[selection-start]:hover:bg-brand-hover',
														'data-[selection-end]:bg-brand data-[selection-end]:font-medium data-[selection-end]:text-on-brand data-[selection-end]:hover:bg-brand-hover',
														isBoundEnd && 'bg-brand font-medium text-on-brand hover:bg-brand-hover'
													)
										)}
									/>
								</RangeCalendar.Cell>
							{/each}
						</RangeCalendar.GridRow>
					{/each}
				</RangeCalendar.GridBody>
			</RangeCalendar.Grid>
		{/each}
	{/snippet}
</RangeCalendar.Root>
