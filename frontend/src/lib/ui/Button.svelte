<!--
@component
Shared button primitive styled purely with semantic design-system tokens and 44px mobile /
32px desktop touch targets.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { HTMLButtonAttributes } from 'svelte/elements';
	import { cn } from './cn.js';

	export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'danger-ghost';
	export type ButtonSize = 'sm' | 'md' | 'icon';

	interface Props extends HTMLButtonAttributes {
		variant?: ButtonVariant;
		size?: ButtonSize;
		/** Bindable button reference (e.g. for returning focus after closing a dialog). */
		ref?: HTMLButtonElement | null;
		children: Snippet;
	}

	let {
		variant = 'secondary',
		size = 'md',
		type = 'button',
		ref = $bindable(null),
		class: className,
		children,
		...rest
	}: Props = $props();

	const variantClasses: Record<ButtonVariant, string> = {
		primary: 'bg-brand font-medium text-on-brand hover:bg-brand-hover disabled:hover:bg-brand',
		secondary:
			'border border-line bg-sunken text-ink hover:border-line-strong hover:bg-raised disabled:hover:border-line disabled:hover:bg-sunken',
		ghost:
			'text-ink-secondary hover:bg-sunken hover:text-ink disabled:hover:bg-transparent disabled:hover:text-ink-secondary',
		danger: 'bg-loss font-medium text-on-brand hover:bg-loss/90 disabled:hover:bg-loss',
		'danger-ghost':
			'text-ink-secondary hover:bg-loss-soft hover:text-loss disabled:hover:bg-transparent disabled:hover:text-ink-secondary'
	};

	const sizeClasses: Record<ButtonSize, string> = {
		sm: 'h-11 gap-1 px-2.5 text-caption sm:h-7',
		md: 'h-11 gap-1.5 px-3 text-small sm:h-8',
		icon: 'size-11 shrink-0 sm:size-8'
	};
</script>

<button
	bind:this={ref}
	{type}
	{...rest}
	class={cn(
		'inline-flex items-center justify-center rounded-control whitespace-nowrap transition-colors motion-reduce:transition-none disabled:pointer-events-none disabled:opacity-45',
		variantClasses[variant],
		sizeClasses[size],
		className
	)}
>
	{@render children()}
</button>
