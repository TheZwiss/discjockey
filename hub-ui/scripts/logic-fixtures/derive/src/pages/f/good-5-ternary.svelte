<script lang="ts">
  import type { Kind, Row } from '$lib/bridge/types';
  let { r, param }: { r: Row; param: string | undefined } = $props();
  function isKind(v: string | undefined): v is Kind {
    return v === 'a' || v === 'b';
  }
  const kind = $derived(isKind(param) ? param : 'a');
</script>

<p>{r.off ? r.name : '—'} {kind}</p>
