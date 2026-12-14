<script lang="ts">
  import Badge from '../../lib/components/Badge.svelte';
  import Chip from '../../lib/components/Chip.svelte';
  import Panel from '../../lib/components/Panel.svelte';
  import Surface from '../../lib/components/Surface.svelte';
  import ListRow from '../../lib/components/ListRow.svelte';
  let { tone, badge: b, other, dim: d, off, ...rest } = $props();
  let x = $state(false);
</script>

<Badge tone="warn" />
<Badge tone={'warn'} />
<Badge {tone} />
<Badge tone={other} />
<Badge tone={x ? 'good' : 'problem'} />
<Badge badge={b} />
<Chip dim />
<Chip dim={d} />
<Chip dim={false} />
<Panel />
<Surface data-tone={tone} tone="info" />
<div data-tone={tone}>a</div>
<div data-tone="good">b</div>
<div data-dim={d}>c</div>
<div data-tone={rest['data-tone'] ?? tone}>d</div>
<div {...rest}>e</div>
<ListRow off={false} />
<ListRow off={d} />
<div data-dim={off}>f</div>
<div data-dim>g</div>
