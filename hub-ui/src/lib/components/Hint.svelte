<script lang="ts">
  // The short explanation under a control (design system §6): at most one line. Longer text is cut with an ellipsis
  // and readable in full on hover (`title`); anything that needs more than a line belongs in an InfoTip or a
  // NoteCard, and the rule checker flags a hint over 90 characters outside a surface. `data-hint` marks it. Other
  // attributes (`data-test`) go onto the line.
  // `tone="problem"`: the error the user's own action just caused, beside that control (Stop safely's refusal), or why a
  // list too narrow for a ProblemCard has no rows (the browser column): red, announced at once (`role=alert`), the
  // backend's words verbatim. Its length is the backend's, not the page's, and
  // it stays one cut line, so the block marks it `data-note` (a page never writes the marker itself, final review I5).
  import type { HTMLAttributes } from 'svelte/elements';

  type Props = Omit<HTMLAttributes<HTMLParagraphElement>, 'children' | 'title'> & { text: string; tone?: 'muted' | 'problem';
    /** up to three lines instead of one: only for a refusal that says what to do instead (FolderField, Playlists'
     *  changed-elsewhere card), whose way on must not be the part that is cut */
    wrap?: boolean;
    /** a wrapping hint balances its lines (the default); `false` fills each line, for notes that stand under one another
     *  and must take the same width (Sync's notes under Start) */
    balance?: boolean };
  let { text, tone, wrap = false, balance = true, class: className, ...rest }: Props = $props();
  const problem = $derived(tone === 'problem');
</script>

<p {...rest} class="hint {className ?? ''}" class:problem class:wrap class:balance={wrap && balance} data-hint role={problem ? 'alert' : rest.role}
  data-note={problem ? 'problem' : undefined} title={text} data-tone={tone}>{text}</p>

<style>
  .hint {
    margin: 0; min-width: 0; font-size: var(--fs-small); line-height: 1.4; color: var(--text-muted);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .balance { text-wrap: balance; }
  .problem { color: var(--q-weak); }
  .wrap { white-space: normal; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; line-clamp: 3; }
</style>
