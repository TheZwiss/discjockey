<script lang="ts">
  // A group head's button (`headOf`), with the engine's words; off with the engine's reason. A Resume changes files, so it
  // also waits while anything writes (WriteButton, with that block's reason). "Upgrade all" and "Convert all" only select
  // the group's rows, so they don't wait.
  import { Button, WriteButton } from '$lib/components';
  import type { GroupHead } from './todoModel';

  let { head, onclick, test }: { head: GroupHead; onclick: () => void; test: string } = $props();
  const title = $derived(head.action.blocked_text ?? head.action.tip_text ?? undefined);
</script>

{#if head.resumes === null}
  <Button variant="link" size="sm" disabled={head.off} {title} {onclick} data-test={test}>{head.action.label}</Button>
{:else}
  <WriteButton variant="link" size="sm" disabled={head.off} {title} {onclick} data-test={test}>{head.action.label}</WriteButton>
{/if}
