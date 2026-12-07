<script lang="ts">
	import { cn } from './cn.js';

	interface Props {
		class?: string;
	}

	let { class: className }: Props = $props();
</script>

<svg
	xmlns="http://www.w3.org/2000/svg"
	viewBox="8 12 48 40"
	aria-hidden="true"
	focusable="false"
	class={cn('h-[18px] w-[22px] shrink-0', className)}
>
	<path
		d="M19.5 14 H44.5 Q47 14 46.75 16.5 L44.7 37 H19.3 L17.25 16.5 Q17 14 19.5 14 Z"
		class="fill-brand"
	/>
	<path d="M19.25 36.5 H44.75 L43.95 44.5 H20.05 Z" class="fill-gain" />
	<rect x="10" y="44" width="44" height="5.5" rx="1.25" class="fill-ink" />
</svg>
