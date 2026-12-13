<!--
@component
Shared 7-column desktop header (`INSIGHT_GRID`) with clickable `ColumnHint` popovers for Cash Flow
`Income` and `Spending` lists.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import ColumnHint from '#lib/ui/ColumnHint.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { INSIGHT_GRID } from './bars.js';

	interface Props {
		label: string;
	}

	let { label }: Props = $props();
</script>

<div
	class={cn(
		'mb-2 hidden items-center gap-x-3 border-b border-line px-2 pb-1.5 text-caption font-medium text-ink-muted md:grid lg:gap-x-4',
		INSIGHT_GRID
	)}
>
	<span>{label}</span>
	<span></span>
	<span class="text-right">{t('cashflow.colTotal')}</span>
	<ColumnHint
		label={t('cashflow.colPerMonth')}
		hint={t('cashflow.colPerMonthTitle')}
		class="justify-self-end text-right"
	/>
	<ColumnHint
		label={t('common.vsUsual')}
		hint={t('common.vsUsualTitle')}
		class="justify-self-end text-right"
	/>
	<ColumnHint
		label={t('common.yoy')}
		hint={t('common.yoyTitle')}
		class="justify-self-end text-right"
	/>
	<span></span>
</div>
