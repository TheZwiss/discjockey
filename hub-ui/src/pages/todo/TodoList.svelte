<script lang="ts">
  // The list area of To-do under its header: the filter strip (Segmented: All and four groups, the rest under More),
  // then ONE list Surface that fills the height and scrolls in place (`grow`), whatever the library's size: the groups
  // are ListSection heads among its rows, sticking while their rows pass, so a long group never pushes the others off
  // screen; a single group names the list itself. Show hidden sits in the list's head, and under the card that says
  // there is nothing to do. The strip and the heads say what the engine sent: its filters, each group's `n`.
  import type { Snippet } from 'svelte';
  import { Button, EmptyState, ListSection, Segmented, Surface, isSelected, type Selection } from '$lib/components';
  import type { Todo, TodoFilter, TodoGroupKey } from '$lib/bridge/types';
  import { FILTER_MAX, flatten } from './todoModel';
  import TodoRow from './TodoRow.svelte';

  let { data, filter, sel, showHidden, onfilter, onchoose, ontogglehidden, headAction }: {
    data: Todo; filter: TodoFilter; sel: Selection; showHidden: boolean;
    onfilter: (f: TodoFilter) => void; onchoose: (key: string, e: MouseEvent) => void; ontogglehidden: () => void;
    /** a group head's own action, the page's: none for the other groups */
    headAction: (key: TodoGroupKey) => Snippet | undefined;
  } = $props();

  // sections only when the list shows more than one group
  const sections = $derived(data.groups.length > 1);
  const only = $derived(!sections ? data.groups[0] ?? null : null);
  const rowCount = $derived(flatten(data).length + (sections ? data.groups.length : 0));
  // the cells of a `TodoRow`: cover, name, the badges
  const COLS = '--row-cols: 28px minmax(0, 1fr) auto';
</script>

{#snippet hiddenToggle()}
  {#if data.hidden_count || showHidden}
    <Button variant="link" muted size="sm" onclick={ontogglehidden} data-test="show-hidden">
      {#if showHidden}Hide hidden tracks{:else}Show hidden · {data.hidden_count}{/if}</Button>
  {/if}
{/snippet}

<!-- the strip only when there is something to choose: All alone would be one stretched segment -->
{#if data.filters.length > 1}
  <Segmented options={data.filters} value={filter} onchange={onfilter} label="Show" max={FILTER_MAX} test="todo-filter" />
{/if}
{#if data.empty}
  <Surface kind="card" data-test="todo-empty">
    <EmptyState kind={data.empty} />
    {#if data.hidden_count || showHidden}<div class="again">{@render hiddenToggle()}</div>{/if}
  </Surface>
{:else}
  <Surface kind="list" label={only ? only.label : 'All to-dos'} summary={only ? String(only.n) : undefined} hint={only?.hint} wrapHint summaryTest="todo-count"
    header={data.hidden_count || showHidden ? hiddenToggle : undefined} style={COLS}
    action={only ? headAction(only.key) : undefined}
    grow={{ rows: rowCount, tall: true }} data-test="todo-list">
    {#each data.groups as g (g.key)}
      {#if sections}<ListSection label={g.label} summary={String(g.n)} hint={g.hint} wrap
        action={headAction(g.key)} test="todo-section" />{/if}
      {#each g.items as i (i.item_key)}
        {@const on = isSelected(sel, i.item_key)}
        <TodoRow item={i} selected={on} multi={g.multi} reveal={on && i.item_key === sel.anchor}
          onclick={(e) => onchoose(i.item_key, e)} />
      {/each}
    {/each}
  </Surface>
{/if}

<style>
  .again { display: flex; justify-content: center; }
</style>
