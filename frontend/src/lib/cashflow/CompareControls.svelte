<!--
@component
Compact comparison controls for the Cash Flow Compare view: alignment (`Same period` | `Full years`,
hidden when it would be a no-op), display unit (`Totals` | `Per month`), and (when 3+ years exist)
Compare vs Baseline year selectors.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CashFlowCompareReport, CompareAlign } from '#lib/types.js';
	import Choice from '#lib/ui/Choice.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { resolveFocusBaseline, showAlignSwitcher, type CompareUnit } from './compare.js';

	interface Props {
		report: CashFlowCompareReport;
		unit: CompareUnit;
		focusYear: number | null;
		baselineYear: number | null;
		onalign: (align: CompareAlign) => void;
		onunit: (unit: CompareUnit) => void;
		onpair: (focus: number, baseline: number) => void;
	}

	let { report, unit, focusYear, baselineYear, onalign, onunit, onpair }: Props = $props();

	const yearNumbers = $derived(report.years.map((y) => y.year));
	const yearOptions = $derived([...yearNumbers].reverse().map(String));
	const baselineOptions = $derived(yearOptions.filter((y) => y !== String(focusYear)));
	const canAlign = $derived(showAlignSwitcher(report));
	const showPairPicker = $derived(
		yearNumbers.length >= 3 && focusYear !== null && baselineYear !== null
	);

	const alignOptions = $derived([
		{ value: 'ytd' as const, label: t('cashflow.compareAlignYtd') },
		{ value: 'full' as const, label: t('cashflow.compareAlignFull') }
	]);

	const unitOptions = $derived([
		{ value: 'total' as const, label: t('cashflow.compareUnitTotal') },
		{ value: 'monthly' as const, label: t('cashflow.compareUnitMonthly') }
	]);

	function handleFocus(raw: string) {
		const nextFocus = Number(raw);
		const resolved = resolveFocusBaseline(yearNumbers, nextFocus, baselineYear);
		if (resolved.focus !== null && resolved.baseline !== null) {
			onpair(resolved.focus, resolved.baseline);
		}
	}

	function handleBaseline(raw: string) {
		const nextBaseline = Number(raw);
		const resolved = resolveFocusBaseline(yearNumbers, focusYear, nextBaseline);
		if (resolved.focus !== null && resolved.baseline !== null) {
			onpair(resolved.focus, resolved.baseline);
		}
	}
</script>

<div class="flex max-w-full flex-wrap items-center gap-2">
	{#if canAlign}
		<Segmented
			label={t('cashflow.compareAlignAria')}
			value={report.align}
			options={alignOptions}
			onchange={onalign}
		/>
	{/if}
	<Segmented
		label={t('cashflow.compareUnitAria')}
		value={unit}
		options={unitOptions}
		onchange={onunit}
	/>
	{#if showPairPicker}
		<div class="flex items-center gap-1.5">
			<span class="text-caption text-ink-muted">{t('cashflow.compareFocusLabel')}</span>
			<Choice
				label={t('cashflow.compareFocusAria')}
				value={String(focusYear)}
				options={yearOptions}
				onchange={handleFocus}
				class="tabular-nums"
			/>
			<span class="text-caption text-ink-muted">{t('cashflow.compareBaselineLabel')}</span>
			<Choice
				label={t('cashflow.compareBaselineAria')}
				value={String(baselineYear)}
				options={baselineOptions}
				onchange={handleBaseline}
				class="tabular-nums"
			/>
		</div>
	{/if}
</div>
