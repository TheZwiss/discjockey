<script lang="ts">
  import { view } from '$lib/view';
  import { Selection } from '$lib/sel.svelte';
  import Hint from '$lib/Hint.svelte';
  import { plural } from '$lib/format';
  let shown = $state(view(false, 'open_panel'));
  const model = new Selection();
  let { a, b, rows, sel }: { a: string; b: string; rows: { name: string }[]; sel: { name: string } } = $props();
  const NOTE = 'script note';
  const n = 4;
</script>

<p>Plain words here</p>
<p>{a} · {b}</p>
<p>{a}</p>
<p>
  Hello {a}, <b>{b}</b> left
</p>
<p>x {#if a}{a}{/if} y</p>
<p>before <!-- a comment --> {a} after</p>
{#if a}
  <p>A {@const y = a + 'const word'} {y} B</p>
{/if}
<p>{shown} · {model.open}</p>
<p>{shown} is on</p>
<p>{model.sel} and {sel.name}</p>
<p>{model.open}{shown}</p>
<p>{`${a} templated`} {plural(n, 'row')}</p>
<p title="{a} of {b}" aria-label="Fixed label" placeholder="Type here" alt="12" class="plain {a}">tooltip</p>
<Hint text="Prop words" tone="warn" id="x-1" test="skip-me" rowTest="skip-me-too" data-test="skip-data" class="plain-class" />
<Hint text="{a} remaining" tone="quiet" />
<Hint text="{a}" tone="good" />
<span data-tone="info" hidden>shown {a}</span>
<ul>
  {#each rows as r}<li>{r.name}</li>{/each}
</ul>
{#snippet sn()}<i>in snippet</i>{/snippet}
<p>s1 {#snippet sn2()}<b>inner</b>{/snippet} {a} s2</p>
<p>{@html a} tail</p>

<style>
  .x::before { content: "\2192 style"; }
</style>
