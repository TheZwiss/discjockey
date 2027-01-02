# Hub design language

Living document. **Read it first for any hub UI work.** It is the practical digest of the spec
`docs/2026-10-20-hub-design-system-design.md` (cited as §N below). The spec stays the authority and holds the reasons;
this doc says what to do. Update it in the same commit as any change to `tokens.css`, a frame or a block.

What you need, in this order:
1. This doc (the rules, each with a Do and a Don't).
2. The gallery, `#/dev/gallery` in fake mode (`cd hub-ui && npm run dev`): every block in every state, each section
   headed by the rule it carries. It is the catalogue; copy from it.
3. The Sync page, the reference (last section), and its shots `hub-ui/screenshots/sync-*@<size>.png`.
4. For page work: `docs/hub-page-brief.md`, the playbook.

Screenshots sit in `docs/hub-design-language/`. Do shots come from the gallery and the redesigned Sync page. Don't
shots come from pages before their redesign (they still broke the rules) and from the space mockup. Task 1's
`hub-ui/screenshots/before/` set no longer exists, so where no real example of a break is left, the caption says so.

---

## 1. Space (§3)

**Window sizes.** Designed at 1280 × 800, must work from 1100 × 700 up to 2560 × 1440. Check all three.

### Rule: more space shows more, never bigger
Type, controls, cards and buttons have fixed sizes. Extra width shows optional columns; extra height shows more rows.
The panel never takes free width.

| Do | Don't |
|---|---|
| ![Sync at 2560: the list stops at 900 px and centres, the panel stays 360 px](hub-design-language/do-more-space-at-2560.png) | ![The old Sync: the panel swallows the window, its button stretches across it](hub-design-language/dont-panel-swallows-space.png) |
| Sync at 2560 × 1440: rows stop at 900 px and centre, the panel stays 360 px, the button keeps its size. | The old Sync (`docs/hub-mockups/design-system/space-rule.html`, "Today"): the panel takes all free width and its button grows with it. |

### Rule: exactly two page frames
Every page uses one, from `hub-ui/src/lib/frames`:
- **`ListPanelFrame`** (snippets `main`, `panel`; `emptyPanel` text; `wide`): sidebar 168 · list area · panel docked
  right, **360 px**, **320 px** below 1240 px window width (one step, never fluid). List content grows to **900 px**
  (`wide`, Library's table: **1200 px**), then centres.
  `panelMode="inspector"` (Library only): the panel is the details **when wanted** (Library opens it when a track is
  picked, unless the user hid it by hand), there only while `open`, at the
  same widths with the same `Panel` and `data-panel`; the list takes its final width at once and the inspector slides
  in from the window's right edge over the freed space, and out the same way (motion table). Closed it is `inert` and
  hidden. Every other page keeps the docked panel.
- **`ColumnFrame`** (snippets `content`, `foot`): content up to **900 px**, centred. For the running sync, the end
  screen, Settings, Setup.

A child that scrolls inside itself (Library's table) marks its root `data-scrolls-itself`; the frame then gives it
exactly the scroller's height instead of growing around it. Only that child gives way: everything above it keeps its
natural height (a `Segmented` clips its overflow and would otherwise shrink to a sliver).

### Rule: the frame is an L, the foot belongs to it
The window's chrome is one **L-shaped frame**: the sidebar and, while something goes on, the **foot** (`lib/shell/Foot.svelte`,
44 px, `--activity-h`, full window width under sidebar and page). Both are one material, `--sidebar-bg`, painted once
by `App.svelte` behind them, so they never meet in a seam; the page sits inside on black. Only the page's edge has a
line: the sidebar's right border, continued along the page's lower edge (1 px `--surface-line` from `--sidebar-w` to the
right). Chrome joins this frame; it never floats over the page or reserves a strip of its own.
- **Two sidebar forms, and the browser column in Library** (library stage 5, D16 rules 1, 2, 4, 6; `Sidebar.svelte`,
  its state in `lib/stores/chrome.ts`). The sidebar is **full** (168 px,
  `--sidebar-full-w`) or a **rail** (50 px, `--rail-w`): the rail is the full sidebar with its labels folded away, and
  the glyph column (18–32 px from the window's edge) and every row (30 px, 2 px apart) stay put, so no icon moves; the
  selected pill becomes a 30 × 30 square. The pages' icons are drawn (`NavIcon`), the only label in the rail, named
  by a `Tip`. Library remembers its form (rail by default), all other pages share one (full by default); ⌃⌘S folds.
  In Library and Sync (issue 36) the frame also holds the **browser column** (the collections and their filter; 200–360 px, 240 by
  default: `--browser-w-min` / `-default` / `-max`), in the same material. `--sidebar-w` is the chrome's whole width
  (the form, plus 1 + the browser's width while it stands), so the page's edge, the foot's line and its seek area
  follow it. **One more line inside the chrome:** the sidebar's right edge while the browser stands beside it, the
  same hairline as the page's edge, so the icon column and the collections read as two levels, pages | collections.
  Library and Sync are one place for the chrome (`placeOf`): they share the form, and the column stays put between
  them. On Sync the column is the same, row for row, with one change: every playlist's and folder's count gives its
  place to a switch that puts it in or out of the sync (the whole row is the switch, its tooltip says what it holds
  for the sync; while a sync runs the switches hold). Nothing there leads to Library (issue 37): All tracks and Not in
  a playlist step aside, the right-click menu has no Open, the filter finds switches (Enter flips the highlighted one;
  no hand-off, a quiet "No playlist or folder called …" row when nothing matches). A folder switched off takes its
  crates along (their switches show off and can't turn on, each keeping its own setting); a crate hidden from the
  sidebar goes with its folder.
  A column that can't be read says the engine's headline in its rows' place, with a "Try again" link that reloads it
  and the page together: a `ProblemCard` with its button doesn't fit at 200 px (the page beside it has the room).
  Below 1240 px (`--panel-narrow-below`) Library holds the browser or the details beside the list, not both: an open
  inspector steps the browser back behind the rail, and ⌘K or ♫ brings it back and closes the details.
- **The fold button and the rail's signals.** The fold button (the macOS sidebar symbol, a Tip "Hide sidebar ⌃⌘S" /
  "Show sidebar ⌃⌘S") sits on the glyph column at the top of both forms, and "Discjockey" (with the update line under
  it) folds away beside it but keeps its height, so no row below moves. The rail carries the full form's signals in the
  same colours: To-do's count as a neutral pill on the glyph's top-right corner, growing rightwards
  (`--rail-pill-bg`; two digits, "99+" above, set tighter in the same size and ending where two digits end, so it keeps their corner; the full form
  prints the count in the count column), Download limits' yellow dot where it always is, and a running sync
  as a neutral 2 px ring round ⟳ whose arc is the share done (`Ring mark`; the full form prints "12/40" in the count
  column). Every rail icon has a Tip with its page's name, its signal in words ("To-do · 5 to look at", "Sync ·
  syncing, 12 of 40") and its shortcut as a key cap. Library's ♫ goes back to the collection it was left at.
- **The keys** (`lib/shell/keys.ts`, one window-level handler in `App.svelte`): ⌘1–⌘6 the pages in the rail's order
  (by the key's place, so any layout reaches them), ⌘, Settings, ⌘K Library with its filter focused, ⌘I the details
  (Library only), ⌃⌘S fold. All carry ⌘, so they work from a text field too; never in a dialog, never repeated by a
  held key. Space and ⌘← ⌘→ stay the player's, ⌘F the page's track search, ↑ ↓ Enter Esc whatever has focus. Not in
  the View menu: pywebview 6.2 adds a program's menus only as new menus beside its default View menu (and its menu
  items take no key equivalents), so a "Hide Sidebar" item there would mean a second View menu; the key stays.
- **The sidebar's Library group retires:** the collections live in the browser column, every row one line (the
  two-line crate rows and the watched folders' balanced wrap retire with it); Library is a page of its own in the nav
  (♫). On pages without the browser the sidebar holds only the pages, plus Favourites as shortcuts without counts
  (D16 rule 4; step B, below).
- **Favourites** (library stage 5 B5, D16 rule 4's second half; `BrowserColumn.svelte`, `browserModel.ts`). The user's own
  list of playlists and folders, the first section of the browser column and, as shortcuts, of the full sidebar on the
  other pages. It is the one list the user orders by hand, so it is the only place a row can be dragged: a playlist or
  folder row dragged into it joins it, a favourite dragged inside it moves, anything dropped elsewhere (or Esc) goes
  back. The row lifts in 120 ms, the others part in 200 ms ease-out, the drop settles on a critically damped spring
  (response 0.3); under reduced motion it just lands. ⌥↑ / ⌥↓ on a focused favourite move it one place, saved like a
  drag. Empty, the section shows a dashed landing row, "Drag a playlist or folder here" (the house shape for a place
  waiting to be filled). While the filter has text Favourites steps aside (a match shows once, in its own section). The
  full sidebar's favourites carry no counts and no drag: a long name ends in "…" with its tooltip, a click opens Library
  at it, and the one on screen wears the current pill (a favourite's pill sits on its topmost row, so a collection
  never shows two). A save is optimistic; any refusal puts it back with the toast "Couldn't save your favourites." (a
  crate switch's: "Couldn't save that."), the engine's message under it. The right-click menu (`ContextMenu`) on a
  browser row: Open · Play · Add to favourites / Remove from favourites · Hide from sidebar (crates only, with
  "Settings brings it back") · Show in Finder (only where a folder can be opened); the row it acts on keeps the accent
  ring while the menu is open.
- **The foot holds what goes on:** the player bar while a list plays (a queue, plan now-playing), the sync's status
  while the hub's own sync runs (not on Sync itself), or both in one bar (the sync's short form at the bar's right end).
  No foot when neither.
- **The player bar:** grid `minmax(0,1fr) auto minmax(0,1fr)` with the same padding on both sides, so ⏯ sits exactly
  on the window's centre; left the 28 px cover, the title and "Artist · list" (a link back to the list, the playing
  track selected), starting at the sidebar items' inset (18 px); middle the times (fixed 44 px each, so nothing moves)
  around ⏮ ⏯ ⏭; right [sync] · ⤮ · | · ⌄ Hide player · × Stop, the Stop glyph 18 px from the window's edge.
- **The position is the page's lower edge:** the played part is 2 px of `--accent` on that line; under the pointer it
  thickens to 4 px with a knob and the time under the pointer; click or drag seeks, 1:1 with the pointer (`scrub`).
  The hit area is 10 px, centred on the line. While a track loads, no fill.
- **Hide folds the bar into the sidebar:** a **Now playing** row above Settings (`NowPlayingRow.svelte`: the "Library"
  label's style, a 32 px row with a 22 px `PlayButton`, the title, a 22 px ⌃ `Button icon xs`, the position as a 2 px
  line under the title). Show (⌃ or the title) unfolds it again. In the rail it stacks on the glyph column: ⌃ Show
  player, the same 22 px `PlayButton`, the row's 2 px position line under it, and one Tip naming it all ("Artist –
  Title · list · Show player"); the PlayButton's own tooltip stays off there (`title={null}`), so it never shows two.
- Disabled controls are grey, never removed (a list of one: ⤮ ⏮ ⏭ grey; the end of the list: ⏭ grey).

| Do | Don't |
|---|---|
| Gallery, Foot (`base-gallery-foot`): every state of the bar on its L, and the row. Library playing (`library-now-playing`), Dashboard with a sync (`base-shell-foot-sync`), hidden (`library-now-playing-hidden`). | The two forms the user rejected for now playing (mockup rounds 1–2): a floating pill over a reserved strip under the page (takes space and still looks detached), and a player crammed into the sidebar (too tight). |

### Rule: a panel is head, fill, foot
**`Panel`** (`lib/frames/Panel.svelte`, snippets `head`, `fill`, `after`, `foot`):
- `head` and `after` keep their natural height and never shrink. `fill` holds the one list of unknown length.
- `fill` grows to its list's height, not past it; the spare height sits above the foot. A cut list ends on whole rows
  plus a **half-row peek** under the end fade, so it never reads as complete. The minimum and the peek come from the
  list's own min-height (`floor` in `growSpare`); a list whose rows differ in height (a `ListRow wrap`, section
  heads) is cut by its rows' measured tops, so the peek still lands inside a row. **One grow group per Panel**: the spacer holds one group's spare (dev
  mode warns about a second).
- Scroll ends fade (`edgeFade` action, `--edge-fade` 16 px to `--edge-fade-to`); when even `fill`'s 3-row minimum
  doesn't fit, the whole body scrolls and its cut fades over a row's height (`--h-row`). `edgeFade` follows added and
  removed children one by one; a child that later switches to or from `display: contents` isn't noticed.
- `foot` holds the page's main action and **never scrolls away**.
- **Every list that grows over time is anchored and scrolls in place** (playlists, runs, folders): a `ToggleGroup
  grow` or a `Surface grow` in `fill`, or a `Surface grow` as the last item of a page frame's list, which then keeps
  the list area at the window's height (`data-scrolls-itself`). A `ToggleGroup`'s rows also hold their scroll while
  rows come or go above the ones on screen (`scrollAnchor`: the first row whole at the top stays where it is; a list at
  its top stays at its top). Lists that grow are never stacked one above another
  in a scrolling column, where a long one pushes the next off screen. A list with a fixed maximum (Dashboard's Needs
  you, three rows) keeps its natural height.

| Do | Don't |
|---|---|
| ![Sync at 1100 × 700 with many playlists](hub-design-language/do-panel-at-1100.png) | No old shot is left. The break was a panel whose button scrolled out of view at 1100 × 700; the checker now fails it (`clipped`). |
| Sync at 1100 × 700, 17 playlists, before issue 36 (the playlists have since moved to the browser column): Playlists scrolled inside with a peek, What to do followed, Start sync stayed in view. | |

### Rule: optional columns by container query, never horizontal scroll
Optional columns appear through `@container` on the list, never window media queries (Sync's why column from 680 px
list width). Nothing ever scrolls sideways: long text ends in "…" with the full text in `title`.

| Do | Don't |
|---|---|
| ![Long names end in an ellipsis](hub-design-language/do-long-text.png) | No old shot is left. The checker fails any sideways scroll (`overflow`). |
| Gallery, Long text: every long name ends in "…", the right side keeps its place. | |

---

## 2. Visual grammar: show before tell (§4)

### Rule: every quantity is a number plus a visual
A bar, ring, day bar or a count column. Every state is colour plus shape (badge, dot or icon), never colour alone,
never text alone.

| Do | Don't |
|---|---|
| ![Sync panel: count and run time as StatCards, the DayBar, the amount Segmented](hub-design-language/do-number-plus-visual.png) | ![All runs: each run is grey sentences](hub-design-language/dont-numbers-as-sentences.png) |
| Sync: count and run time as `StatCard`s, today vs later as a `DayBar`, playlists with their counts in a column. | All runs before its redesign: each run is lines of small text; nothing to see at a glance. |

![Badges: colour plus shape](hub-design-language/do-colour-plus-shape.png)
*Do: gallery, Badge · QualityBadge. A state is a coloured badge with a word, never colour alone.* A `QualityBadge`'s ↑ is a badge like the one beside it, with "Upgrade ready" as its own `Tip` (`Badge tip`): never a wrapper around one badge of a pair, which sets it on a text baseline a pixel off the other. For VoiceOver the ↑ is named by the hidden words "Upgrade ready" beside the pair, titled or not: a `Tip` describes its element only while open, and a badge takes no focus. `QualityBadge titled={false}` drops its own hover words (that `Tip`, and the "The sound hasn't been checked yet" title) where a `Tip` already says the state (TrackHead's state line: its word, or the badge's Tip when the word is hidden), so one hover never shows two tooltips.

### Rule: everything sits in a container
A `Surface` card, list or table. On the bare background only: the page title and its status line, section labels,
and a one-line `Hint` directly under the control it explains.

| Do | Don't |
|---|---|
| ![Sync end screen: stat cards and lists](hub-design-language/do-everything-in-a-container.png) | ![Settings: sentences and buttons loose on the background](hub-design-language/dont-prose-on-the-background.png) |
| Sync's end screen: counts in `StatCard`s, everything else in `Surface list`s, one Hint above the folder lists. | The old Settings page (replaced 2026-10-22, kept as the example): captions, sentences and buttons float on the black. Today's Settings puts each of them in the panel's labelled card. |

### Rule: each kind of choice has exactly one form

| Choice | Form |
|---|---|
| on/off, several items | `ToggleGroup` of `ToggleRow`s: switch · cover/icon · name · count; header "N of M on" with All · None; search from 7 rows (`search={false}` for a fixed set the app defines) |
| one of up to 6 | `Segmented`, with counts where useful |
| one of a few, each with a consequence | `ChoiceGroup`: radio rows in a list Surface; the picked row lists what it does (`OutcomeList`), the others a one-line summary; nothing picked until the app has a clear recommendation (To-do's "In rekordbox", "Which file stays?") |
| one of many | a selectable list |
| filters over a list | `Segmented` on one line, never wrapping; the rest go into its "More" menu |
| a single on/off setting | a switch in a row of a grouped list |

`Segmented` segments are equal width. When the full labels don't fit, the strip turns **tight** by itself (measured):
the unchosen segments may shorten to "…", the chosen one keeps its label (capped at half the strip, only while tight). More than `max` (6) options go into "More ▾",
and the chosen one always stays on the strip. To-do uses `Segmented` (`max` 5: All and four
groups, then More); Library uses it for its quality filter. A strip with only one option (All) is left out.

| Do | Don't |
|---|---|
| ![Running sync: the filter is one Segmented strip](hub-design-language/do-filter-segmented.png) | ![To-do at 1100: filter chips wrap onto a second line](hub-design-language/dont-wrapping-filter-chips.png) |
| The running sync: All · Lossless · Lossy · Problems as one `Segmented` with dots and counts, edge to edge. | To-do at 1100 before its redesign: the old filter pills wrap onto two lines and stop short of the rows' edge. |

![ToggleGroup in every state](hub-design-language/do-toggle-group.png)
*Do: gallery, ToggleGroup · ToggleRow. An off row stays readable (`--text-muted`); the switch carries the state.*

### Rule: rows sit on a column grid
Use `ListRow`: fixed lead columns (tick, cover), a flexible name, fixed trailing columns (badge, count, action). Counts
right-aligned with tabular digits; covers one size per list; badges in their own column. A row action that only some
rows have gets a fixed-width slot (`--w-row-action`, 64 px) in every list of the view, so badges line up down the page.

### Rule: one filled button per screen
`Button` variants (`lib/components/Button.svelte`):
- `filled`: the one main action of a screen, or of a dialog (it sets `data-primary`). **One per screen.**
- `primary` (orange outline): a forward step that isn't the main one. `secondary`, `danger`, `link` (minor actions),
  `icon` (an icon-only row action such as ⊘; `destructive` turns it red on hover).
- Natural width always; `wide` only in a panel foot. `icon` is a 26 px square at least (`--h-ctl-sm` as its
  min-width, so the checker reads it as its natural size).
- An action inside a line of text is `Button variant="link"` (Sync's "Download limits →" in the day card), never a
  raw `<a>`: it brings the press dim and the off state.

![Buttons](hub-design-language/do-buttons.png)
*Do: gallery, Button. Don't: no old shot is left; the checker fails a second filled button (`primary`) and a stretched
button (`button`).*

### Rule: colour has fixed jobs
Orange = action and selection, and the user's own usage and change (Download limits' usage bars, the new limit line).
Green, yellow, red, purple, grey = quality. Red also = a problem. Yellow also = waiting or limited (`NoteCard` `warn`,
the Download limits dot). **Risk** is the one other job green, yellow and red have: how safe a pace is (green safe,
yellow easier to notice, red risky), through the `--risk-*` tokens, and only on Download limits' `RiskScale`, its
verdict, the 14-day bars and a service's status. No other colours. A read in progress is status, so it is neutral
(Sync's reading card), not orange.
**An outcome in a decision** (`OutcomeList`, inside a `ChoiceGroup` or a card that states a consequence) has its own
three: green ✓ = kept (stays as it was, or fits), a yellow ringed ! = needs a step from you, red ✕ = something is lost; a file's
destination is grey with a folder glyph. The glyph carries the meaning too, so the line reads without the colour.
**Kinds of work** (issue 36): Sync's `KindStrip` alone shows the plan's kinds in five colours of their own
(`--kind-*`), two families away from every other job: the downloads blue (new, file gone), the weekly checks teal
(missing songs, lossy files), bought files neutral. Only in that strip's `ShareBar` and its rows' icons; the plan
rows' kind icons stay in text colour.
**The one exception:** a service's logo (`ServiceMark`) keeps its own colours. It is an image that names a service,
not a signal, so it never stands for quality, action or risk (plan library stage 5 D7, the user's wish).

**Dim is reserved** (D16 rule 9). In lists of collections (the sidebar, the browser column) half strength means
switched off and nothing else. A name's secondary part keeps the name's colour ("Hardtechno › 2019", "Bounce · Old
Sets"); only its separator is quiet. A part in label grey would read as a dimmed row.

| Do | Don't |
|---|---|
| Download limits: the risk scale, the verdict and the 14-day bars in green → yellow → red; usage bars in orange. | Download limits' first mockup: risk and pace in grey to keep the quality colours "quality only". The user found it "absolutely horrific and depressing": grey can't say how safe something is. |

---

## 3. Look: OLED with depth (§5)

- Background `#000`. Text keeps 4.5:1 on its surface: labels and counts `--text-label`, sidebar `--text-nav`, both
  dimmer than secondary text.
- **Surfaces** are slightly raised (gradient fill, 1 px hairline, inner top highlight, radius 12). Lists use their own
  gradient and row dividers `--line-soft`.
- Controls: border `--ctl-line`, fill `--ctl-bg`, radius 8, hover `--ctl-hover`. The filled button: `--go-bg`,
  `--go-highlight`, `--go-glow`, radius 10.
- **Type scale** (px): 11 labels (uppercase, tracking .7) · 12 small · 13 body · 17 title · 22 page title · 30 stat
  numbers (tabular) · 44 the countdown only. No other sizes (`--type-scale`; the checker reads it).
- One accent `#ff5a1f` (text on black `--accent-text`). Use tokens from `hub-ui/src/lib/styles/tokens.css` only; the
  checker fails any colour that isn't a token value.
- A Surface's label is a title in sentence case (13 px semibold), its summary 12 px muted; uppercase stays for values
  and panel captions. Never rewrite the user's folder names.
- A size that a rule names, or that two places share, is a token, never a literal in a page: `--h-btn` (34 px: buttons, the PageHeader's row,
  TextField), `--h-ctl-sm` (26 px: small controls, the icon button's square, the DayBar), `--w-row-action` (64 px: a
  row's action or number slot), `--gap-split` (3 px: the DayBar's split), `--dim-locked` (.5: the one dim for "can't use
  right now", a disabled Switch and the plan while Spotify is read), `--content-max` / `--content-max-wide` (the frames'
  `data-max` names them) and `--panel-w` / `--panel-w-narrow` / `--panel-narrow-below` (1240 px), the chrome's widths
  (`--sidebar-full-w` 168, `--rail-w` 50, `--browser-w-min` / `-default` / `-max` 200 / 240 / 360; `--sidebar-w` is the
  chrome's whole width), `--surface-list-solid` (a list's colour as one value: a stuck head on it), `--sidebar-solid` (the frame's material as one colour: a stuck head on it, the ring that cuts
  the rail's pill out of a glyph), `--rail-pill-bg` (the rail's neutral count pill) `--h-section-chrome` (28 px: a
  section head on the frame, the browser column's), `--gap-nav` (9 px: a sidebar or browser row's glyph to its name)
  and `--t-hint-delay` (300 ms: a hover hint that waits, the browser edge's line).

| Do | Don't |
|---|---|
| ![Surface: card, list, table, tones](hub-design-language/do-surface.png) | No shot: the hairline blocks it replaced are deleted. |
| Gallery, Surface: `card`, `list` (with header, `bulk`, `foldable`, `sticky`), `table`, and the tones. | A bordered box of your own, or a title floating on the page. |

---

## 4. The page header (§5a)

Every page starts with one **`PageHeader`**; a page never builds its own title row (Setup too: "Set up Discjockey" with
Finish later in its `actions`).

```
[Title · status line] .......................... [page actions] [Playlists read 2 min ago  ↻ Read playlists]
```

- Props: `title`, `sub` (the status line, 12 px, on the title's baseline), `actions` (snippet: search, Full report),
  `readStatus` (show the read slot), `readStatusInBody`, `readStatusState`. The title never shrinks and the status line is
  never cut: when it doesn't fit beside the title it wraps under it, balanced, breaking between words and after a "·"
  (never before it), so the header grows by a line only where the words need it. Only a title longer than the whole
  lead (a folder name) ends in "…".
- **`sub` as a list of parts** (Library's collections): the parts in order of importance ("472 tracks", "8 folders
  with music", "~/Music/Rekordbox Library") on the title's line only. When they don't all fit, whole parts drop, the
  last first, down to none; a part is never cut mid-word, and the whole subtitle is the tooltip (the title's too, so
  it can be read when every part has dropped). The space before the first part is that part's own. CSS only (the parts
  wrap onto a clipped second line behind a zero-width strut), so it follows the width live. The title keeps its whole
  width and ends in "…" only when even the title alone doesn't fit, except for the **first part, which never drops**:
  the title gives way to it (ends in "…") instead, because the first part is what the page says nowhere else (a
  playlist's "YouTube Music playlist": the sidebar shows only the logo, and its name the title repeats).
- The **read slot** (the playlists' read status, every service at once; the wire field is `read_status`, the block
  `ReadStatus`) is always last, so its right edge is the content's right edge. It is on Dashboard, Sync
  (before the start), To-do and Playlists. `ReadStatus` is placed only by this slot; the checker fails it anywhere
  else (`read-status`). With a stored read problem the slot is long (headline, the way on, Read playlists): where it
  doesn't fit beside the title, only it takes a line of its own, still at the right edge. The page's actions stay on
  the title's line, and a `sub` of parts keeps its width (the slot moves down before a part drops).
- The header spans its frame's content box (the list area, never the panel). Height at least 34 px; content starts
  `--s-3` under it, so it starts at the same y on every page.

![PageHeader in every state](hub-design-language/do-page-header.png)
*Do: gallery, PageHeader. Don't: no old shot is left; before Task 10A, Dashboard put the Spotify status left beside
its greeting while Sync and To-do put it right, and Settings' title sat 12 px off every other title.*

### Rule: a state is said once, one action per intent (§11)
A state is said in one place, where the user looks for it, and each intent has one control. When you find a duplicate,
remove it on every page, not just yours.
- "The playlists can't be read" is two derived stores in `lib/stores/hub.ts`: `readBlocked` (yes or no; the header
  slot reads it and only turns Read playlists off, its reason "Connect Qobuz first.") and `readBlock` (which problem and
  which service; the shell's banner and Sync's card read it). Only a service `playlists.txt` uses blocks the read (a
  Spotify left out in Setup is no problem while no line is on Spotify). The banner says it with Connect {Name} →.
  One wording everywhere: the engine's (`read_status.login_block`, and `said` on every other problem).
- Read playlists lives only in the header slot. Cards don't repeat it.
- **A page takes a banner over only through `bannersSaidInBody`** (`lib/stores/shell.ts`): the view that says the
  state in its body calls `$effect(() => sayInBody({ console, readStatus }))`, which clears itself when the view goes.
  The shell imports no page. A view never loses the warning: it claims a banner only while it really shows its own.
- **Sync's use of it:** the before-start view shows reading and Spotify problems as cards in its body
  (`readStatusInBody`), so the slot keeps only the control. It claims `console` only while it shows a plan (Start
  off, with its Hint, the engine's words for the holder: "Tidy-up running in the Terminal · 12 of 80 · Techno": a
  Terminal job that is not a sync), and `readStatus` only while the card above the plan can show. The up-to-date,
  empty and preview-error views keep the console banner (`sync-before-up-to-date-console`). A sync the Terminal runs
  is not a plan with a note: the live view shows it (below), and claims `console`, its header saying "In the
  Terminal". The own running and end views keep both banners.

---

## 5. Motion and text (§6)

### Motion
| What | How |
|---|---|
| Press | Only compact controls shrink: buttons `scale(.98)`, small and icon buttons `scale(.97)`, instantly on pointer-down (`--t-press`). Rows, headers, disclosure toggles and joined segments highlight (`--ctl-press`); text links dim (`--link-press`). |
| A state change that confirms a decision (switch, tick) | `--t-state` (200–260 ms), `--ease`. |
| Hover | `--t-hover` (120 ms). |
| Selection after navigation or an arrow key (sidebar, `Segmented`) | Instant. |
| A value that changes on its own (bar, ring, quality bar after a refresh) | `--t-value` (~420 ms). A value shown for the first time is drawn at once; **bars don't fill on load**. |
| A value the user just caused (the DayBar after an amount click) | `--t-reply` (280 ms). |
| Live progress during a sync | linear, `--t-live`; nothing bounces. |
| Popovers and menus (InfoTip, Tip, More, context menu) | Fade and grow from `scale(.97)` at the trigger, `--t-pop` (140 ms); close at once. An InfoTip waits 300 ms on hover, a Tip 500 ms. **Once one tip is open (or just closed), the next opens instantly**, InfoTips and Tips alike (`infoTipModel.ts`, `tipRegistry.ts`). Modals only fade. |
| Entrances | At most a ≤ 150 ms fade. CSS transitions only; nothing waits for an animation. Reduced motion: fades only. |
| The chrome: folding the sidebar, into and out of Library (D16 rule 5) | **The page lays out once, the chrome moves over it** (the foot's rule, for the sidebar and the inspector): `--sidebar-w` changes at once and only the chrome's edge glides, so a shrinking chrome uncovers the page and a growing one covers space already empty. Fold 168 ↔ 50: `--t-fold` (220 ms) on `--ease-drawer`, labels fade out in the first 90 ms and in during the last 120 ms; icons don't move. Into Library: the edge glides in `--t-fold` while the labels fade, the browser's rows fade in over the last 150 ms, 8 px from the left; the glide starts once the page's first frame has painted (two animation frames: that frame mounts the table and is long, and a glide started with it would be mostly over before anything is drawn; not under reduced motion). Out of it quicker: the rows fade in 90 ms, the edge glides back from 50 ms in 150 ms. Tokens: `--t-fold-fade-out` (90), `--t-fold-fade-in` (120), `--t-fold-rows-in` (150), `--t-fold-exit` (150), `--t-fold-exit-delay` (50); each delay is the fold's time less the fade's. The step-back below 1240: the browser goes 24 px behind the rail and fades in `--t-slide-out`, and comes back in `--t-slide-in`, on `--ease-drawer`. Other page switches never move the chrome. Dragging the browser's edge: 1:1, no easing; double-click back to 240 in `--t-fold`. How (`Sidebar.svelte`): the page's room is `--sidebar-w` at once; the chrome lies over the body's left edge with its own width (a CSS transition, so a second ⌃⌘S turns it round from where it is) and its right border is the page's edge; with the foot there it also covers the foot's first two pixel rows (`--foot-edge-h`: its line and the played part; held until the foot's 240 ms way out is over), and a floor line draws the foot's line from the chrome's edge to the page's, so the L stays joined mid-glide. The browser column stays mounted outside Library (hidden, `inert`, its scroll kept). Reduced motion: widths at once, contents cross-fade in `--t-fade`. |
| The details inspector (`ListPanelFrame panelMode="inspector"`) | The page lays out once, the chrome moves over it: the list takes its final width at once; the inspector slides in from the window's right edge (`translateX(100%)` → 0) in `--t-slide-in` (240 ms) and out the same way in `--t-slide-out` (200 ms), both on `--ease-drawer` (`cubic-bezier(.32,.72,0,1)`, no bounce); a CSS transition, so a second toggle turns it round mid-way. A selection change inside it is instant. Reduced motion: it fades in place, `--t-fade` (150 ms). |
| The frame's foot (plan now-playing) | Appear: up from the window's bottom, 220 ms, strong ease-out (the page makes room at once, only the contents move); Stop: down, 180 ms. Hide: the bar's contents move 40 px left towards the sidebar's corner and fade, 240 ms ease-in-out, then the row fades in; Show: the same path back, 280 ms. Track change, play/pause, shuffle and the keys: instant. Reduced motion: cross-fades. |

`ProgressBar` has `pace`: `value` (moves on its own), `reply` (answers the user), `live` (a running sync). Placeholders
are **the real blocks waiting**, never measured px: `StatCard value={null}` ("—") and `QualityBar by_quality={null}`
(a shimmering track and one cap-height legend line), so height and radius match by construction and nothing jumps
when the numbers draw. `Skeleton` (`shape="card"` takes `--r-surface`) only stands in for content no block can wait
in.

No screenshot can show motion; the gallery shows each `ProgressBar` pace and the DayBar's reply live.

### Text
- Panels use labels and numbers, not sentences.
- `Hint`: one line directly under (or beside) its control; `wrap` (up to three lines) where cutting would lose the
  point (the reason under a foot, Playlists' changed-elsewhere card, the too-many-folders sentence). `tone="problem"`:
  the error the user's own action just caused, in red, announced (`role=alert`), the backend's words cut to one line
  (LiveView's stop refusal).
- `InfoTip` holds text only, no links or buttons (a `role=tooltip`); its ⓘ has no expanded state.
- Anything longer goes behind an ⓘ (`InfoTip`) or into a `NoteCard` (icon + up to about three lines; tones `info`,
  `warn`, `problem`; title only is fine). Never loose on the background.
- Plain English for a non-technical DJ (`CLAUDE.md`).
- **Shared formats** (`lib/format.ts`): every estimate uses `estimate` / `estimateText` ("~75 min" below 2 h, then
  "~2.5 h"); measured times use `minutesLong`; service rows use `serviceName` ("YouTube", not "YouTube Premium").

| Do | Don't |
|---|---|
| ![Hint, InfoTip, NoteCard](hub-design-language/do-hint-infotip-notecard.png) | ![To-do's detail panel: explanation in sentences](hub-design-language/dont-sentences-in-a-panel.png) |
| Gallery, Hint · InfoTip · NoteCard: the only three ways to put explanation on screen. | To-do's detail panel before its redesign: explanation as loose sentences ("not there yet · looks again on 25 Oct", the drop zone's lines). |

---

## 6. Building blocks (§7)

All in `hub-ui/src/lib/components` (frames in `hub-ui/src/lib/frames`), exported from each folder's `index.ts`, and
shown in the gallery (`#/dev/gallery`; the section's `data-test` is given). Pages use only these. **A pattern no
block covers is never built in a page:** stop and flag it; it is added centrally (block + gallery + this doc), then
used.

| Block | File | Gallery | What it does |
|---|---|---|---|
| `ListPanelFrame`, `ColumnFrame` | `lib/frames/` | `gallery-frames` | The two page frames (§1 here); `ListPanelFrame` `panelMode` `docked` (default) or `inspector` with `open` (Library's details: open on a pick, unless hidden by hand); `panelLabel` names the panel's landmark (an inspector without one is "Details"). |
| `Panel` | `lib/frames/Panel.svelte` | `gallery-panel` | `head` / `fill` / `after` / `foot`. |
| `PageHeader` | `lib/components/PageHeader.svelte` | `gallery-page-header` | Title · status line (a string that wraps under the title, or a list of parts that drop whole, last first), actions, the read-status slot. |
| `Surface` | `lib/components/Surface.svelte` | `gallery-surface` | `card` / `list` / `table`; `label`, `summary`, `tone`, `foldable`, `sticky`, `bulk` (All · None), `hint` (a group's one-line hint after the count, printed like `ListSection`'s: no dot between name, count and hint), `fitLabel` (the label is a folder's path, fitted into the head's free width like a watched folder's: `~` for home, parents giving way in whole folders, the folder's own name last; the full path is the tooltip; a path that is not whole beside the head's links goes on a line of its own and the links wrap below it, and is cut only when even the head's width is too narrow), `header` (a Hint there gives way with the label), `action` (the group's own action before `header`, as ListSection's: To-do's "Upgrade all · 12" when one group shows), `grow` (`{ rows, tall? }`: fills its column up to its rows, 3-row minimum plus a peek, rows scroll inside; shared measuring with ToggleGroup in `growFill.ts`); `columns` (a table's column head, ruled and fixed above the rows, a `list` container of the rows' width so optional columns match) and `scroller` (bindable: the rows' scroller of a `grow` or `fade` surface, for a table that renders only its visible rows, or for a caller that names the scroller and puts it on Tab: ConfirmHost's file list takes `tabindex 0`, `role region` and the dialog's title as its name); `fade` (rows that scroll under a height the caller caps in CSS, with `grow`'s faded ends: `edgeFade`); `sortView` (a `ViewReason`: the rows' order is the window's, `data-sort-view`); sets `data-surface`, `data-tone` (the tone passed; a caller's own wins: NoteCard's), `data-list` on a `list`, `data-scrolls-itself` with `grow`, the fold `data-row-hit`. |
| `Button` | `lib/components/Button.svelte` | `gallery-button` | `filled` · `primary` · `secondary` · `danger` · `link` · `icon`; an `icon` can be a toggle (`pressed`: accent text on `--accent-wash-strong` plus a dot, `aria-pressed`, the foot's Shuffle; Library's details toggle) and a toggle switched off by hand that stays so (`switchedOff="Show details"`: its words before the glyph, which keeps its place, in a dashed outline, the house shape for switched off; neutral, since red means weak or a problem and orange means on; the caller passes a struck-through glyph) and `size="xs"` (22 px, a row inside the sidebar). `tip` gives it the house `Tip` (name plus the shortcut's key cap, "Show details ⌘I") in place of a native title. |
| `ChoiceGroup`, `OutcomeList` | `lib/components/` (`choiceModel.ts`) | `gallery-choicegroup` | One of a few, each with a consequence: radio rows (ring · name · "Recommended" in accent caps · one line) in a `list` Surface with `label`, `summary`, `hint` (one line about the whole choice); a picked row shows its `outcomes`, the others their `summary`, a `disabled` row its `reason`, dimmed; `ruled` sets a "neither" row off; `content` replaces a row's middle, `trail` sits at its end outside the radio (a ▶), `foot` is a ruled last section; an option may carry what its row draws ("Which file stays?": the sent file), and both get it back. Arrow keys move the pick (roving tabindex). `OutcomeList`: short lines with a glyph by kind (`kept` / `step` / `lost` / `file`), spans only, so it sits inside a row's button. |
| `ToggleGroup`, `ToggleRow` | `lib/components/` | `gallery-toggles` | On/off rows; `grow` inside a Panel `fill` (one per Panel); search from `SEARCH_FROM` rows (the query clears below it); `disabledReason`: each row's tooltip and a Hint in the head in place of All · None (gallery "Locked"). `placeholder`: the search's words when the label alone doesn't say what is searched; `allMax`: All is off while more rows than this show (a list whose whole would flood where it switches things on asks for a search first; None stays). A `ToggleItem` may carry `tip` (the row's tooltip) and `find` (more words the search finds it by, e.g. a crate's parent folders). A `ToggleRow` alone in a `Surface kind="list"` is a single setting; its `sub` is a wrapping second line that takes the panel's width (the setting's detail, or why it is locked; Playlists' "Rename the folder on disk too"; a row with a `sub` and no count has no count column, so its text runs to the right padding, and the sub breaks with `text-wrap: pretty`, not `balance`), and a row with a `sub` lets its name wrap too (Upgrades' "Upgrade automatically when I sync" in a 320 px panel); `action` puts a link under the text, outside the row's button, as a locked row's way out beside its reason (Settings' YouTube Music: "Go to YouTube sign-in" under "Sign in to YouTube first"; gallery `g-toggle-action`). |
| `Segmented` | `lib/components/Segmented.svelte` | `gallery-segmented` | One of up to 6; counts, dots (none at a count of 0), More, tight mode. |
| `StatCard` | `lib/components/StatCard.svelte` | `gallery-statcard` | 30 px number + unit + label; a bar or ring as its child; `value={null}` is "—", also its loading state; `wrap`: a label that is a sentence (the cutoff's "a lossy file inside the AIFF") takes a second line whole instead of ending in "…". |
| `SummaryStrip` | `lib/components/SummaryStrip.svelte` (+ `summaryStripModel.ts`) | `gallery-summarystrip` | `ShareStrip` with Library's words: a collection at a glance along the page, 72 px, between the header and the filter segments (Library, in place of the panel's summary card): the lossless share in StatCard's type ("63 % lossless" over "290 of 460 checked tracks") · the `QualityBar` (no legend: the segments below carry the dots and counts) · two rows, "Upgrade ready {n}" (the lossless dot) and "Not lossless yet · {all / m / none} in To-do {n}" (a 14 px pill of the good-lossy, weak and fake colours in proportion: the group is mixed, so no single quality's dot), each a link with › only while it leads somewhere (`onupgrades`, `ontodo`); fewer in To-do than not lossless explains itself in a `Tip` under the row (a row that is no link then takes focus for it). Rows highlight, never shrink; without a share the number is a dash with no unit and the line names it ("lossless · none checked yet"); `summary={null}` waits with dashes at the same height. The line under the share and the bar's words are the engine's (`lossless_share_text`, `by_quality_text`); a read playlist's line also counts its songs with a file ("9 of 13 checked · 13 of 18 downloaded": the playlist's count lives here, not in the header, so it is never the part that drops), and its `songs` (`{listed, with_file}`) pass the songs without a file to its `QualityBar` as `waiting` (the dashed end, gallery `g-strip-waiting`). The rows' words are `stripView`'s. |
| `ShareStrip` | `lib/components/ShareStrip.svelte` | `gallery-sharestrip` | The strip's layout for any whole (issue 36): a stat (StatCard's type, a unit, a line under it) · a bar (snippet) · rows of mark, words, a quiet part and a count (`ShareRow`: a link with › when it has `onclick`, a `tip`, `off` dims it). Up to two rows stack in a 300 px column (`SummaryStrip`); more stand three to a column, columns side by side, and under 680 px of strip (a container query) they take a line of their own under the stat and the bar. `stack` (Sync's `KindStrip`) gives one or two rows that line too, because Sync's line grows with its words ("to sync in 5 playlists and 1 folder") and would squeeze the 300 px column until the names were cut; Library's two rows keep their column (its line is short) and `stack` rows are no links (no › column). `mark` draws a row's mark from the row. |
| `ShareBar` | `lib/components/ShareBar.svelte` | `gallery-sharestrip` | A whole in its parts, 6 px (QualityBar's shape): each part as wide as its share in its own colour token, a part switched off dims; nothing to show is the empty track. One image for a screen reader. |
| `DayBar` | `lib/components/DayBar.svelte` | `gallery-daybar` | Today vs later; no limit; limit reached; empty, the track says why in label grey (`empty`, default "Nothing ticked"). Day mode (`input.day`, Dashboard): used today (filled, quiet) · this sync · left (outline) or later. Input from `dayBar` (`dayBarModel.ts`). |
| `DeltaBar` | `lib/components/DeltaBar.svelte` | `gallery-deltabar` | A signed change either side of a centre line, `--w-row-action` wide: a gain grows right in the accent, a loss left in grey; every row of a list passes the same `max`, so lengths compare. The number sits beside it (the caller's). Playlists' move view. |
| `SelectCard` | `lib/components/SelectCard.svelte` | `gallery-selectcard` | One of a few things to pick, as a card that shows its state where you click (`title`, children: usage bar, status); picked = accent edge, `off` = dashed; a row of them is a tablist, ← / →. |
| `RiskScale` | `lib/components/RiskScale.svelte` | `gallery-riskscale` | A number on five equal risk steps in the risk colours; handle 1:1 with the pointer (no transition), `saved` as a tick, keys ← → / Page / Home / End. |
| `StatusMark` | `lib/components/StatusMark.svelte` | `gallery-riskscale` | A state as colour plus shape: ✓ green, ! yellow, ▪ red; `quiet` = outlined ✓ for a check that passed; `none` = an empty dashed circle, neutral, for nothing set up (the ladder's account chips); `back` = a neutral ↩ in a grey ring, a move that will be undone (Playlists' undo confirmation). |
| `AwayTag` | `lib/components/AwayTag.svelte` | `gallery-badge` | Why a track's file isn't there to play, in a list row: the `warn` `StatusMark` (the `!` a watched folder's row shows for the same state) and the engine's short words, "Offline" · "Folder not found" · "Missing" (a file that waits as missing, issue 43), muted 12 px, never cut; the panel's whole line ("Offline: connect the drive") as its tooltip. It takes the row's `away` (`AwayMark`: `text`, `tip_text`) and draws both as sent. Library and To-do put it in place of the quality badge of an away row; in Library that is the quality column, the one fixed column that holds "Folder not found" at every width. |
| `SourceLadder` | `lib/components/SourceLadder.svelte` | `gallery-sourceladder` | Where the music comes from, best first, as a `Surface card` (Settings, Setup): four rungs on a chain (Qobuz · the artist's own file · Premium streams with a chip per account · free streams), each lit in its quality colour or greyed with an outlined node and the chain dashed past it; the state in words on every rung's sub-line (the engine's `LadderRung.text` / `compact_text`); the quality as a `Badge` beside the name, so the sub-line and chips take the full width under it. One `Hint` under it, the engine's `ladder_text` (spec settings-setup §4), the one Hint allowed a second line (never a third): the conclusion is never cut short at Setup's 372 px. `onpick(row)` makes Qobuz's name (a text link) and the chips (26 px buttons, the state read out as "YouTube Premium: signed in") pick a row; a chip that is paused or used up for today is a link to Download limits instead (the engine's `LadderChip.href_kind`, `limitsRoute(service)` → `#/limits/<service>`, on every page: the pause is explained and lifted there); `compact` uses the short sub-lines; each chip's mark, words and link are the engine's `LadderChip` (`tone`, `label_text`, `href_kind`); `downloads={null}` waits (greyed, Skeleton lines on every rung line and the summary). Rungs 44 px (`compact` 40), colours only fade (`--t-state`). |
| `AccountPanel` | `lib/components/AccountPanel.svelte` (+ `accountModel.ts`, controller `accountFlow.svelte.ts`) | `gallery-accountpanel` | One download login (Qobuz, YouTube Premium, SoundCloud Go+), shared by Settings and Setup (spec settings-setup §5). Presentational: renders `phase` (`PanelPhase`: looking · error · found · none · unreadable · waiting · checking · result · working · no_premium · form) and calls `actions` (an `AccountFlow`, the only part that talks to the bridge). Full form: a `Panel` whose head is the gain `StatCard` (256 kbps against about 130 on two bars in the quality colours; Qobuz: its tracks over their share) and the state card, labelled with the service, the risk note behind the ⓘ at the head's end; every line of the card keeps a 16 px gutter (the state's mark, a spinner, nothing) so its sentences share one edge; the foot holds the phase's one filled action (`mainAction`), nothing while it works or waits; `disabledWhy` (`accountBlocked`) is the one Hint, under the button it turns off. `compact`: one Surface card per service (mark · name · state or what it gives · "optional" until it works · ⓘ), its action `filled` only when the page passes `filled`, else `primary`. Qobuz: e-mail + `SecretField` (the password leaves the element only through `takeSecret`), "Google, Apple or Facebook account?" opens a `NoteCard` with the three numbered steps and Set a Qobuz password ↗. "Another browser ▾" is a `ContextMenu` of every browser × profile, marked. Sign out sits beside any saved login (also one that stopped working); a paused or used-up account adds "Download limits →"; a result with nothing to try again (`dismissable`: a failed sign-out, System Settings that didn't open) gets a muted "OK" link back to the account's own state, and Qobuz's failed Check again brings the fields back under its words — no phase is a dead end. |
| `StepStrip` | `lib/components/StepStrip.svelte` | `gallery-stepstrip` | Where you are in a short guide (Setup): one row of equal steps, a number in a ring (✓ when done) and the label. `steps` of `StripStep` (`key`, `label`, `state`: `done` · `current` · `open` · `locked`, `done` also marks the current one ✓); `onpick(key)`. Done and open steps are buttons (`data-step-hit`: they fill their equal share, which the `button` rule allows); the current one carries the accent wash and `aria-current="step"`; a locked step (waits for an earlier one) is no button, unfilled, its ring dashed. 34 px (`--h-btn`); in a narrow strip the others end in "…" and the current keeps its label. Unlike `Segmented`, a step can be not reachable. |
| `NumberedSteps` | `lib/components/NumberedSteps.svelte` | `gallery-numberedsteps` | Steps to follow in order: children are `<li>` rows, the text in one element, a control under it in the text column (CopyCode, SecretField, a button), the number in a 20 px ring, grey; `tone="warn"` puts the numbers in the yellow of the warn card that holds them ("needs a step from you"). Setup's Spotify app, Qobuz's password steps in `AccountPanel`, To-do's "In rekordbox" card (warn). |
| `AddRow` | `lib/components/AddRow.svelte` (+ `addRowModel.ts`) | `gallery-addrow` | Paste a Spotify, Qobuz, SoundCloud or YouTube Music playlist link → `add_playlist` → the found playlist as a card (the service's `ServiceMark` + "Qobuz · owner · 18 tracks", then what reading it takes: "Discjockey can read this playlist", Liked music "Discjockey reads it through your YouTube login" (`readLine`); an unreadable one with its service's own words as a wrapping problem Hint) with its folder name; a refusal or a playlist the service won't show is the engine's sentence as a wrapping problem Hint, a missing login a compact `ProblemCard` with its service's Connect → (only the bridge's sentence, no second button, while the shell banner already asks for that service's login) "Add to the list" calls `onadd(playlist, folder)`, which answers whether it went in (a boolean or a promise of one; the button stays busy meanwhile): only then the field and the card clear, so a refused save keeps the playlist for another try; `draft` is the list it adds to (`PlaylistRef`: duplicate and folder checks). `filled`: that button is the screen's one filled button (Setup's first playlist). Playlists' list head, Setup. Its placeholder is "Paste a playlist link here" followed by the four `ServiceMark`s in the user's order (YouTube Music, SoundCloud, Spotify, Qobuz; `GUIDE_SERVICES`), 14 px, 6 px apart, each with a `Tip` of its name: drawn over the input in its padding and placeholder colour, a click on them goes to the input; they go once the field has text. The field's VoiceOver name says the four services in words. A `setting_off` answer (a link read only once a Settings choice is on: Liked music) is the **needs-setting form**: the cover rule of a found card, the fixed name, logo + "YouTube Music · yours", a yellow `!` line "Reading your Liked music is off", the `Hint` why, Cancel, and one primary action the caller names (`settingAction`: label + onclick(setting); words in `settingForm`). Without one (Setup, which has no way to Settings yet) there is no button and the Hint is the form's `later` words: the same why, then "Turn it on there after setup; add another playlist for now." The form never turns the setting on itself: Settings' warning is read first. `check(link)` fills the field and checks it (the gallery's states). |
| `ContextMenu` | `lib/components/ContextMenu.svelte` | `gallery-contextmenu` (shots `base-gallery-contextmenu`, `-busy`), `gallery-accountpanel` (shot `base-gallery-accountpanel-menu`) | A menu at the pointer or under its button (Segmented's More, a row's ⋯, Another browser ▾, the Library row's right-click). Items may carry a unique `key` (two profiles with the same name) and a `note` in its own right column (`good` colours it as a working state). `separator` draws a hairline above the item (`--popover-line`, inset to the items' text, `--s-1` above and below), so it starts a block of its own: the Library row's way out (Move to Trash…, Don't want it…, Never download) stands apart from the everyday items. Its words stay in the text colour, as macOS draws Move to Trash: the red is the confirm's. `disabled` keeps the item in its place at `--dim-locked`, not pickable and skipped by the arrow keys (its action is running). |
| `ConfirmHost` (`confirm()`) | `lib/components/ConfirmHost.svelte` + `confirm.ts` | `gallery-dialog` (shot `base-gallery-confirm-list`) | The one confirm dialog, asked with `confirm({ title, body, confirm_label, tone, files, note })`, the engine's field names: its `Confirm` / `TrashConfirm` go in as sent, a page's own fixed words take the same shape (every question about an act the engine does is the engine's); only for what can't be undone. A `danger` question opens with Cancel focused, not its red button (a destructive button is not the default: a Return held or typed twice must not confirm what can't be undone); any other opens on its confirm button. The body in the muted text colour; `files` (the files a question is about, `{name, place}`) as a head-less `Surface list` of two-line `ListRow`s capped at four and a half rows, so a dozen scroll inside it with faded ends and the buttons stay in view; `note` (`{title, text}`) as a warn `NoteCard` last, right above the buttons. Cancel is `secondary`; the confirm button `primary`, red (`danger`) for `tone: 'danger'`. It is a `Dialog` (`lib/components/Dialog.svelte`, as is every dialog): Esc and the backdrop close it, focus goes to its first field or `data-autofocus` button, and when it goes, closed or removed while open, back to what had it when it opened, also out of a dialog opened over another. Where that is gone the page says where it goes (To-do: the selected row, `lib/focus.ts` `refocus`). In the "Wrong song?" dialog the versions are a table with named column heads and cells, ▶ names its version and source and says "Stop the preview" while it plays (and stays pressable during a sync), "Allow downloads" hands the focus on to "None of these", and the table alone scrolls in a small window, so the link row stays in view. |
| `FolderField` | `lib/components/FolderField.svelte` (+ `lib/musicFolder.ts`, flow `lib/musicFolderFlow.ts`) | `gallery-folderfield` | A folder chosen with the Mac's dialog, never typed (Setup, Settings, the missing screen): the path in a recessed well (mono, as the engine says it: `pathText` or the check's `path_text`, `~` for home; the path whole until neither is there, "…" in the middle when narrow so the folder's own name stays, the cut part a whole number of characters so no blank sits before the name, full path in `title`), `Choose…` (`secondary`; `filled` by prop, and filled by itself while the checked folder is refused; `label` changes its words: `Choose where…`, `Change…`), one line under it from `checkLine`: `StatusMark` + `Hint` (a refusal or warning may wrap to three lines, `Hint wrap`); `disabledWhy` turns the button off and is that line instead (it wraps); `disabled` turns it off with no line (the page already says why, e.g. Setup's banner); no `onchoose` = shown only. Under 300 px of its own width (container query) the button sits under the path so the path keeps the full width and the folder's own name stays whole. Never calls the bridge. |
| `WatchedFolderList`, `ImportCard`, `UnreadableList` | `lib/components/` (+ `importCardModel.ts` for the card's line, `fitPath.ts` for the path layout, controller `watchedFoldersFlow.svelte.ts`) | `gallery-watchedfolders` | The watched folders and the import of the user's own music, shared by Settings → Watched folders and Setup's "Your existing music" (plan library stage 4, W2–W6). The words, marks and tones of all three are the engine's (`watched_folders`: each row's `state_text`, `tone`, `files_text`, `label_text`, `remove_text`; `import_status`: the card's `state_text`, `share`, `tone`, `mark_tone`, `stopping`); the window only lays them out. The list: a mark (✓ readable, ! offline or not found, a spinner while worked on: the sent `tone`, null while it is) · the name over its state line (a row never shows the import's run numbers, only how many of its files wait; the Library says "Always watched") and its path on one line (a folder on another drive reads "Example Drive › Music/Sets": the drive's name whole and first, then what is inside it; whole while it fits, else the folders inside give way whole from the front ("Example Drive › …/Sets"), then the last folder's middle, then "Example Drive › …"; a folder on the Mac reads "~/Music/Old" and its parents give way from the front; measured with the row's font (`fitPathAction`), so no blank sits before the folder's own name, which stays; the full path is the tooltip; two folders with one name get their short path in the × label and the Remove dialog) · the files in the `--w-row-action` slot · × Remove in a 26 px slot (empty for the Library); `grow` in a Panel's `fill`; `onpick` + `picked` (Settings): an import folder with crates is a row to pick, the picked one washed, its state line unchanged; `cap` (rows) keeps a list that is not `grow` to that many rows and a peek, then it scrolls with faded ends (`Surface fade`), so what follows it keeps its minimum (Settings caps at 4 while a folder is picked). The card follows `import_status`, also an import another process runs (the Terminal's `import run`: `job_id` is not the window's own, so the flow reads it again once a second and Stop passes that id): the phase line over a `live` bar with Stop at the head's end ("Stopping" while the engine says `stopping`), or the stopped / done / failed line with its mark; while this window's own import runs, the newest `ImportProgress` event is the line between two reads (`importCardView`); `oncontinue` puts Continue import in the card (Setup), Settings keeps it in the panel foot. The unreadable files: a foldable `warn` list, open up to five rows, each file's name a `MiddleText` (a long name gives way in its middle, so "…EDIT).wav" and "…EDIT)(1).wav" stay apart), "Tried again at the next import." as its last line. Presentational; `WatchedFoldersFlow` alone calls the bridge (Add folder… → check → add, Remove's dialog, Stop, Continue import) and reads the folders again while an import counts. |
| `MiddleText` | `lib/components/MiddleText.svelte` (`fitMiddleAction` in `fitPathAction.ts`, `fitMiddle` in `format.ts`) | `gallery-watchedfolders` (the unreadable list) | A name on one line that gives way in its middle only when its column is narrower, so its end stays readable; measured with the element's font; the full text is the tooltip. For names whose end tells them apart (file names: the unreadable list, Library's File row). `sep` ("›"): the text is a place, a row of folders (Library's Folder and Subfolder cells): whole folders between the first and the last give way first ("Rekordbox Library › … › 2019"), then the first and the last folder by characters with one "…"; the separators in the label grey, every folder in the cell's own colour (gallery `g-middle-sep`). |
| `PathText` | `lib/components/PathText.svelte` (+ `pathBreak.ts`) | `gallery-keyvalue` (KeyValue's File), `gallery-dropzone` | A file or folder path that may take several lines (DropZone's "→ Library/Hard_Bounce/…", the "Is this the same song?" table's place): it breaks only after a "/" (and after a drive's "›"), never inside a folder's or file's name, spaces included; a piece wider than its box breaks inside itself as the last resort. `lead` (an arrow) joins the first piece. The text is the path, so it copies as one, and `data-whole` tells the rendered check (§7) that its pieces are one string. A path on one line never uses it: `fitPathAction` / `MiddleText` / `FolderField`. The base `.path` class no longer sets `word-break`. |
| `CopyCode` | `lib/components/CopyCode.svelte` | `gallery-copycode` | A line to paste into the Terminal with its Copy link (`Button` link); the code wraps in its own column, so Copy stays at the first line's end. Without clipboard access it selects the line and says "Press ⌘C". |
| `SecretField` | `lib/components/SecretField.svelte` | `gallery-secretfield` | An input whose text stays in the element (a password, a Client ID): the page reads it out with `takeSecret` as the call goes out; `oninput` derives only a boolean or a check; `tone` ok / bad; `multiline` for a pasted line. Same box as `TextField`. |
| `SearchField` | `lib/components/SearchField.svelte` | `gallery-fields` | A search or filter field; × or Esc clears ("Clear (Esc)"). `shortcut` shows its key cap while empty: `cmd+f` also binds ⌘F at the window (a page's track search), `cmd+k` is the cap only (the browser column's filter; the key is the shell's handler); `aria-keyshortcuts` says it. `fill`: as wide as its container (the browser column). `input` (bindable): the field, for a caller that focuses it on a request (⌘K, the filter's hand-off into Library's track search). `onkeydown` runs first; a key it handles (`preventDefault`) the field leaves alone (the filter's ↑ ↓ Enter, an Esc that also leaves the field). |
| `SortHeader` | `lib/components/SortHeader.svelte` | `gallery-surface` (`g-surface-columns`) | One column's head of a sortable table: the name as a button of its natural width, ↑ / ↓ on the sorted column, `aria-sort` on its `columnheader` cell; `align="end"` for numbers. Without `onsort` it is a column the table can't sort by (Library's Subfolder and Playlist): the same words in the same place as a label, no button, no hover, no `aria-sort` (gallery: Playlist in `g-surface-columns`). Library. |
| `ProgressBar` | `lib/components/ProgressBar.svelte` | `gallery-progress` | `pace` value / reply / live; `tone`. |
| `PlayButton`, `PlayerIcon` | `lib/components/` | `gallery-player`, `gallery-foot` | The round play/pause of every player (MiniPlayer, the foot, the Now playing row): accent ring, ▶ / ❚❚ drawn as shapes, a spinner while loading, grey ring when off; `size` 30 or 22; `title={null}` drops its own tooltip where a Tip on what holds it names it (the rail's hidden player). `PlayerIcon`: the player's 16 px line glyphs (⏮ ⏭ ⤮ ⌄ ⌃ ×) for `Button icon`. |
| `Foot`, `NowPlayingRow`, `SyncPart` | `lib/shell/` (+ `footModel.ts`) | `gallery-foot` | The frame's foot and the hidden player's sidebar row (rule "the frame is an L" above); `SyncPart` is the sync's long form (alone in the foot) or `short` ("Sync 4 of 6", at the player bar's right end), a link to Sync. Shell parts, placed by `App` and `Sidebar` only. |
| `NavIcon` | `lib/components/NavIcon.svelte` | `gallery-navicon` | A page's icon in the app's navigation (`name`: dashboard · sync · todo · playlists · limits · library · settings; `NAV_ICONS` in the rail's order): drawn on a 14 px grid with a 1.3 px stroke in its row's colour, one family, the same spot in the full sidebar and the rail. Decorative (`aria-hidden`): the row's text or, in the rail, its tooltip and `aria-label` name the page. |
| `ServiceMark` | `lib/components/ServiceMark.svelte` (+ `serviceLogos.ts`) | `gallery-servicemark` | Which service a playlist is read from: the service's own logo in its own colours, 14 px, unchanged (`service`: a `LogoKey`, all five services: spotify · youtube · youtubemusic · soundcloud · qobuz; Qobuz's black tile has a faint edge). `role="img"`, `aria-label` "{Service} playlist" (`label` replaces it), `data-service-mark`. Inside a row that dims as a whole it dims with the row; `dim` only for a mark standing alone. The colour rule's one exception (§2). |
| `LinkGuide` | `lib/components/LinkGuide.svelte` (+ `linkGuideModel.ts`) | `gallery-linkguide` | Where a playlist's link is in each service's app, and what such a link looks like (Setup under the Add card, the empty Playlists panel): a `Surface list` headed "Where to find a playlist's link", one row per service in the user's order: `ServiceMark` · name · where to click ("⋯ › Share › Copy link to playlist") · an example link ("open.spotify.com/playlist/…", muted, body font: a shape to recognise, not code; a cut one has its `Tip`). Columns by the rows' own width (`@container list`): under 400 px name over where (52 px rows), from 400 px name | where, from 560 px the example as a third column. `folded`: only the head as a disclosure with the four logos at its end; a click opens it (`open`, bindable) and the logos give way to the rows. Rows say, they do nothing (no hover). |
| `QualityBar` | `lib/components/QualityBar.svelte` | `gallery-qualitybar` | The quality split with legend; `by_quality={null}` waits (gallery "waiting"). `waiting` (a playlist's songs with no file yet) ends the bar with a dashed segment, outline only (the dashed empty cover's look: waiting to be filled; in `--text-label`, not the cover's `--line-control-hover`, whose 1 px dashes vanish on a 6 px bar, and still under every filled colour), sized by its share of everything the bar spans (`barParts`); the title adds "5 waiting", the legend doesn't list them. `words` gives the title as the engine sends it (the Library strip's `by_quality_text`); without it the bar words its own segments (`barTitle`). Gallery `g-qbar-waiting`. |
| `Hint`, `InfoTip`, `NoteCard` | `lib/components/` | `gallery-explain` | The only three ways to explain; Hint `tone="problem"` for an error beside its control. |
| `Tip` | `lib/components/tip.ts` (action `use:tip`; placement `placeTip` in `infoTipModel.ts`, one-open rule `tipRegistry.ts`, look `.dj-tip` in `base.css`) | `gallery-tip` | The hover tooltip of an icon-only control (the rail's icons) or a row whose name is cut: text only, one line per `\n`, the first in the text colour, the rest muted; `keys` puts the shortcut at the first line's end as a muted cap ("To-do · 5 to look at  ⌘3", as macOS menus print it). `side` `right` (beside the trigger, centred) or `below` (under it at the pointer, above when there's no room); `atPointer` (a tall, thin trigger such as the browser column's edge: beside it at the pointer's height); `cut` (`true` or a selector) shows it only while that text ends in "…". Waits 500 ms (`TIP_DELAY_MS`), then the next one (Tip or InfoTip) opens at once; keyboard focus opens it at once; one open at a time; closes at once on leave, press, scroll, and Escape, which it keeps (one Escape closes one layer). Takes the element's `title` away (never two tooltips); describes the trigger while open. Popover material at the label size, radius `--r-icon`. `show`: open at once and through scrolls (the gallery only), still the one open tip. |
| `KeyValue` | `lib/components/KeyValue.svelte` | `gallery-keyvalue` | A key and its value on one line (To-do and Library details, Settings' Download tools). The key is an uppercase caption (`caps`) by default; `plain` keeps a name's own spelling (`yt-dlp`, `streamrip`: normal case, muted); `keyWidth` (px) sets the key column (default 96) so a list of short names needn't reach in with `:global`. `sub` adds a quiet second line under the value (12 px, muted), in the value's column: something about the value, never a key of its own (Source's "exact Qobuz track"). |
| `ListRow` | `lib/components/ListRow.svelte` | `gallery-listrow` | The row grid of every list; `item` is the row's own payload id (`data-item`; the `{#each}` key when it is one, none for a row without a payload id); `off` dims the lead, not a `data-mark` tick (`data-dim` when passed); the hit area is `data-row-hit`; `selected` is the nav grey (`--nav-on-bg`), with `pick` (a track picked to look at: Library's table, To-do's list) the orange `--row-picked` wash, `--row-picked-hover` under the pointer; a row that becomes `selected` scrolls into view (`block: 'nearest'`: a row already visible does not move; `reveal` replaces `selected` as the trigger, so in a multi-selection only the anchor's row scrolls) and is shown again whenever its scroll container gets shorter (the foot comes up under the page and takes layout space, a window made lower: `reveal.ts`, a `ResizeObserver` on the nearest scrolling ancestor), so it never ends up cut off by the foot; `multi` (a list where several rows can be selected) says the pick as `aria-pressed` instead of `aria-current` (decision log 2026-11-09); `wrap` lets the sub-line wrap instead of ending in "…", for what must be read whole (a destination folder, a reason a file can't move); the row grows by its lines; `wrapName` lets the name take up to two lines too (a batch's rows at 1100, where a long name beside a wrapping reason would otherwise be the cut one). |
| `Tick` | `lib/components/Tick.svelte` | `gallery-listrow` | The checkbox look inside a `ListRow` lead (the row's button is the control, `checked`): orange filled ✓, empty box, `mixed` – for a group control with only some ticked. Marks itself `data-mark`, so an `off` row never dims it. Sync's plan, Playlists' tidy-up. |
| `ListSection` | `lib/components/ListSection.svelte` (+ `stuckEdge.ts`) | `gallery-listsection`, `gallery-listsection-chrome` | A group's head among one list's rows (name, count, hint, `--h-section` 32 px; no dots between them, and a single group's `Surface` head prints the same through `summary` + `hint`): a sibling of the rows, sticky while its rows pass (heading level 3). **A stuck head is the edge:** opaque in its list's own colour as one solid value (`on`: `list` = `--surface-list-solid`, `chrome` = `--sidebar-solid` on the frame's material; a gradient of its own would restart at each head), square, no fade, and a hairline on the edge rows pass only while stuck (`data-stuck`, set by `stuckEdge`; not stuck, the next row's rule is the line under it). `stick`: `top`, or `both` (a short list of sections in a tall column: the last head waits at the foot). On `chrome` the head is a step lower than the column's rows (`--h-section-chrome`, 28 px), on the rows' 8 px inset, name and count in the label grey. `fold` (`{ open, toggle, disabled? }`): the whole head folds its section (one button over it, `aria-expanded`, a Tip "Hide …" / "Show …") and a chevron at its end turns (open points down); `disabled` shows it open and not foldable (a filter opened it); the caller leaves the folded rows out. `children`: the head's own controls before the chevron (the browser's A–Z toggle), which take their own clicks. `action`: the group's own action at the head's end, a `Button variant="link" size="sm"` (To-do's "Upgrade all · 12", "Resume · 3 left"); the hint gives way to it, the action is never cut (gallery `g-selection`, `g-list-section-action`). `stuckEdge` counts a flex parent's row gap, so a head in a column with gaps between its rows isn't taken for stuck. Any scroller holding sections gives its rows the head's height as their scroll margin, so a row scrolled into view stops whole beside a stuck head; a `Surface grow` with sections doesn't fade its top end. One anchored list with sections replaces stacked lists of groups (To-do).
| `ListLine` | `lib/components/ListLine.svelte` | `gallery-listline` | One quiet line among a list's rows where a group's rows would be: the group is empty and says so at a section head's height and inset (`--h-section`), muted, small, cut with "…"; the next `ListSection` follows in place. Library: a playlist's own part empty above `Also in this folder`. A whole empty list is an `EmptyState`, never this. |
| `TrackHead`, `UpgradeCards` | `lib/components/`, `lib/decisions/` | `gallery-trackhead` | A details panel's head (To-do, Library): 64 px cover (`empty`: the dashed empty cover of a song with no file yet, gallery `g-trackhead-empty`), title · "Artist · length · place" · the state line (`wait`, the engine's `wait_mark`, is its badge in place of the quality one on a song with no file: "Waiting" beside "no file yet") · `children`; a long title wraps whole, `action` at the title's end on its first line (To-do's Hide). The upgrade decision (`lib/decisions/UpgradeCards`, mockup todo-decisions): a good-tone Surface card (label, found date as summary), Now/New spectra with each version's quality under them, ComparePlayer, the Edit row; then "In rekordbox" (`UpgradeWaysCard`, the engine's `UpgradeWays`, shared with `UpgradeSelection`: a ChoiceGroup or, without a choice, why Same track isn't possible (first, where it isn't) and what happens; the old file's line and the tip under either). `ComparePlayer` shows the player from the start: the `PlayButton`, a `Segmented` Now \| New and the time, the bar after the first ▶ (To-do's upgrade decision, mockup todo-decisions: A/B reads as A/B before anything plays). **Sources round (I4):** the meta line stays on one line and ends in "…", its whole text in a `Tip`; the state line is `badge` (a snippet) + `word`: the word shows whole beside the badge or not at all (it wraps onto a hidden second line; the badge's `Tip` says it then; `wordHidden`); the title still wraps whole and `action` sits beside the title only. `link` (`TrackLink`) adds a ruled row at the card's foot, edge to edge: the service's `ServiceMark` (from `TrackLink.service`, never the label's words) + `ExternalLink` "Open in {Service} ↗", on a waiting song too; TrackHead is then the one content of a padded card. `children` stay under the lines (a duplicate's reason). Gallery `g-trackhead-link`, `g-trackhead-narrow`, `g-trackhead-waiting`. A re-read of the details that failed is a compact `ProblemCard` (with its "Try again") above the head's card, on both pages. |
| Multi-select (`selectionModel.ts`) | `lib/components/selectionModel.ts` | `gallery-selection` | Several items of one group at once (issue 33 stage B §6.1): a `Selection` is the keys and an anchor; a plain click selects one, ⌘-click toggles within the anchor's scope (another scope starts over), ⇧-click selects the range anchor…key in list order, ⌘A the anchor's scope, Esc back to the anchor, ↑ ↓ move one; `keep` follows a list that changed (keys that left drop out, the anchor goes to the nearest selected key, none left: the caller's fallback). Every selected row is `ListRow selected pick` (one look for one or several; no tick boxes, which would add a column to every row), only the anchor `reveal`s. The page decides which scopes allow several (To-do: Upgrade ready; the Library table: rows with a file, `libraryModel.tableScope`, `.sel` is the same picked wash, `aria-multiselectable` on the grid; ⌘A with nothing selected starts at the first such row). Two or more rows in the Library show `AiffBatchPanel` (`inspectorSubject`; the chrome's `batchSubject` keeps the inspector standing without a `?track=`); the header's `Button secondary sm` "Make AIFF…" / "Resume · k left" opens the view's plan and clears the selection. Pure, no block of its own. |
| `UpgradeSelection` | `lib/decisions/UpgradeSelection.svelte` (+ `UpgradeBatchFlow` in `flows.svelte.ts`) | page shots `todo-upgrade-multi`, `-all`, `-running`, `-stopped`, `-rekordbox-open`, `-done`, `-refused`, `todo-resume-link` | The panel for two or more selected upgrades, one `Panel` in three phases, read as the Playlists moves panel reads: **decide** (the selected tracks in `fill`, each saying how it goes under the picked way and dimmed where it stays, ✕ leaves one out; what Same track does and what stays as a `NoteCard` at the head; "In rekordbox" as `UpgradeWaysCard`; the foot's "Replace n with lossless", Discard (while its question is read it spins and both buttons wait), the undo Hint. All of it is the engine's dry run (`upgrade_preview`, both ways read at once, `PreviewRead`): before the first answer the rows show without words and there are no buttons; a later read (another selection, a finished job, a change on disk) keeps the last answer drawn while the buttons wait; a failed read says why where the undo Hint stands), **running** (a `StatCard` "2 of 5" with the track in work and its `ProgressBar`, the rows marked on a 16 px mark column before the cover: spinner, outlined ✓ passed; Stop), **ended** (the number done in its words, a `NoteCard` when it ended early, the tracks not done with their reasons and those left; Done, or Done · Resume · k left / Try again). The batch is the window's one `UpgradeBatchFlow`, so its progress survives a pick of another row and a page opened while it runs follows it. |
| `MissingSelection` | `lib/decisions/MissingSelection.svelte` (+ `MissingFlow` in `flows.svelte.ts`, `previews.svelte.ts`, `missingModel.ts`) | page shots `todo-missing-selection`, `-dont-want-done`, `-confirm` | The panel for two or more selected missing files (or the group's "Select all"), one `Panel` in two phases, built as `UpgradeSelection`: **decide** (the songs in `fill`, each with the engine's words for what its main action does or why that can't run, dimmed when neither button takes it, ✕ leaves one out; one button per action the engine says can run for any of them, with the `button`, `ids`, `confirm` and `none_text` of `missing_files_preview`: "Download again · n" filled, "Don't want it · n…" danger, which asks first; both wait while the dry run is read), **ended** (the job's `words` as the head, the results it skipped with their reasons, Done). One job per press; no batch, so no Resume and no Stop. The flow is the page's, so the end stays while the list is read again. |
| `BatchCheckCards` + `BatchCheckFoot` | `lib/decisions/` (+ `ChecksFlow` in `flows.svelte.ts`) | page shots `todo-check-batch`, `-kept`, `-undo-confirm`, `-undo-refused`, `-rekordbox-open`, `todo-check-multi`, `todo-check-batch-row` | The rekordbox checks of one Same track batch (its one row in To-do: the first track's cover, "{n} tracks upgraded", "{day} · Same track", the tracks' shared quality badge or MIXED) and of several checks selected, one `Panel` read as the single check card reads: "In rekordbox" (warn) with `NumberedSteps` for the tracks rekordbox has (Auto Relocate for a swap that moved, Reload Tag only for the tracks whose text Discjockey couldn't write, their names under the step; analyse them again; the USB stick), then the tracks as the `fill` list ("Upgraded n today": the new file, "Kept your own … in rekordbox", a file rekordbox doesn't have; "{N} checks selected": each row's own to-do line), each with an undo icon (`Undo this one`) in a fixed slot while it can; the foot "Done, checked in rekordbox" for all, "Undo all n" / "Undo n" (the tracks that can), and one warn `NoteCard` an undo left (rekordbox open: design §8's words; refused tracks: the one track by name or "n not undone", each row its reason in the same yellow, its undo no longer offered). The page keeps the acted-on tracks in the panel until the next pick (`todoModel.heldChecks`), so a batch an undo left with one track still shows why. **Convert and clean-name checks (stage D U3):** `converted` is the "In rekordbox" card with the check's own words as its lead (a batch of converts: the plural words, "Your files are now AIFFs …") and only the USB step (no analyse step: the sound is the same; no Reload Tag: Discjockey wrote the text), then "Converted to AIFF" (the new file, the old one in Superseded/); `renamed` and a file rekordbox doesn't have are an info `NoteCard` with the check's words (nothing is left to do, so not a warning) followed by the card of what changed ("Converted to AIFF", "Given its clean name": the name now, the name before), which never depends on the steps card; the filled button of a check with nothing in rekordbox says "Done"; a batch of converts is one row ("{n} tracks", "{day} · Made AIFF" or "Clean name"), its list "Made AIFF" / "Clean names" / "Changed" with each track's new name and the USB step once; Undo asks and toasts in its own words (the engine's `undo_upgrade_preview.confirm`, read at the press, and the job's `words`; the single card's button is the check's `undo_text`: "Undo the conversion", "Undo the clean name"; with nothing left to undo no question, its `why_text` where a refusal stands) and its tooltip in the kind's (`undoTitle`: "Puts your old files back"). |
| `AiffCard` + `AiffFoot` | `lib/decisions/` (+ `AiffFlow` in `flows.svelte.ts`, `aiffModel.ts`) | page shots `library-aiff-flac`, `-lossy`, `-cdj`, `-rename`, `-blocked`, `-rename-blocked`, `-running`, `-check-converted` | What Convert to AIFF or Give it its clean name would do for one file (issue 33 stage D, plan §6.1), the Library's details and, with its own foot, To-do's CDJ item. The `AiffCard` is the "AIFF" `Surface card`: `KeyValue` rows (key 76 px; Now, Becomes, Name, Space for a Convert, Name alone for a Rename; Name is the old name over `→ new name`: the old one a muted `MiddleText` that gives way in its middle, the new one whole and wrapping; a blocked step (`why_not` set, the engine answers the step it would run) shows the same rows, with no outcome rows and no lossy note, and the Hint says why it waits) and, for a Convert with a rekordbox Discjockey can open, `OutcomeList` (kept, file, and the "Quit rekordbox before you start" step, the batch panel's words, only while it runs). Format and kind words ("24-bit") print through `formatWords` (`lib/format.ts`), whose no-break hyphen (U+2011) keeps a bit depth on one line; the engine's strings stay plain. Its notes are sibling `NoteCard`s, never inside the card: the job's problem and what the CDJs refuse (warn, above), the lossy cost (info, under). It shows only without a decision (an upgrade, a check or a duplicate group win and keep the screen's one filled button) and for a file that is there. `AiffFoot` is the button (`WriteButton`): filled for a lossless file, a CDJ file and a Rename, outlined (`secondary`) for any other lossy file; off with a wrapping `Hint` under it with design §8's refusal words, cut to 90 characters (the loose-text rule), when the card can't run (rekordbox's library can't be opened, Cloud Library Sync, "Every name this file could take is in use, so it keeps its name for now." for no free name) or a Rename meets rekordbox open. A file the CDJs refuse is To-do's CDJ item, so its button stands in for Open in To-do; any other file keeps both. rekordbox's state is `rekordboxStatus()` (the Sync page's source), asked while the card shows and when the window gets focus. |
| `AiffBatchPanel` | `lib/decisions/AiffBatchPanel.svelte` (+ the window's `AiffBatchFlow` `aiffBatch` in `flows.svelte.ts`, `aiffBatchModel.ts`) | `gallery-aiffbatch` (every state, stand-in flows); page shots `library-aiff-selection`, `-selection-lossy`, `-view`, `-view-loading`, `-view-empty`, `-view-space`, `-rekordbox-open`, `-panel-running`, `-panel-stopped`, `-panel-ended`, `todo-cdj-multi`, `-cdj-all` | Make all lossless files AIFF, a selection's Convert (Library or To-do) and the CDJ group's Convert all (issue 33 stage D, plan §6.0.2): one `Panel` in three phases on `UpgradeSelection`'s layout. **Decide:** a head card (the subject, as `TrackHead` is a track's: the title at `--fs-title`, the count line under it; each line has its own height); the decide phase is **one scrolling column** (the panel's body; the plan's list has no scroller of its own, so "Left as they are", the "Files" fold, the note and every space row are reached by scrolling); `fill` is the plan's one list, "What happens": up to 8 files each file with its kind under its name (the sub-line wraps), more than 8 the counts per kind (count column) with the files folded under a `ListSection` "Files"; then "Left as they are" (a selection's songs with their reasons, a view's waiting files counted by reason as "2 files" rows); `after` is the lossy info `NoteCard` and, under it, the "AIFF" card (the format sentence when something converts; Space as `KeyValue` rows, key 76 px as `AiffCard`'s, "Needs {size} on {drive}" over "{free} free", both lines wrapping and neutral whatever the drive: a shortage is said once, by the foot's Hint in the problem tone; `OutcomeList` kept for rekordbox's tracks and file for Superseded/); the foot's one filled button, off with its reason as the `Hint` under it (a short drive in the problem tone, then rekordbox running while it holds some of the files, then another writer), and Cancel as a link. **Loading:** the head's unknown line and the list's rows wait as `Skeleton`s of their own heights, the button shows off with its words without a number. **Empty:** an `EmptyState` in the list, no filled button. **Running / ended:** stage B's form (`StatCard` with the file in work and its `ProgressBar`, the 16 px mark column, Stop; the number made AIFF or the note that already counts, "Left as they are" and "Still to do", Done or Resume · k left / Try again). The page passes `scope`, `origin`, `label`, `known`, `oncancel`, `ondone`, `onact`. |
| Decisions: `UpgradeCards` + `UpgradeFoot`, `CheckCards` + `CheckFoot`, `DuplicateChoice` + `DuplicateFoot` | `lib/decisions/` | `gallery-trackhead` (UpgradeCards); the page shots `todo-upgrade-*`, `todo-after-*`, `todo-duplicates-*`, `library-decision-*` | The decisions a track waits for, one panel wherever its details show (To-do and the Library's details, decision log 2026-10-31): each is its cards (the panel's head) and its foot (the one filled button and what goes with it), reading one flow (`flows.svelte.ts`: `UpgradeFlow`, `DuplicateFlow`), so the same choice does the same thing on both pages. Both pages take which one from the engine: the song's `track().decision` (`views.track_decision`: the check a replace left, a duplicate group one of its files is in, else the upgrade), To-do's item's `check`; never a link to To-do in its place. `AllowDownloads` (`lib/decisions`) stands under whatever a details foot holds: the quiet button of a song with a file on Never download, drawn only when `actions` offers it. |
| `ProblemCard` | `lib/components/ProblemCard.svelte` | `gallery-problemcard` | A problem as a problem-tone Surface card, in the engine's words (`said`: headline, what is left of the message under it, the way on; the card words nothing itself, so a playlist service's login reads "Qobuz isn't connected." with Connect Qobuz → and no detail line because the engine says so; `kind` picks no words, it only marks the card, `data-kind`, for shots and tests). The way on is one button: the engine's link or "Open report", else, for a caller that passes `onretry`, its Retry or "Try again"; a caller whose own control beside the card does the same passes none (`ReadStatus`'s Read playlists, `AddRow`'s Add). `compact` is the one-line form inside another control, row or panel: no box, the headline with the button right after it, the detail as the headline's tooltip (and read by VoiceOver where it stands). `alert` only for a problem the user's own action caused; `hint` (the page's own line under the headline, e.g. Sync's "what is affected" for a missing login). |
| `EmptyState`, `Skeleton` | `lib/components/` | `gallery-emptystate`, `gallery-skeleton` | Empty content; a placeholder of the content's shape. |

Sync's `Why`, `WhyMark` and `KindIcon` (`hub-ui/src/pages/sync/plan/`) are shared with the gallery. If another page
needs one, it moves to `lib/components` first (centrally). `KindIcon` draws one icon per kind of plan action, stroke
1.6 in the text's colour: New a download arrow, Not found last time an arrow round, File gone a page struck through,
Bought files a price tag, Weekly checks a clock. `WhyMark` is a plan row's kind mark: that icon on **every** row at
every width, in a 26 px slot before ⊘ (⊘'s place kept on rows that can't have one), with the yellow "next sync" dot
beside it below 680 px list width; What to do shows the same icons beside the kinds' names, so the panel is its legend
(decision log 2026-11-06).

The gallery's "Other components" (WriteButton, Badge, Cover, fields (CopyCode and SecretField have their own
sections), Banner, Dialog, Ring, Spectrum, player,
DropZone) are shared and in use; §7's table doesn't list them (`Banner` sets `data-banner` on its root, so its status sentence counts as a container for the loose-text rule, and its text wraps inside the frame, never clips). `Ring mark` is a 2 px ring
with nothing inside, round a glyph (the rail's running sync): decorative (the glyph's Tip says it), its arc at the
live pace. A round icon button that isn't a `Button` (`PlayButton`,
the Wrong song dialog's preview, a playable `Cover`) states its size as `min-width`, so the checker reads it as
natural. `Cover` with `onplay` is a track's play button (Library's rows): ▶ over it while hovered or while `hint` (its
row is hovered), ❚❚ while `playing` (on `--cover-scrim`), a click plays or pauses; it stays out of the tab order,
the row's Enter plays. `Cover empty` is the place of a cover with nothing to show yet: a dashed outline in
`--line-control-hover`, no picture, no ▶ (a playlist song with no file, Library's row and details; the dashed
outline is the house shape for a place waiting to be filled, as Favourites' landing row). `Badge more={n}` is a list's
first name with "+n" for the others in the label grey (Library's Playlist cell, muted tone: a name as the user spelled
it, no capitals, in the medium weight with no tracking, quieter than a state badge); in a narrow cell the name gives way with "…", the "+n" never (gallery `g-badge-more`). `Badge tone="quiet"` is a state
with no badge yet, as words in the badge's place: no outline, the muted grey at the small size, not bold, no capitals
(Library's "Waiting" / "Switched off" for a playlist song without a file, row and details; gallery `g-badge-quiet`).
`Badge tip` puts the house Tip on the badge itself (what a word means, every name behind "+n"), `test` its data-test.

**The rendered check's attributes.** Blocks write what the page passed them, for the rendered check (§7): `data-tone`
(Badge, Banner, Hint, NoteCard, NumberedSteps, OutcomeList, ProgressBar, Ring, SecretField, StatusMark, Surface),
`data-dim` (ServiceMark, ListRow `off`), `data-list` (`Surface kind="list"`, OutcomeList), `data-item` (ListRow
`item`), `data-sort-view` (Surface `sortView`). A prop the page did not pass writes nothing: a block's default look is
no tone the page chose (`$derived(toneProp ?? default)` keeps the look). `data-badge` is reserved for a block that shows
a payload's badge value (none yet: TrackHead's badge is the page's own Badge, SourceLadder's rungs are fixed). Pages
never write them; the hand-written ones are listed with their reason in `MARKER_EXCEPTIONS` (`lib/guards.ts`).

---

## 7. The checker (§9)

`hub-ui/scripts/rules.mjs` (rules in `scripts/rules-page.js`) runs in WebKit against the fake-mode dev server it
starts itself, on every shot of every page in `REDESIGNED` (`hub-ui/src/pages/designSystem.ts`), at all three sizes.
Other pages are skipped and counted. The `base` page (the gallery and the shell's frame shots) is no composed screen
at three sizes: it runs the `rendered` rule only, at one size. Every shot has one **render job** (its 1280-wide size,
else its only size) that also runs `rendered` and the reads check; the other sizes run the design rules only. `npm run verify` runs it (after `--self-test` against `scripts/rules-fixtures/`:
`good*.html` pass every rule, `bad-<rule>[--<case>].html` break exactly that rule; `<html data-viewport="WxH">` sets
a fixture's window).

```
cd hub-ui && npm run rules                                   # every redesigned page
npm run rules -- --page todo --force                         # one page while you build it (not yet in REDESIGNED)
npm run rules -- --page sync --only sync-many,sync-end       # only the named shots
npm run rules -- --rendered-only --page todo                 # only the rendered rule (one size per shot, any page)
```

| Rule name | Fails when |
|---|---|
| `overflow` | the document or any scroll container scrolls sideways |
| `max-width` | a frame's content is wider than the token its `data-max` names (`--content-max` / `--content-max-wide`), or the panel wider than `--panel-w` (`--panel-w-narrow` below `--panel-narrow-below`, 1240 px) |
| `frame` | the shot doesn't have exactly one `[data-frame]`, or has more than one `[data-page-header]` |
| `button` | a button is wider than its natural size (allowed: a `wide` button in a panel foot, and the hit areas that fill by design: segments, switch rows, menu items, `[data-row-hit]`, StepStrip's `[data-step-hit]`; a button in a list's head or a row's trailing cell is checked) |
| `primary` | more than one visible `[data-primary]` per screen, or per dialog |
| `clipped` | at 1100 × 700: a control outside the window and not in a scroller, or a `Panel` foot not fully visible |
| `loose-text` | more than 90 characters of text outside `[data-surface]`, `[data-note]`, `[data-banner]` (the shell's `Banner`: a toned status block whose sentence carries engine data of varying length), `[data-infotip]` or a dialog (blocks set these markers; `lib/guards.test.ts` fails a page that writes one, or any other checker marker, by hand) |
| `font-size` | a text size not in `--type-scale` |
| `colour` | a text, background or border colour that isn't a token value (transparent is fine) |
| `read-status` | a `[data-read-status]` outside `[data-page-header]` |
| `chrome-edge` | with the sidebar showing: the page frame's left edge is not `--sidebar-w` (the chrome's whole width, which the foot's line follows) |
| `error` | the page logged an error while the shot loaded |
| `rendered` | a string the shot shows traces to neither the source nor the payload the page was given; a `data-tone`, `data-badge` or `data-dim` is neither written as that literal by the site that decided it nor a value of the payload; or a `[data-list]`'s order is no payload array's order. Only findings not in `rendered-allow.json` fail |
| `mounted` | a full run (no `--page`, no `--only`) where a component under `src/pages` or `src/lib` (not `lib/dev`) is mounted by no shot outside the gallery, unless `mount-plugin.mjs` lists it in `GALLERY_ONLY` or `TO_DELETE` with why |
| `reads` | on a shot's render job, the bridge reads its call log recorded differ from the `reads` its `shots.json` entry declares (a `view` entry declares none). Every run checks it |

Anything marked `data-dev` (the fake toolbar) is ignored. The gallery is marked `data-catalogue` (only
`lib/dev/Gallery.svelte` may write it, `lib/guards.test.ts`): it lays many screens' parts side by side with their
documentation, so only the block rules check it (`overflow`, `max-width`, `button`, `font-size`, `colour`, `error`,
and `primary` per dialog); the screen rules (`frame`, `primary` per screen, `clipped`, `loose-text`, `chrome-edge`)
judge a composed screen and skip what is inside it. A toast is a card of its own and marks itself `data-note`.

**Reading a `FAIL` line** (an illustrative line in the real format):
```
FAIL todo-big@1100 loose-text: todo-list: 112 characters: "This track now plays the right song in r…"
     └ shot @ width └ rule      └ where     └ detail
```
- *where* is the nearest `data-test` above the element (or its tag name). Search for it in the page's `.svelte`.
- The run ends with `N redesigned pages · M skipped · T shots checked, F with problems` and exits 1 on any failure (2 on a usage or checker error: an unknown argument, a refused combination, an unreadable baseline).

**The `rendered` rule** (`scripts/logic/trace.mjs`, `attr-site.mjs`, `fixed-text.mjs`) asks of every string a shot shows:
did the engine or the markup write it, or did the window make it up? A string passes when it is a literal of the source,
a scalar of the payload in the scope of its row (the fake's recorded answers and events), a text the window's own
formatters print for such scalars, or fits a markup pattern whose holes are such values. A tone, badge or dim is judged
at the **site that decided it** (Svelte's dev metadata names it per element): written as that literal there
(`<Badge tone="muted">`, a block's own `<StatusMark tone="warn" />`) it passes at no cost; written as an expression
(`ok ? 'good' : 'problem'`) it passes only when the payload holds that word in scope, so a tone the window chose is a
finding; a static site that says another value than the DOM shows is a **site mismatch**. A `dim` written as an
expression (`ListRow off={!on}`) is nearly always a payload value (`true`/`false`) and passes: whether such an
expression computes is a source fact the logic check's `derive` judges. A list passes when some payload array holds its
rows in that order. A tooltip (`title`) also passes when it repeats a whole list of parts the payload holds, joined by
" · " as drawn, alone or after a heading that is itself a literal or a value: the page header's tooltip (§5a) says what a
narrow header drops. The same words as visible text do not pass.

`rendered-allow.json` (in `hub-ui/`) is the per-page baseline of today's debt, **generated**: never edit it by hand
and never add a line to make a run green. It only shrinks against `main` (the ratchet in `npm run check` fails a new
entry). A run lists only findings not in it, and fails on a **stale** entry (one no render job of a whole-page run
saw): `npm run rules -- --rendered-only --page <page> --write-rendered-baseline` rewrites that page's part from what a
run finds and refuses to write while a shot did not open, a site mismatch or a checker miss stands. To fix a finding,
send the word or number from the engine, or write it as a literal or a pattern in the markup. A site mismatch or a
checker miss (`no data-<name> at <file>:<line>:<col> in the source`) is a bug in a block or the checker, never debt.
The run ends with a line `rendered: N shots traced · F new · S stale · attrs A by their site, B by the payload · T s
in the pass, M ms per shot`.

**The `mounted` rule** (`scripts/logic/mount-plugin.mjs`) asks whether the checker ever looks at a component. In fake
mode only (`npm run dev`, the checker's own server; the build and vitest never see it) a Vite plugin makes every
component under `src/pages` and `src/lib` (not `lib/dev`) add its path to `window.__mounted` when it mounts; nothing
reaches the DOM. `rules.mjs` reads that set on each shot's render job, so `npm run verify` and `--rendered-only` judge
the same jobs, and a gallery shot (`[data-catalogue]`) never counts for a screen. A full run ends with `FAIL mounted:
<path>` for a component no screen shot mounted, and the line `mounted: S of N components in a screen shot · G gallery
only · D to delete · U unmounted`. The fix is a shot that reaches it (a `shots.json` entry, with a `width` when only
another size shows it); never list a screen component as gallery-only. Two lists in the plugin name the exceptions, each
entry with its why: `GALLERY_ONLY` for a block no screen imports that the gallery shows on purpose (the gallery must
still mount it), `TO_DELETE` for a component a later group deletes (both lists are empty now). An entry a screen shot mounts, or whose file is
gone, fails too: drop it.

**The `reads` rule** (`scripts/logic/reads.mjs`) asks what the bridge did for a shot. Every entry of a `shots.json`
declares exactly one of `"reads": ["job_status", "sidebar", …]` or `"view": "<ViewReason>"` (`VIEW_REASONS` in
`src/lib/view.ts`). A shot's reads are the distinct bridge read methods its render job called, read from the fake's call
log as the first thing after the shot opened: the contract's methods without `WRITE_METHODS` and `WINDOW_ONLY_METHODS`
(`src/lib/bridge/contract.ts`), each once, sorted; the shell's own reads (`sidebar`, `job_status`, …) are in, so a read
that appears or vanishes changes the list. Never write `reads` by hand: `node scripts/shots-reads.mjs --page P [--only
a,b]` records them and edits only that key of the page's `shots.json` (it writes nothing for a page while a shot did not
open, and lists a shot that read nothing). `view` is by hand and only for a shot that reads nothing (none does today: the
gallery's routes mount inside the shell). Two checks hold it: `rules.mjs` on every run, which prints `FAIL <shot>@<w>
reads: declared […] recorded […]` (or `reads: no call log`) and ends its `reads` line `reads: N shots checked · D declared
≠ recorded` (above the `rendered` line), and a vitest in `npm run check` (`scripts/logic/shots-declared.test.mjs`), which
fails an entry with neither key, both, an unknown, write or window-only method, an unsorted or repeated list, or a `view`
outside the closed set, so a new shot without a declaration fails before `verify`.

Fix the page, never the checker. If a rule seems wrong for a real case, stop and report it (§12 safeguard 2).

---

## 8. Reference page: Sync (§8)

Sync is built on the system in every state. When unsure how something should look, find the nearest Sync state.

| State | Frame | Shots (`hub-ui/screenshots/`) |
|---|---|---|
| Before the start | `ListPanelFrame` (`pages/sync/BeforeStart.svelte`, `plan/KindStrip.svelte`, `plan/RunPanel.svelte`), the browser column's switches | `sync-before`, `sync-many`, `sync-many-all-off`, `sync-weekly-only-off`, `sync-scope`, `sync-long-plan-all`, `sync-limit-reached`, `sync-no-qobuz`, `sync-qobuz-backup` |
| Reading Spotify, offline, console | same | `sync-reading`, `sync-rereading`, `sync-before-offline`, `sync-before-login-expired`, `sync-before-console` |
| Up to date | same (`plan/UpToDate.svelte`, `plan/UpToDatePanel.svelte`) | `sync-before-up-to-date`, `sync-before-up-to-date-wait` (`sync-last-wait` on the waiting StatCard), `sync-before-up-to-date-console` |
| Auto-upgrade before the start | same (`BeforeStart.svelte`'s `startNote`, in `RunPanel`'s foot under Start sync) | `sync-before-auto-rekordbox-open`, `sync-before-auto-ready` |
| Running, pause, stopping | `ColumnFrame` (`LiveView.svelte`) | `sync-downloading`, `sync-pause`, `sync-break`, `sync-stopping`, `sync-stop-refused`, `sync-auto-running` |
| A sync the Terminal runs | the same `LiveView.svelte` and `EndScreen.svelte`, their sync passed in (`liveSource.ts`: the followed `RunState`, Stop safely for that job, the header's "In the Terminal"); a Terminal tidy-up keeps the plan with its note | `sync-terminal-reading`, `sync-terminal-running`, `sync-terminal-ended`, `sync-terminal-tidy` |
| End, failed, crashed | `ColumnFrame` (`EndScreen.svelte`) | `sync-end`, `sync-end-stopped`, `sync-end-auto`, `sync-end-auto-waiting`, `sync-failed-login-expired`, `sync-crashed` |

Each shot exists at `@1100`, `@1280` and `@2560`. Worth copying:
- The left: the browser column, each playlist's switch in its count's place (issue 36).
- The top of the plan: `KindStrip` (`ShareStrip` + `ShareBar`): the tracks to sync, the share of each kind, a row per
  kind with its icon in the kind's colour; a weekly check switched off keeps its row, dimmed, "off".
- The panel: count and run time `StatCard`s, the day card (`DayBar`, amount `Segmented`, one line with a link), then
  Weekly checks (missing songs, lossy files) as a `ToggleGroup` in `after`, Start sync (`filled`, `wide`) in `foot`;
  no `fill`, the spare height sits above the foot.
- The plan: one `Surface list` per playlist (`foldable`, `sticky`, `bulk`), rows on `ListRow`, every row's kind icon
  (`WhyMark`), the why column in words only where a section can fill it.
- Both weekly checks' switches are always there while there is a plan (`weeklyItems`): the scope is remembered, so a
  switch never goes because its kind is the only one or has no rows today (`sync-weekly-only`, `sync-weekly-only-off`).
- The end screen: three `StatCard`s (added across with the quality bar, then moved · need you), the rest as
  `Surface list`s; Done is the one filled button.

---

## 9. Improve what you touch, converge on decisions (§12)

**The existing look is evidence, not law.** No page, block or header is "how it is" just because it exists. Every
agent that designs, builds or reviews UI writes a critique of what its task touches before building (the reviewer
again on the result), with the `apple-design` and `emil-design-eng` skills loaded, at all three sizes:

- **Edges and alignment:** does every line of content start and end on purpose? Which edges are hard (search field,
  buttons, row ends), and does everything that should meet them meet them?
- **Grouping:** do related things read as one object, unrelated ones as separate?
- **Space:** is empty space chosen, or left over? What happens to it at 1100 and at 2560?
- **Hierarchy:** what does the eye land on first, and is that the most important thing?
- **Consistency:** does the same element look, sit and behave the same on every other page?
- **Intent:** was this element designed, or carried over? Minimal is good only when it's a choice that serves the
  content. If it's just what was left, design it.

Every flaw you can fix inside this design system, you must fix. Flaws you can't (system level, or outside your task)
go in your report. A critique that finds nothing lists what it checked. A flaw visible in the task's screenshots that
nobody flagged is a review miss, not a matter of taste.

**Consistency is absolute.** One element has one place, one look and one behaviour on every page. A shared element
(the page header, Spotify status with Read Spotify, the start button, filters) is placed by its block, never by the
page.

**Edges on purpose.** A line of content either spans its column or is one contained object (a `Segmented`, a
`Surface`). A loose row of separate items stopping short of a hard edge is a flaw. Spreading the gaps to fill the
width is not a fix.

**Safeguards against drift:**
1. **A reason, not a taste.** Every change names its reason: a skill rule, a spec section, or a measured problem
   (contrast, alignment, hit size, consistency, clipping). "Looks better to me" doesn't count.
2. **System changes are made once, centrally.** Tokens, frames, blocks, the header and shared elements change in the
   block, never as a page-local variant. A page agent who finds a system flaw reports it; the main agent applies it
   to the block, or rules against it with a reason.
3. **Decisions are recorded and stick.** Every system-level change goes into the decision log below, with its reason.
   It is reopened only for a reason the record didn't weigh (new evidence, a new requirement), never by restating a
   preference. A thing changed back a second time goes to the user.
4. **Taste goes to the user.** The user decides a new look, what a colour means, and the layout direction of a whole
   page type. Agents decide everything else and record it.
5. **Scope.** An agent fixes what its task touches. Flaws elsewhere go into its report and then `docs/issues.md`, so
   parallel agents never edit each other's ground.
6. **Done is finite.** A task is done when every flaw its critique found is fixed or recorded. Nothing is polished
   past that, and nothing is reopened without a reason under rule 3.

---

## 10. Decision log

Phase 1's decisions, with their reasons, are in spec §11 (`docs/2026-10-20-hub-design-system-design.md`). Search it
before reopening anything. New system-level decisions from phase 2 on go here, newest on top, one entry each:
**what changed** (block or token), **why** (the reason under safeguard 1), **where it was seen** (shot or page).

- **2027-01-02 · A drop zone that takes no file says only why (issue 39 phase 6).** What: `DropZone` gains `blocked`
  (the engine's reason): it shows that alone, in readable ink inside the quiet dashed line of a blocked control
  (`--ctl-line`), carries `aria-disabled`, and a drag doesn't light it; a drop is answered with a problem toast of the
  same words. Why: "Drag the file here" and the name the file would get promise what the engine refuses, and a drop
  that changes nothing on screen reads as a dead window. Seen: shot `todo-drop-away`, gallery `gallery-dropzone`.

- **2026-12-08 · A rule in a menu, a confirm with a list and a note (issue 51 G2).** What: `ContextMenu` items gain
  `separator` (a hairline above the item, the menu's own `--popover-line`) and `disabled` (dimmed at `--dim-locked`,
  skipped by the keys); `confirm()` gains `items` (a capped, scrolling list of name and place under the body) and
  `note` (a warn `NoteCard` above the buttons). Why: a destructive item belongs apart from the everyday ones (Apple's
  menus group by kind with a rule, and Move to Trash sits in its own block), so a slip of the pointer from Open in
  to-do never lands on it; its words stay in the text colour as macOS's do, the red belongs to the confirm that
  follows. A question about several files names them, or the person confirms blind; a fixed cap keeps the dialog's
  buttons in view however many there are. The rekordbox warning is the last thing read before deciding, so it sits
  right above the buttons. An item whose job runs stays where it was, dimmed (off keeps its place, as every control's
  off state), instead of leaving the menu. Seen: shots `base-gallery-contextmenu`, `-busy`,
  `base-gallery-confirm-list`, `library-menu-missing`, `-here`, `-not-found`, `library-trash-confirm`, `-not-checked`,
  `-twelve`.
- **2026-11-14 · To-do's CDJ group and the Convert checks (issue 33 stage D, U3).** What: no new block. `MULTI_GROUPS`
  gains `cdj`; the group's head is "Convert all · n" / "Resume · k left" as Upgrade ready's; one item hosts `AiffCard` +
  `AiffFoot` in `Details` (its own `AiffFlow`, origin `todo`; Hide stays at the title's end, now also for this group:
  a lossless file the user wants no to-do for); two or more, or the whole group, host `AiffBatchPanel` (scope `tracks`
  / `cdj`, names through the page's own `known`), pinned with its progress until the next pick like stage B's batch.
  `CheckCards` / `BatchCheckCards` gain the `converted` and `renamed` forms (block row above). Why: one batch panel and
  one AIFF card for every place that converts, one head action for every group that acts on all its rows; a check with
  nothing left to do is an info note, not a yellow warning. Also: the page header counts "n files won't play well on
  CDJs" (those files are no part of "not lossless yet", so without it a list of only CDJ files said "Nothing to do");
  the strip's label stays the short "CDJs" (as "Weak", "Upgrades"; the section head has the whole name). Seen: shots
  `todo-cdj`, `-cdj-item`, `-cdj-multi`, `-cdj-all`, `-cdj-resume`, `todo-check-converted`, `-converted-no-rekordbox`,
  `-renamed`, `-convert-batch`.
- **2026-11-14 · The AIFF batch panel (issue 33 stage D, U2a).** What: new decision component `AiffBatchPanel` with the
  window's `AiffBatchFlow` (block row above), built only from existing blocks (`Panel`, `Surface`, `ListRow`,
  `ListSection`, `KeyValue`, `OutcomeList`, `NoteCard`, `StatCard`, `ProgressBar`, `Skeleton`, `EmptyState`, `Hint`,
  `WriteButton`). Choices: (1) **files or kinds**: up to 8 files the files are the list, each with its kind under its
  name, since a count of 1 beside "FLAC → AIFF" says less than the file's own name and the user picked them by name;
  more than 8 the counts per kind lead and the files fold under "Files" (closed), so the plan reads at a glance and the
  names are one press away; (2) **space at 320 px**: in the "AIFF" card as `KeyValue` rows with `AiffCard`'s 76 px key,
  plan §3's "Needs {size} on {drive} · {free} free" cut at its "·" into the line and a quiet second line (the whole
  sentence doesn't share a line with the key at 280 px); a drive under /Volumes by its own name, the Mac's disk "this
  Mac"; a short drive's two lines in the problem tone; (3) **loading keeps the head's height**: the head card's lines
  have fixed line heights and a line not known yet holds a `Skeleton` inside it; the list waits as three Skeleton rows;
  the filled button stands off with its words without a number, so the foot doesn't grow when the plan comes; (4) **the
  ended phase after a stop or rekordbox opening** reads as stage B's: the note that counts ("Stopped after 2 of 5.",
  design §8's rekordbox words) replaces the number, then "Left as they are" (skipped, with reasons) and **"Still to
  do"** for the files not reached (stage B's "{k} left" beside "Left as they are" read as the same thing), Done beside
  Resume · k left; (5) **rekordbox open while deciding** is the disabled button's `Hint` "Quit rekordbox before you
  start", not plan §3's warn `NoteCard` plus a step row: a state said once, at the control it turns off (the one-track
  card keeps its step row because its button stays on); (6) a plan of clean names only says "Give {k} files their clean
  names" (a clean AIFF can't be "made AIFF"); (7) the format sentence, the space and the outcome rows are one "AIFF"
  card, the one-track card's label, instead of three loose groups; (8) the decide phase's head card gives way to the
  `StatCard` while the batch runs and at its end, as stage B's panel; (9) a `batch_resume` this flow starts is claimed,
  so To-do's `UpgradeBatchFlow` never follows it as an upgrade. Shots: `gallery-aiffbatch`; the page shots come with
  U2b and U3.

- **2026-11-13 · The AIFF card in the Library's details (issue 33 stage D, U1).** What: new decision component `AiffCard`
  + `AiffFoot` with `AiffFlow` (block row above), built only from existing blocks (`Surface`, `KeyValue`, `MiddleText`,
  `OutcomeList`, `NoteCard`, `Hint`, `WriteButton`). Choices: (1) the old and the new name stand on two lines always, the
  old one quiet, an arrow before the new one: file names don't share a 320 px line, and the same shape at every width
  reads without a measuring rule; (2) the notes are sibling `NoteCard`s of the card (a note inside a card is a container
  in a container); (3) design §8's refusal sentences are the foot's `Hint`, without "Nothing was changed." (the button
  never tried) and cut to the 90 characters the loose-text rule allows outside a card (the reason first, then that the
  rekordbox track can't follow); (4) one filled button: an upgrade, a check or a duplicate group hides the card, and the
  CDJ file's button replaces Open in To-do (its to-do item is the CDJ item). Shots: the `library-aiff-*` entries.

- **2026-11-09 · The batch check card, look and words (issue 33 stage B, shots round S2, fix F4).** What: with its
  steps card the batch panel is one scroll region (card, then the list at its own height, the body's end faded above the
  foot), so no row is a sliver cut by the foot; with no card (several checks selected) the list is still `fill`. Rows:
  `ListRow wrapName`, the file name through `MiddleText` (the extension stays), the Reload Tag step's names and its
  "don't select all" clause in the text colour (grey is only for what a step may skip: the beatgrid note). What an
  undo left is one warn `NoteCard` at the panel's full width in the foot of both check cards (the batch's and the
  single's), the colour of a row's reason; one track not undone is named ("Bounce Brigade not undone"), several are
  counted; only a failure is `problem`. Toast "{n} upgrades undone. Old files are back." (it wrapped to an orphan at
  340 px; plan §3 doesn't list it). The batch row keeps the tracks' quality chip, not plan §6.4's muted "{n}" (the
  name says n; the column is quality on every row; decided by the orchestrator, S2 #10). Counts: a word that says
  "tracks" counts tracks; the bare numbers (strip, sidebar) count list items, where a batch is one (engine `chips`,
  contract). F5: the To-do header is the one place words count tracks from items, so it has its own number
  (`Todo.check_tracks`: tracks with an open check, a batch counts its size) and no longer reads `chips.all`:
  "{n} tracks are not lossless yet" is the sum of the groups below lossless (Upgrade ready, Not found, Weak, Good lossy,
  Fake lossless, Other; the engine parks an upgrade only for a lossy file), never "all minus the rest" (`all` counts a
  track once however many groups hold it, and it held the lossless checks), and a third part "{n} tracks to check in
  rekordbox" (the group head's words) follows the questions. A batch's files carry the user's own
  names in the folder the row and the card name. Why: each finding of S2 read as unfinished, cut or two-toned. Seen:
  `todo-check-batch`, `-kept`, `-undo-refused`, `-rekordbox-open`, `todo-check-multi`, `todo-check-repointed`.

- **2026-11-09 · Upgrade panels, look and words (issue 33 stage B, shots round S1, fix F3).** What: `ListRow wrapName`
  (name up to two lines); the single check card's steps follow `reload_tag` (Reload Tag only where Discjockey did not
  write rekordbox's text itself; the row line, the muted "Shows as missing? Auto Relocate finds it by its name, cues and
  all." and the toast "Replaced." change with it; intended, plan §3/§5.11); the selection panel's head says the
  before-line once as an info `NoteCard` (the choice's rows no longer repeat it); a list title that carries its count
  ("2 left", "3 not upgraded") has no count chip; a note that counts ("Stopped after 2 of 4.") replaces the number card;
  the running number reads "{done} of {total} done" over "Upgrading · {Artist – Title}"; waiting rows show the dashed
  ring while running too; "Upgrade all · n" shows from n = 2; the no-rekordbox card is "The new file", not "In
  rekordbox"; a reason Same track can't run is body text with its next step. Why: each fixes a screen that said one
  fact twice, said it in the faintest colour, or was cut where the user needed the words. Seen: `todo-upgrade-all`,
  `-multi`, `-running`, `-stopped`, `-done`, `-refused`, `-unreadable`, `-no-rekordbox`, `-resume-link`,
  `-mp3-same`, `todo-upgrade-replaced-filtered`.

- **2026-11-09 · A lone setting's name wraps; the sync's Auto-upgrade in Settings, Setup and To-do (issue 33 stage C
  U1).** What: `ToggleRow` with a `sub` lets its name wrap, balanced (`.name.wraps`); a name in a list of many rows
  still ends in "…". Settings gets the row `upgrades` ("Upgrades", the sidebar-style glyph ↑, the one To-do's Upgrade
  ready badge uses) in "This Mac" after Watched folders: line "Automatic at the end of each sync" (good) or "Off:
  upgrades wait for you in To-do" (neutral: the user's choice, never a problem, never `firstAttention`); its panel is
  one labelled list `Surface` with the switch (saves at once, shows the pending value) and an ⓘ in the card's head.
  Setup's Downloads step gets a list `Surface` "Upgrades" with the same switch under the account cards (never the
  filled button). To-do's upgrade panel says what the sync's phase left on a parked upgrade: the refusal as a warn
  `NoteCard` at the top of the cards (at the end of the body it sat under the foot's fade), the waiting sentence as a
  `Hint` under the actions; one of the two, as the row's line (waiting first). The sync's batch row reads "{day} ·
  Upgraded during your sync" and its foot's undo "Undo all from this sync" (else "Undo {n}"). Why: no new block; each
  state says the one thing the user needs where they look. Seen: `settings-upgrades-on`, `-off`, `-toggled`,
  `setup-downloads-auto`, `todo-auto-waits`, `-waits-panel`, `-refused`, `-refused-panel`, `-refused-choice`,
  `todo-auto-batch`.

- **2026-11-09 · The sync's Auto-upgrade on the Sync page (issue 33 stage C U2).** What: before the start, with the
  switch on, an upgrade ready and rekordbox running (read on page open and on window focus), the note under Start sync
  is a warn `NoteCard`, not a `Hint` (the sentence is 96 characters and runs three lines in the 360 px panel, a `Hint`
  is one cut line; `Hint` has no warn tone), after the console-running and nothing-today hints (`startNote`, one slot).
  While the sync's last phase runs, the progress card says its own count in place of "Track x of y" ("3 of 8 upgraded" since the stage review; first "3 of 8 done"
  over "Upgrading · Artist - Title", the bar in the accent because the live card that carried the accent is not
  there; the time left goes, it counted downloads) and the live card is not shown (`cardState` `upgrading`); Stop safely
  stays in the foot. The end screen takes the run's one-line account as the first note after the stop line and one list
  `Surface` after the new-file lists: "Upgraded" (cover, name, the engine's note, the quality badge) and a `ListSection`
  "Still waiting" (the reason as the second line, Fix → to To-do, no badge: it is no file of this sync); an empty part
  is left out (a run with everything waiting has only "Still waiting"), a run whose switch was off shows neither
  (since the stage review the list has a third part and other words: see the 2026-11-12 entry above). Why: no
  new block; each state says the one thing the user needs where they look. Seen: `sync-before-auto-rekordbox-open`,
  `sync-before-auto-ready`, `sync-auto-running`, `sync-end-auto`, `sync-end-auto-waiting`, `sync-end` (the normal run
  now upgrades one track at its end).

- **2026-11-12 · Stage C review, UI round (issue 33 stage C FB).** What: (1) `ToggleRow` with a `sub` and no count drops
  its count column and breaks the sub with `text-wrap: pretty`: the text takes the panel's width (a lone setting
  wrapped 44 px early, and `balance` narrowed every line to the shortest that fits); every other page using the row
  (Settings' Upgrades and YouTube Music, Playlists' rename, Setup's Upgrades, the gallery) gets the wider text, rows
  with a count are as they were. (2) The sync's end screen splits the Auto-upgrade list by each track's state in the
  run's block, as the summary line counts them: "Upgraded" (second line: the engine's note only when it holds kept
  edits or "not in rekordbox", else how it went, "Now an AIFF file; rekordbox follows it" / "Same AIFF, lossless
  audio"), "Still waiting" (a short second line, "Waits for rekordbox to be closed" or "Waits for your next sync", and
  Review → to the track) and "Couldn't go in" (To-do's short reason as the second line, the full sentence as the row's
  tooltip, and Fix →): one sentence never cut by "…". (3) The Sync page's Start: with Auto-upgrade on and an upgrade
  ready, rekordbox open is a warn `NoteCard` ABOVE Start (the foot grows upward, so a note under the button moved it when
  rekordbox quit; a one-line spacer under Start keeps its place) and rekordbox closed a one-line `Hint` under it ("13
  upgrades go in at the end; cues stay.", 40 characters: the console's sentence, and even 51 characters, were cut at
  the 280 px of text the panel has at 1100). (4) The phase's progress says "3 of 8 upgraded" (run card and foot bar), because "3 of 8 done" read
  against the downloads' lists. (5) Setup shows the Upgrades card once Qobuz is decided, before Continue. (6) Settings'
  Upgrades glyph ↑ is set heavy (bold, a size up) to weigh what its group's boxy glyphs weigh. (7) To-do's refused
  row reads "{Reason} · not upgraded at your sync", the reason first, so the cut end loses nothing. Why: each state says
  its one thing where the user looks, and nothing is cut that the user has to read. Seen: `sync-end-auto`,
  `sync-end-auto-waiting`, `sync-before-auto-ready`, `sync-before-auto-rekordbox-open`, `sync-auto-running`,
  `setup-downloads`, `-qobuz-only`, `-auto`, `settings-upgrades-on`, `todo-auto-refused`.

- **2026-11-09 · A row of a multi-select list is a toggle, not "current" (issue 33 stage B review F2b).** What:
  `ListRow multi` says the pick as `aria-pressed` on the row's button; `aria-current` stays for single-select lists
  (and for To-do's groups that allow one pick only). Why: `aria-current` on every selected row announced several
  "current" rows; `aria-selected` and `aria-multiselectable` are valid only on listbox, grid and tree, and those roles
  can't own the section heads' buttons ("Upgrade all", "Resume") that sit among To-do's rows, so a toggle is the valid
  way to say "this row is in the selection". Also: the batch cards' foot says "Undo all {n}" only when every track can
  be undone, else "Undo {n}" over the muted "{k} can't be undone"; the selection panel's title counts list items
  ("{N} checks selected") over their tracks ("{n} tracks"). Seen: `todo-check-multi`, `todo-check-batch`.

- **2026-11-08 · The batch check card and several checks selected (issue 33 stage B U2).** What: `lib/decisions/
  BatchCheckCards` + `BatchCheckFoot` with `ChecksFlow`; To-do's checks join the multi-select (`MULTI_GROUPS`); the
  single check card learns `repointed` and drops Reload Tag where Discjockey wrote rekordbox's text (`reload_tag`
  false). No block changed: the card is `Surface` + `NumberedSteps` + `ListRow`s in a `Panel`, as UpgradeSelection.
  Why: a batch of 12 is one to-do with one Done (the user's rule: one track, a selection or all), and its rekordbox
  steps are said once for all its tracks. Against the plan's direction: the batch row's trailing badge is the tracks'
  quality (LOSSLESS) instead of a muted "{n}", because the name already says n and the column is quality on every row;
  the tracks are the panel's `fill` list (the one list of unknown length) rather than rows in a head card; the steps
  read Reload Tag → analyse → USB stick, the single card's order; a refused undo's reason sits in its track's row and
  the foot says only how many (a Hint is one line, the reasons differ per track), and its undo isn't offered again
  until the next pick (it would only be refused again); "Undo all" runs `undo_upgrade` over the card's own tracks
  rather than `batch_undo` (which would also try tracks already marked Done one by one and list them as refused);
  the panel keeps the tracks it acted on until the next pick, so a batch an undo left with one track still says why.
  "Kept your own …" and "not in your rekordbox collection" are each row's quiet lines; the latter shortened from §8's
  sentence to fit a 320 px row (same meaning). Seen: `todo-check-batch`, `todo-check-batch-kept`,
  `todo-check-batch-undo-refused`, `todo-check-batch-rekordbox-open`, `todo-check-multi`, `todo-check-repointed`.

- **2026-11-08 · Multi-select in lists, a group head's action, the selection panel (issue 33 stage B U1).** What:
  `selectionModel` (pure) for several items of one group, `ListRow reveal`, `ListSection` / `Surface` `action`, and
  `lib/decisions/UpgradeSelection` with the window's `UpgradeBatchFlow`. Why: every upgrade action now runs on one
  track, a selection or the whole group (the user's rule); the selection is said by the picked wash alone (tick boxes
  would add a column to every To-do row and the wash already means "picked"), and only the anchor scrolls, or ⌘A
  would scroll the list to its last row. Against the plan's direction: the selected tracks are the panel's `fill` (the
  one list of unknown length, scrolling in place with a peek) instead of rows in the head card after 6, the Panel's
  own rule for such a list; the before-line ("{n} … keep their cues", "{m} need your choice and stay", "{k} wait for
  something else") is Same track's outcome rows instead of the head card's summary, which is one line cut with "…" at
  320 px and stood apart from the choice it describes; the running and ended phases take the moves panel's form (the
  number over its bar, the rows with a mark before the cover), so two batches of the app read alike; the ended phase
  shows no "0 upgraded" over a note that already says nothing ran; the head shows Resume instead of Upgrade all while
  a batch waits, and neither while the panel's own Resume says it (one action per intent). The foot is in the same
  component (no second page shows it yet). Seen: `todo-upgrade-multi`, `todo-upgrade-all`, `todo-upgrade-running`,
  `todo-upgrade-stopped`, `todo-upgrade-done`, `todo-resume-link`, gallery `gallery-selection`.

- **2026-11-06 · Sync on Library's layout: the browser column with switches, `ShareStrip` / `ShareBar`, the kinds'
  colours, two weekly switches (issue 36, the user's design, no mockup).** What: Sync stands with Library in the
  chrome (`placeOf`), its playlists switch in the browser column where their counts stood (the Playlists panel goes);
  SummaryStrip's layout becomes `ShareStrip` (Library unchanged), with `ShareBar` for a whole that isn't qualities;
  Sync's `KindStrip` on top of the plan; the panel keeps the run's settings and two switches, missing songs and lossy
  files (What to do goes: new songs, files gone and bought files are left out with the plan's ticks; a remembered
  left-out kind of those three is dropped on read, so nothing stays out unseen); `DayBar` says why it is empty; the
  colour rule gains the kinds' palette (`--kind-*`). Why: the user could not see where a playlist comes from (the
  column has the services' logos) nor what share of the work is new downloads against weekly checks; grey parts
  could not tell five kinds apart (amend the rule, don't go grey), and blue and teal are no other job's colour.
  Seen: `sync-before`, `sync-many`, `sync-many-all-off`, `sync-downloading`, gallery `gallery-sharestrip`.

- **2026-11-06 · Sync: every plan row shows its kind's icon; the weekly check is a clock; a scope group of one row
  stays (issue 35).** What: `WhyMark` (Sync's kind mark) shows `KindIcon` on every row at every width, a plain new
  song's download arrow included, in the 26 px slot before ⊘ (before, only a tagged row on a list under 680 px had
  it); the "next sync" dot joins it below 680 px. `KindIcon`'s weekly check is a clock instead of a calendar. The
  row's tooltip says why for every kind (`whyOf`: "not downloaded yet" for a new song); the why column keeps its words
  for all but the new song, so a list of new songs keeps its names' width. RunPanel shows Playlists and What to do
  while they have a row (`scopeGroupShown`), no longer only from two. Why: seen live, a run with only weekly checks
  planned (no retry due) hid the What to do group, so the checks could no longer be left out, and a left-out kind that
  is the only one planned could not be switched back on while the plan's note pointed at "the right". At 1100 the why
  column hides, so a weekly check and a new song looked the same (a new song had no mark at all). The icons stay in
  the row's muted text colour, not the user's first idea of an orange clock: orange is action and selection (the
  ticks, Start), and an orange icon on a list of a hundred checks would read as selected and outshout the ticks; a
  kind is not a quality, a problem or a wait, so no other colour has the job. Shape, a fixed column and What to do's
  legend carry it. The calendar's grid lines blurred into a box at 14 px; a clock reads as "regularly" at that size
  and stays apart from Not found last time's open arrow. Seen: `sync-weekly-only`, `sync-weekly-only-off`,
  `sync-many`, `sync-many-kinds`, gallery `gallery-listrow`.

- **2026-11-05 · The rule checker's screen rules skip the gallery (`data-catalogue`); `Toast` is a note (issue 28).**
  What: `scripts/rules-page.js` no longer runs `frame`, `primary` (per screen), `clipped`, `loose-text` and
  `chrome-edge` inside `[data-catalogue]`, which the gallery's root carries and nothing else may write (a guard test);
  the block rules still run there, and a dialog in it keeps its one filled button (fixtures `good--catalogue`,
  `bad-overflow--catalogue`, `bad-primary--catalogue-dialog`). `Toast` marks itself `data-note`. Why: the base page's
  check had 2,732 FAIL lines in 46 shots, nearly all the gallery's: its section rules and captions are developer
  documentation (loose text), and it shows four frames, 28 headers and 18 filled buttons because it is a catalogue of
  them, not a screen; each of its 15 shots repeated the whole page's list. Those rules misfired there; making the
  catalogue's text grey or shorter would have hidden that. A real page can't opt out: it never has the marker, so
  every rule still runs on Sync, Library and the rest as before. The gallery broke one block rule for real
  (`overflow`: AccountPanel's three 320 px columns scrolled sideways at 1100; they wrap now), and the toast's long
  message was text in a card the checker didn't know as one. Seen: `base-gallery-*`, `base-shell-toasts`.
- **2026-11-05 · `NumberedSteps tone="warn"`; To-do's subtitle as `PageHeader` parts (issue 30).** What: the step
  numbers of a warn card (To-do's "In rekordbox") are yellow, ring and number, as the mockup drew them; every other
  numbered list stays grey. Why: yellow already means "needs a step from you" (§2, the outcome colours), and these are
  exactly that; grey numbers inside a yellow card read as a second, neutral list. A guide that reports no state
  (Setup, Qobuz's password, the empty Playlists panel) keeps neutral numbers, so the colour is set by the container's
  tone, never per page. To-do's subtitle is now a list of parts (tracks first, the questions' part drops whole where it
  doesn't fit, the strip's counts say it too): as one string it wrapped under the title at 1100 and the header's
  height changed between the filters. Seen: To-do's rekordbox-check shots, the gallery's `g-steps-warn`, To-do at 1100.
- **2026-11-05 · The picked track is an orange wash (issue 28, `--row-picked`, `ListRow pick`).** What: Library's
  table and To-do's list mark the track whose details show with `--row-picked` (orange .09; .18 with more contrast) and
  `--row-picked-hover` (.13 / .24) under the pointer, where both had the nav grey; `ListRow` gains `pick` for it. Other
  "one of many" lists (Settings, Download limits, Playlists, Watched folders) keep the grey: their selection says where
  you are, like the sidebar's. Why: the approved stage 5 mockup draws the picked row orange (orange = selection), and
  the grey picked row read like the white hover; now hover is grey, picked is orange, picked + hover a deeper orange,
  and the keyboard ring stays the `--accent-line` outline. The app is dark only, so there is no light value. Seen:
  `library-inspector`, `todo-*` with a row selected, `gallery-listrow`.
- **2026-11-05 · Sources round pages: the service is its logo in playlist rows; every Settings service row has its
  logo; YouTube Music joins Settings (plan sources round U2).** What: a Playlists row's line and Setup's rows lead
  with the service's `ServiceMark` (Tip: its name) instead of its name in words (**amends** 2026-10-25 "the service as
  a word, no mark": stage 5's sidebar logos made the mark the house's way to say a service, and at 1100 the word cut
  the owner); a problem line keeps its logo and its red words. Setup's rows are Playlists' rows without the controls
  (cover, folder, logo + "name" · owner · N tracks; never the raw link). Settings' Downloads rows and the Spotify row
  lead with their coloured logos (YouTube's for Premium), the group `Spotify` became **Reading playlists** with a
  YouTube Music row and panel (a switch row for Liked music, the warn `NoteCard` in both states, "Add Liked music to
  Playlists" as the panel's filled foot button, as Connect Spotify is). Playlists' header lost its sub: the counts
  are the list head's (`7 on · 1 off · 70 tracks`), and the order hint keeps `top = highest priority` with the drag
  and keys in its ⓘ. The empty Playlists panel shows `NumberedSteps` + `LinkGuide` instead of a Segmented of zeros.
  Why: a state is said once, where it belongs; the logos read faster than words. Against the mockup: the ⓘ names the
  app's `⋮⋮` handle (the mockup drew `⠿`), the button sits in the panel foot, not under the warning. Where:
  `playlists-*`, `playlists-first-run`, `playlists-liked-*`, `setup-playlists-guide`, `setup-playlists-done`,
  `settings-youtube-music*`.
- **2026-11-05 · Sources round blocks: `LinkGuide`, AddRow's logo placeholder and needs-setting form, `TrackHead`
  link row and fit rule, `KeyValue sub`, `QualityBar waiting` (plan sources round I4, U1).** What: the paste field's
  placeholder is words plus the four logos (the long list of names was cut at 1100 and read slower than the logos);
  `LinkGuide` says where each app keeps a playlist's link; a `setting_off` answer has its own found-card form with
  one action the page names; the details' head card ends in the song's "Open in {Service} ↗" row (the service's page
  belongs to the song, file or no file); KeyValue values take a quiet second line. **Amended:** "the panel head cuts
  nothing" (2026-10-29) now holds for the title only: at 320 px the meta line ends in "…" with its Tip, and the
  badge's word shows whole or not at all (a cut word reads as another word; a wrapped one pushed the card taller for a
  word the badge's Tip can say). **"Dashed = waiting to be filled" now also on the quality bar:** a playlist's songs
  without a file end the bar as a dashed outline segment, the empty cover's look, so the bar spans every song of the
  playlist. Against the mockup: the example link is in the body font, not monospace (the system has no code face;
  the mono well is FolderField's, for a path), LinkGuide's rows use the list row heights (40 / 52 px, not 48), the
  found card keeps its 40 px cover and the app's cover rule (a seeded cover, not a dashed one), and the dashed segment
  uses `--bw` and the bar's radius. Where: gallery `gallery-linkguide`, `g-addrow-placeholder`, `g-addrow-needs`,
  `g-trackhead-link`, `g-trackhead-narrow`, `g-trackhead-waiting`, `g-strip-waiting`, `g-qbar-waiting`.
- **2026-10-31 · One decision panel wherever a decision shows (`lib/decisions/`; `UpgradeCard` removed).** What:
  To-do's upgrade decision, the rekordbox check a replace leaves and "Which file stays?" moved out of the To-do page
  into `lib/decisions/` (cards + foot + one flow per kind) and the Library's details use them, so a track with an
  upgrade, a check or a duplicate is decided right in the Library the same way, with the same words and the same
  bridge calls. The old `UpgradeCard` (Now/New, "▶ Compare", a line of rekordbox prose, no action unless Swap fitted)
  is gone. Why: the user's live re-check found the Library still showing the old card, a dead end (Compare plays, no
  button, no hint); consistency is absolute, and a decision with no way to act is no decision. Where: Library shots
  `library-decision-upgrade`, `library-decision-replaced`, `library-decision-duplicate`.
- **2026-10-31 · `ChoiceGroup` and `OutcomeList`; outcome colours (To-do decision panels, mockup todo-decisions).**
  To-do's two decisions were links and buttons scattered over cards: "Add as new file" as a link beside the main
  "Swap the files", its result in a tooltip cut off at the window's edge; "Move to Superseded" on each duplicate's card
  head with no word on what it means. Both are "one of a few, each with a consequence", a form the system had no
  block for (`Segmented` has no room for consequences, `ToggleGroup` is on/off). `ChoiceGroup` shows every option with
  what it does, so the user compares without clicking; the action is the panel foot's one filled button, named by its
  result ("Replace with lossless", "Keep the AIFF"). The outcome lines need colour that is not quality: kept / needs a
  step / lost, amended into "colour has fixed jobs" with a glyph per kind so colour is never the only signal. Seen:
  shots `todo-upgrade-aiff-same`, `todo-upgrade-mp3-same`, `todo-duplicates-pick`, `todo-duplicates-tie`.
- **2026-10-30 · `scrollAnchor`: a ToggleGroup read again while it grows keeps what is on screen still (library stage 5
  live check).** Settings' crate switches "jittered violently" during an import: the folders are read again once a
  second while it counts, each read brought the crates found since in among the others by name, and every row on
  screen slid down by the rows that arrived above it; WebKit has no CSS scroll anchoring and moved the scroll on top of
  it (measured in fake mode, `settings:crates_importing`: 4 moves of up to 190 px of the row in view in 11 s, WebKit
  and Chromium alike). The block now anchors its own scroller: when its rows change, the first row whole at the top
  keeps its place (the scroll moves by as much as it would have), the browser's own anchoring is off there so the two
  never both correct one change, and a list at its top stays at its top so a crate that sorts first shows. Measured
  after: the row in view moves only when the import card leaves at the end (once, 19 px). Seen: `settings-folders-crates*`.
- **2026-10-30 · Favourites in the browser column and the full sidebar (library stage 5 B5, D16.4).** Drag only into
  and inside Favourites, an empty section's dashed landing row, the order saved at once and put back with a toast, ⌥↑ /
  ⌥↓ as the keyboard's drag, the right-click menu with the accent ring on its row; written into §1 beside rule 4.
  Why: a favourite is the user's hand-made order, so it is the one list that can be reordered, and a drag that leaves it
  can't drop anywhere surprising; the sidebar on other pages keeps them as plain shortcuts so the pages stay the
  pages. Seen: `library-favourites`, `library-first-look`, `base-shell-favourites`.
- **2026-10-30 · Settings' crate switches (library stage 5, B7): `ToggleGroup` `placeholder`, `allMax`, item `tip` /
  `find`; `WatchedFolderList` `onpick` / `picked`; ToggleGroup's grow class is `toggle-grow`.** Watched folders' panel:
  the picked import folder's crates as a grow `ToggleGroup` "In the sidebar" after the folders (which then keep their
  rows' height: one grow group per Panel), a folder with too many crates for the sidebar says so in a `Hint` under the
  group. Why: 312 crates stay one searchable, scrolling group (by name and by the folders a crate sits in), and All
  waits for a search there, since 312 rows switched on at once would bring back the flood D8 keeps out of the sidebar.
  The mockup's crate line in the folder rows ("6 folders with music · 5 in the sidebar") took three lines in the row's
  ~107 px text column and its note card pushed the group below its minimum at 1100 × 700, so the group's head ("5 of 6
  on") and the Hint carry them. The grow fix: Surface's `class:grow={!!grow}` (off for a group) took the plain "grow"
  token out of ToggleGroup's class, so no ToggleGroup ever grew or scrolled (Sync's Playlists included); its own name
  can't collide. Seen: `settings-folders-crates`, `settings-folders-too-many`, `settings-folders-crates-busy`, Sync's
  rule run.
- **2026-10-30 · `SortHeader` static, `Badge tone="quiet"` (+ `tip`, `test`), `ListLine`; D10 amended: no Playlist
  column without a playlist (plan library stage 5, B6 review).** Library's table hand-built a head for its unsortable
  columns, a "Waiting" word (twice, table and details) and an empty group's line in page CSS; each is now a block's
  form, so the next table or list takes it as is. D10 amended: a watched folder or crate whose unfiltered answer has no
  row in a playlist (an album drive) shows no Playlist column, and Length shows from where Playlist did (720). Why: a
  column that says "–" on every row only takes room from cut titles (Albums at 1100). The page holds the last
  unfiltered answer's value while a search or filter is on, so the columns don't jump while typing. Seen:
  `library-folder-too-many`, `library-playlist`, `library-playlist-never-read`, gallery `base-gallery-badge`,
  `base-gallery-columns`, `base-gallery-listline`.

- **2026-10-30 · Library's playlist and folder views: `Cover empty`, `TrackHead empty`, `Badge more`, `MiddleText
  sep` (plan library stage 5, B6).** A playlist song with no file is a row with a dashed empty cover (not dimmed
  again: the outline is already the faint thing) and "Waiting" in muted words or the red NOT FOUND badge where the
  quality goes; its details are the same head with the empty cover and one NoteCard. The Playlist column is a muted
  `Badge` with the first playlist and "+n" (the tooltip names all). A place gives way whole folders first, then by
  characters with a single "…" (the mockup's fallback cut the shortened form again, which could print "…" twice).
  The header counts a playlist with songs still to come as "13 of 18 downloaded", one part, so the count, the 18
  rows and the sidebar's "18 songs" agree at every width (two parts dropped one at a time and left "13 tracks"
  beside 18 rows). Both numbers now come from one call: the engine's `songs: {listed, with_file}` in `views.library`
  (the page no longer joins it with the sidebar's count). Why: the D6 row signals and D9–D12 needed these four forms; each is one block's option, used by
  Library only so far. Seen: `library-playlist*`, `library-folder-*`, gallery sections `gallery-badge`,
  `gallery-cover`, `gallery-trackhead`.

- **2026-10-30 · Settings' nav icon is a gear (`NavIcon settings`).** The mockup's shape, eight rays round a dot,
  read as a sun (the user, step A live check: "why is settings now a sun icon"). Now a gear in the same family: six
  teeth (eight closed up into a ring at 14 px with a 1.3 px stroke), tip radius 5.9, root 4.4, a 1.7 hole; the
  mockup's `NAVI.set` follows. The other six were checked at real size in both forms and keep their shapes. Seen:
  `base-shell-*`, gallery NavIcon (`base-gallery`).
- **2026-10-30 · Library's details never stand empty (`detailsStand`, `trackOffTable`).** The user's second live
  check: the first open of Library showed an empty inspector ("Select a track to see its details.") with the toggle
  lit, a third of the window, the table squeezed past its Length column; an open inspector remembered from before
  was enough. The stored value is now only the wish: the details stand when wanted and a track is selected (the
  route's `?track=`, so the chrome knows on arrival) and on the table (the page reports otherwise: filtered or
  searched away, gone, an empty folder, nothing matches). Without one the toggle keeps its place and its words,
  disabled (`Button disabled`, the reason in its tip), and ⌘I does nothing; the empty-words inspector no longer
  appears in Library. Also: ♫ caught on capture, so ♫ from another page no longer closes the details that coming
  back should show. Seen: `library-first-open-old-prefs`, `library-first-open-hidden`, `library-filtered-away`,
  `library-filtered-back`, `library-playlist-switch`, `library-come-back`, `library-inspector-empty`,
  `library-track-gone`.
- **2026-10-30 · Library's details open on a pick; a hide by hand sticks and shows (`Button switchedOff`).** The
  user's live check of step A: a click that only selected made them ask for the details every time. Now picking a
  track (click, ↑ ↓) opens them; closing them with the toggle or ⌘I hides them by hand, remembered
  (`library.details.hidden`), until opened by hand again (`detailsAfter`, `stores/chrome.ts`). The user's first idea
  for the hidden state was a red toggle; red already means weak quality or a problem and sits right below in the bar
  and the Weak badges, so the toggle says it in words instead: "Show details" in a dashed outline (switched off, as
  SelectCard's `off` and the ladder's unlit rung) with the glyph struck through. The glyph keeps its place, so the
  pointer that hid the details is still on the control that brings them back. Seen: `library-pick-opens`,
  `library-details-hidden`, `library-details-hidden-1100`, `base-gallery-button`.
- **2026-10-30 · A6 fixes: the strip's "Not lossless yet" mark is the group's own colours.** The row counts good lossy,
  weak and fake together, but its mark was the weak red dot, the Weak segment's dot right below: it claimed one quality
  for the whole group. Now a 14 px pill of the three colours in proportion (`stripView.mix`), the not-lossless part of
  the bar beside it; the approved mockup had the red dot. Also: the inspector's landmark has a name
  (`ListPanelFrame panelLabel`, Library "Track details"), the toggle carries `aria-keyshortcuts`, and with an empty
  library ⌘I does nothing and a remembered open inspector steps nothing back (`inspectorAvailable`, since replaced
  by `trackOffTable`). Seen:
  `library-folder` (a6-fix-strip-before / -after).
- **2026-10-30 · The Library page: the strip, the inspector on demand, the columns by the table's width (library
  stage 5 A6, D10, N5–N7, N14).** The docked panel and `FolderOverview` left Library: the header carries the
  subtitle's parts (`Library.subtitle`) and a details toggle (`Button icon pressed` with `tip`, "Show details ⌘I"), the
  `SummaryStrip` sits between the header and the segments, and the details are `ListPanelFrame panelMode="inspector"`,
  opened by the toggle, ⌘I, a click on a row's quality badge ("Show details") or the menu's Show details; never
  empty (since the second live check: no track, no inspector, the toggle disabled). The table's optional columns follow its own width: Folder (All tracks, Not in
  a playlist) from 520 px, Length from 720 (a playlist: Length from 580), so Source and Added left the table (the
  inspector shows both) and a sort saved by them falls back to Artist. The width is measured (ResizeObserver, before
  paint) and `libraryModel.columnsAt` picks the columns, one tested place for the thresholds instead of container
  queries per view. Against the mockup: Folder is `minmax(96px, .8fr)`, not 116 px / .95fr (with the details open at
  1280 a wider Folder cut the artists); Not in a playlist's Folder says where the file sits (every row is in none).
  *Why:* the docked panel squeezed the table to "Get N…" at 1100; now titles and artists read whole at 1280 × 800 and
  1100 × 700. Seen: `library-closed-1280`, `library-closed-1100`, `library-long-titles-1100`, `library-inspector*`,
  `library-playing-sync`.
- **2026-10-30 · The browser column (library stage 5 A5, D4, I7; notes N2–N4, N9, N10, N13, N15).**
  `BrowserColumn` (rows from `lib/shell/browserModel.ts`): the filter field on the page header's row, level with the
  page's search field; All tracks and Not in a playlist, then Playlists (priority order, or A–Z by the head's pressed
  toggle) and Folders under `ListSection on="chrome" stick="both"` heads that fold (`fold`, new) and are a step lower
  than the rows (`--h-section-chrome`, new). Filtering lists each match once, folded sections open, the matching
  letters bold, one orange-washed row for Enter (↑ ↓ move it), and the hand-off row "Search tracks for “…”" last
  (`#/library?q=`, which Library's page takes into its track search over every quality and drops from the route).
  The edge: a 9 px grip on the page's edge line, outside the chrome so its outer half isn't cut; 1:1 with pointer
  capture, the accent line while dragging, a neutral line a step lighter after 300 ms of hover (orange keeps its one
  meaning), the one-way resize cursor at 200 and 360 (as macOS does), a double-click back to the default width in the
  fold's glide (Tip "Drag to resize · double-click to reset"), and a focusable separator (← → Home End, its width as
  `aria-valuetext`); its Tip stands beside it at the pointer's height (`Tip atPointer`, new).
  The filter is a combobox for screen readers (the list a listbox while filtering, rows options with `bc-…` ids, the
  field's `aria-activedescendant` on the highlighted one); a switched-off playlist says so in words; matching folds
  accents as well as case ("motley" finds "Mötley"). `SearchField` gains `fill`, `input`, `onkeydown` and passes the
  combobox attributes to its input; `stuckEdge` counts a
  flex parent's row gap (a head in the column was taken for stuck by its 2 px). The 10 px under the list belong to the
  column, not the scroller, so a head stuck at the list's foot is its last pixel and no row shows below it. Why: the notes, and a column used with
  the keyboard as much as the pointer. Seen: `library-browser`, `library-filter`, `library-filter-none`,
  `library-browser-wide`, `library-browser-1100`; gallery ListSection · stuck (heads that fold).
- **2026-10-30 · The chrome's two forms, its memory, motion and keys (library stage 5 A4, D17, D18, I6).** `Sidebar`
  is the full form or the rail, by place (`lib/stores/chrome.ts`: Library rail, the others full, ⌃⌘S folds the current
  place's form), with Library as a page of its own (♫, back to the collection it was left at) and the browser column
  beside it; the old Library group is gone. The shell sets `--sidebar-w` on the app root. The rail's signals (To-do's
  pill, the limits' dot, `Ring mark` round ⟳) and its Tips with key caps; the hidden player's rail form
  (`NowPlayingRow rail`, `PlayButton title={null}`); the keys in one handler (`lib/shell/keys.ts`). The fold button
  replaces the brand's dot: the macOS sidebar symbol on the glyph column, so it is the one control that never moves.
  Why: the notes N1, N7, N8, N11, N12 and the motion and keyboard tables. Into Library the glide waits for the page's
  first frame (see §5): measured in a production build, the table's mount took one 66 ms frame in which a glide
  started with the click was 85 % done, so it read as a jump. The foot is untouched; only its line's start follows
  `--sidebar-w`, as before. Not in the View menu: pywebview 6.2 can't add an item to its default View menu (§1). The
  fake toolbar's pill moved into the page's top left corner, since the rail has no room beside a brand. Seen:
  `a4-*` shots of the stage 5 A4 report (Dashboard full, Library rail + browser at 1280 and 1100, a rail Tip, the
  hidden player's rail form, a folded Dashboard, mid-fold).
- **2026-10-30 · Library stage 5's house rules and the chrome's tokens (A3.8, D16).** Written into this doc: the two
  sidebar forms and the browser column in the L frame, the one more chrome line, the Library group's retirement and
  the nav's drawn icons (§1, rules 1, 2, 4, 6); "the chrome moves, the page lays out once" with its timings (§5, rule
  5); dim is reserved in lists of collections (§2, rule 9); with the earlier entries for the inspector (rule 3), the
  subtitle's parts (rule 8) and stuck heads (rule 10), and the colour rule's one exception (`ServiceMark`). Rule 7
  (`Segmented`) stays as it is. New tokens: `--sidebar-full-w` (and `--sidebar-w` now names it, until the shell sets
  the chrome's width), `--rail-w`, `--browser-w-min` / `-default` / `-max`, `--rail-pill-bg` (the mockup's `#2a2a30`,
  ringed in `--sidebar-solid`), `--t-fold`. Why: the notes' house-rule changes, so A4–A6 build against written rules
  and tokens, not the mockup's literals. Seen: gallery NavIcon's rail with To-do's pill (`base-gallery`).
- **2026-10-30 · `ListPanelFrame` gets an inspector mode; `SearchField` a ⌘K cap (library stage 5 A3.7, D16.3, house
  rules 3 and 5).** `panelMode="inspector"` with `open` (the plan wrote `panel: 'docked' | 'inspector'`, but `panel` is
  already the frame's snippet, so the prop is `panelMode`). Why: the widths don't add up for a docked panel beside
  the rail and the browser (586 px at 1280), and choosing a collection and reading one track's details are different
  moments. Motion: "the chrome moves, the page lays out once" (the foot's rule): the list jumps to its final width,
  only the inspector moves (new tokens `--ease-drawer`, `--t-slide-in`, `--t-slide-out`, `--t-fade`). Closed it is
  `inert` and, once out, `visibility: hidden`, so the checker's `clipped` rule never sees its buttons beyond the
  window. `SearchField shortcut="cmd+k"` shows the cap only; the clear × says "Clear (Esc)". Seen: gallery frames
  (`g-frame-inspector`, toggle it) and fields (`base-gallery`).
- **2026-10-30 · Stuck section heads are opaque, square and get a hairline (library stage 5 A3.6, N15, house rule
  10).** `ListSection` draws its line only while stuck, on the edge rows pass (`stuckEdge.ts` compares the head with
  where it would sit without sticking; WebKit has no scroll-state queries), gains `stick="both"` and `on="chrome"`
  (new token `--sidebar-solid`, the frame's material as one colour, for the browser column's heads), and the scroll
  margin that keeps a scrolled-to row whole moved from `Surface grow` into `ListSection`, so any scroller with sections
  has it. Why: the mockup's first round faded the head over the rows, so a row showed through and rounded its
  corners, which looked like a glitch; a stuck head is the edge. To-do looks the same as before: not stuck, the next
  row's rule was always the line under the head. Seen: gallery ListSection and ListSection · stuck (`base-gallery`).
- **2026-11-05 · `PageHeader`: the first part never drops; a playlist's service leads its parts (issue 32).** At 1280
  with the details open Library's header had room for one part beside the folder name, so "YouTube Music playlist"
  dropped and the rail's logo was the only sign of the service. The engine now puts `"{Service} playlist"` first
  (as the sidebar's tip does), and the block keeps the first part whole, the title giving way to it: the title is the
  folder name, which the sidebar shows selected. Seen: `library-youtube-music-selected`, `library-soundcloud-selected`.
- **2026-11-05 · Wrapping `Hint` and the `EmptyState` body wrap balanced (issue 32).** `text-wrap: balance` in the
  block, so no page leaves a word alone on a last line (W22 at 1100 ended "…YouTube Music above." over one short line;
  W18 over "link."). WebKit balances inside `Hint wrap`'s line clamp too (measured). Seen: `playlists-first-run`,
  `playlists-youtube-mix-refused`, `playlists-soundcloud-unreadable`.
- **2026-10-30 · `PageHeader`: a subtitle of parts that drop whole, the last first (library stage 5 A3.5, N14, house
  rule 8).** `sub` may be a list of parts in order of importance (the wire's `Library.subtitle`). Why: Library's header
  narrows with the details open and at 1100, and the old string either wrapped under the title (a second header line
  over a table that needs every row) or, in the mockup's first round, was cut mid-word ("8 f…", "~/Music/Reko…"). Now
  the path goes first, then the kind, finally the count; the whole subtitle stays the tooltip. The string form keeps
  its wrapping for every other page. Seen: gallery PageHeader's parts at 946, 586, 440 and 300 px (`base-gallery`).
- **2026-10-30 · `SummaryStrip`: Library's summary card becomes a strip on the page (library stage 5 A3.4, N5, house
  rule 3).** Why: with the rail, the browser column and a docked 360 px panel the 1280 table would be 586 px, so the
  panel leaves Library; its summary keeps the share, the bar and the two rows with their counts and links, along the
  page in 72 px. Against the mockup: the bar is the system's `QualityBar` (6 px, no gaps between the qualities; the
  mockup drew 8 px with 2 px gaps), the share's line is StatCard's muted label colour (the mockup's was darker), and the
  rows' column is 300 px instead of 276, so "Not lossless yet · none in To-do 170" and four-digit counts stay whole.
  At no file that isn't lossless the row drops "· none in To-do" (it says nothing beside a 0). `count()` joins
  `format.ts` (thousands separators: "3,776 of 5,306"). Library's `FolderOverview` retired with A6, which put the
  strip on the page.
  Seen: gallery SummaryStrip (`base-gallery`).
- **2026-10-30 · A3 fixes: `Tip` gets `keys`, keeps its Escape, and the gallery shows one tip at a time.** The rail's
  tooltip prints its shortcut as the approved mockup does, a muted cap at the line's end ("To-do · 64 to look at ⌘3"),
  not inline in parentheses, so the rail's words (plan I7) become `{Page}` + `keys: '⌘n'`. Escape that closes a tip
  stops there, so one Escape doesn't also clear the field under it. A tip shown for good (the gallery) counts as the
  one open tip, and the gallery picks which example shows its tip, because the app never shows two. Seen: gallery Tip.
- **2026-10-30 · `Tip`, the hover tooltip of icons and cut rows (library stage 5 A3.3).** An action, not a component,
  so a rail icon or a row stays its own element. It reuses InfoTip's timing (`openTiming`, now with the hover wait as
  a parameter: 500 ms for a Tip, 300 ms for an ⓘ) and shares one registry with InfoTip (`tipRegistry.ts`, moved out
  of InfoTip's module script), so only one tip of either kind is open and moving down the rail answers at once.
  Changed from the mockup: the mockup's tip is a flat `#26262b`; here it is the popover material (`--popover-bg`,
  `--popover-line`), the same as InfoTip and the menus, at the mockup's size (11 px, radius 6, the same padding). Why:
  one popover material in the app, and a colour that isn't a token fails the checker. Seen: gallery Tip
  (`base-gallery`), before/after against the mockup's states "Dashboard, folded" and "Filter "bou"".
- **2026-10-30 · `ServiceMark`: the services' original coloured logos (library stage 5 A3.2, D7).** The five logos of
  the approved mockup's `SVC` table, copied unchanged into `serviceLogos.ts` (Simple Icons shapes, CC0; Qobuz's mark
  from its site on a black tile with a faint edge), 14 px, in their own colours. Why: the user's wish ("the services'
  original coloured logos"), which replaces stage 3's "the service as a word, no mark" for the playlist rows of the
  browser column and Favourites. Colour rule: a logo is an image that names a service, not a signal, so it is the
  rule's one exception; the rule checker reads text, background and border colours only, so it needs no exemption.
  `LogoKey` has all five logos; the wire's `PlaylistService` has four services (stage 6), and `logoOf` maps one to the other (`youtube_music` → `youtubemusic`). Seen:
  gallery ServiceMark (`base-gallery`).
- **2026-10-30 · The nav's text glyphs become drawn icons: `NavIcon` (library stage 5 A3.1, house rule 6).** Seven
  icons from the approved mockup (`library-layout.html`, `NAVI`), unchanged: 14 px, 1.3 px stroke, round caps, one
  family; Library gets ♫ as a note. Why: in the rail (step A) the icon is the only label, and at 12 px the text glyphs
  ◉ ⟳ ✓ ≡ ◔ ⚙ rendered as dots and rings that couldn't be told apart. The sidebar switches to them with its two forms
  (A4). Seen: gallery NavIcon (`base-gallery`).
- **2026-10-29 · A path breaks after a "/", never inside a name (library stage 4 fix M).** New block `PathText` (`pathSegments`). Drop zone's "→ Library/Hard_Bounce/Nachtfalter – Sunris / e Tekk" at 1280: the base `.path { word-break: break-all }` broke a word anywhere, and the zone's own `overflow-wrap: anywhere` only made it worse; the same class served every path. Now a wrapping path is a row of unbreakable pieces (a folder and its slash; a file's name) with a break opportunity after each; only a piece wider than the box breaks inside itself, as the last resort. `break-all` is gone from `.path` and the gallery; the To-do compare table's place uses the block instead of its own `<wbr>` split. One-line paths (`WatchedFolderList`, `FolderField`, `Surface` `fitLabel`) never wrapped and are unchanged. Seen: `todo-weak-selected`, `todo-same-song` at 1100 and 1280.
- **2026-10-29 · A dimmed leftover row says why at every width (library stage 4 fix L).** The Library's dimmed row (a
  downloaded song that left every playlist) was explained only by the Folder column's "Not in a playlist", which is
  hidden at 1100. Its title cell now has a native tooltip: the full name, and under it "Not in any playlist any more"
  (`rowTitleTip`, `libraryModel.ts`). An away row keeps the name alone; its `AwayTag` has its own tooltip. A tooltip, not
  a visible mark: the dimming is the signal, the words are for the one who asks. Seen: `library-ejected-back`.
- **2026-10-29 · The spectrum's top label only shows with room above the cutoff line (library stage 4 fix L).** In the
  64 px strip a 16 kHz file's cutoff line is about 17 px from the top, and "22.1 kHz" sat on it, reading as "cut off at
  22.1 kHz". `showTopLabel(height, cut)` (`spectrum-data.ts`) now decides in pixels: a strip of 64 px or more, and the
  line at least a label and a gap (22 px) below the top; the old fraction rule (`cut < 0.8`) was only right at one
  height. Bigger strips keep the label for a deeper cut or none. Seen: `library-fake-qobuz-selected`, `library-ejected-back`.
- **2026-10-29 · An away row says why (library stage 4 fix K).** New block `AwayTag`. A Library row whose file is away
  (`file_state` `offline` or `folder_missing`: the drive is ejected, the watched folder isn't found) is dimmed like a
  leftover row (it can't play) and shows the `AwayTag` **in place of its quality badge**; its cover has no ▶, and
  double-click, Enter and the menu's Show in Finder do nothing. The page re-reads when a drive comes or goes
  (`DrivesChanged`), so the rows change while the window is open. Why: since fix G a dim alone means "a downloaded song
  that left every playlist", and the user read the old dim as "offline"; a second meaning for one grey can't be told
  apart, so the away row carries words, the panel's own ("Offline", "Folder not found"), with the `!` the watched
  folders use for the same state. The quality column because it is the one fixed column wide enough for "Folder not
  found" (112 px of 116) at 1100: in the title cell the tag left "Funken…" of the title at 1280 (tried, shot), and
  the 64 px UPGRADE slot holds "Offline" but not "Folder not found". While the file is away its quality stays in the
  panel and in the filter counts; it can't be played or checked anyway. Seen: `library-ejected`,
  `library-ejected-back`, `library-folder-missing-selected`, gallery `base-gallery-badge`.
- **2026-10-29 · A fitted path in a card head is whole before it is short (library stage 4 fix I).** `Surface` with
  `fitLabel`: when the path doesn't fit whole beside the head's links, the head wraps, the links drop to the next line
  (still at the right edge) and the path may take the head's whole width (`fitHeadLabel`'s `wrapRoom`); only a path
  longer than that is shortened. Measured first: the free width beside "Move to Superseded" (121 px of a 285 px head
  at 1280, of 245 px at 1100) was read right to the pixel, so "Example Drive › Music/Old" (166 px) really didn't fit
  beside it (156 px); the cut was the link taking half the head, not a measuring error. Why: the folder is what tells
  two copies apart, so it outranks keeping the link on the label's line. Seen: `todo-duplicates` at 1100 and 1280,
  gallery Surface `fitLabel`.
- **2026-10-29 · The cutoff sentence and the file name in the panel (library stage 4 fix I).** `StatCard` gains `wrap`
  (the cutoff card passes it): the label "where the highs end · a lossy file inside the AIFF" is a sentence, and at the
  320 px panel (1100) it ended "inside the …", losing the one word that says which file. It takes a second line instead
  (`text-wrap: pretty`, so a lone word isn't left alone); numbers' short labels elsewhere stay on one line. Library's
  File row is a `MiddleText`, so a long name keeps its extension ("DJ TALLBOY & T…Remaster).aiff") as the unreadable
  list's names do. Seen: `library-long-panel-selected` at 1100, 1280 and 2560.
- **2026-10-29 · The panel head cuts nothing (library stage 4 fix I).** `TrackHead`'s title and its "Artist · length ·
  place" line wrap whole instead of ending in "…" (the badge's words already did, fix H); no tooltip is needed any more.
  Library's head says only where the file sits (the folder, or "Not in a playlist"): "in 3 playlists" was cut at 1100
  and never named a playlist, so the playlists are a **Playlists** row in Current file, by name and wrapping, and
  To-do's panel gets the Source row Library already had instead of "· from X" in the head. Key columns of both Current
  file cards are 76 px (PLAYLISTS is the longest key). Why: the head is what tells which song and which file this is;
  a cut there is information the user can't get back, and the panel's body already scrolls when the head grows. Seen:
  `library-long-panel-selected`, `todo-fake-selected`, gallery `gallery-trackhead` (a long title).
- **2026-10-29 · `Segmented`: a segment with a count of 0 has no dot (library stage 4 fix I).** The quality dot says
  "there is something of this quality here"; at 0 nothing is, so a green dot on "Upgrade ready 0" promised an upgrade
  that does not exist. The dot is left out in the block (`o.dot && o.count !== 0`), so every strip does the same; the
  label and the 0 stay, and a segment without a count keeps its dot. Seen: gallery `gallery-segmented` ("a count of 0"),
  `library-folder-no-upgrades`, `todo-filter-none` (the chosen "Weak 0").
- **2026-10-29 · Why a file or folder isn't there (library stage 4 fix F3).** `Spectrum`'s `offline` flag becomes `away`
  (the words to show instead of "No file yet"); `WatchedFolderList` rows gain the state `missing` (mark `warn`, line
  "Folder not found: moved, renamed or deleted? Put it back or remove it here."), Settings' and Setup's summary says
  "{name} isn't found" for it. Why: an unplugged drive and a renamed folder need opposite actions (connect it, put it
  back or remove it), so one "offline" misled; the panels now say "Offline: connect the drive", "Folder not found" or
  "This file isn't there any more." by `file_state`. Seen: `settings-folders-missing`, `library-folder-missing-selected`,
  `library-file-missing-selected`.
- **2026-10-29 · `QualityBadge` gains `checked` (library stage 4 fix).** `checked={false}` draws a neutral "Not checked" `Badge` (muted tone: no quality colour, no kHz, no upgrade mark) for an imported file whose sound isn't judged yet; the colours return when the sound check has run. Why: until then the quality is only the codec's guess (every WAV read LOSSLESS, and the panel said "verified lossless"), so a colour or a kHz figure would be a verdict nobody reached. The panel's words read "sound not checked yet" (`qualityWords`) and its cutoff card is left out. Seen: gallery `gallery-badge`, `library-unchecked`, `library-unchecked-selected`. Since 2026-12-24 every badge of a file's quality reads the engine's `sound_checked` (the duplicates card, a question's file and the Playlists page's overlap rows too; To-do's list badge arrives muted "Not checked"): `todo-duplicates-unchecked`, `todo-same-song-unchecked`, `playlists-overlaps-unchecked`.
- **2026-10-29 · To-do's import cards, Sync's two notes (library stage 4 fix round).** `Surface` gains `hint` (the single-group head now prints name, count, hint exactly as `ListSection` does, no dot) and `fitLabel` (a duplicate's folder as the card label, so copies in two folders named "Music" read differently); `PlayButton` gains `subject` ("Play Neonfieber.aiff" for a screen reader). Same-song questions and duplicate groups are never dimmed (`rowOff`): they are about the user's own files, which no playlist holds. Sync's W9 lines are `NoteCard`s, not wrapping Hints (a Hint is one line): the waiting answers as a `warn` card with To-do → as its action, the upgrade-checks note an `info` card right under the day card (a card inside the card would be a container in a container). After an answer, Keep or Move to Superseded focus goes to the newly selected row. Seen: `todo-duplicates*`, `todo-same-song*`, `sync-waiting-answers`.
- **2026-10-29 · Library rows follow the same rule (library stage 4 fix G).** A Library row dims only when its song left every playlist and the file is a downloaded one (`rowOff`: `!in_playlists && !own`, `own` sent by the engine's `track_row`); a file of the user's own is never dimmed. Why: the 2026-10-29 To-do rule says no playlist holds an own file, so a dimmed row read as "gone" about every imported song. Seen: `library-not-in-playlist` (both kinds).
- **2026-10-29 · Stage 4 live-check fixes: names give way in the middle, a drive's name stays whole.** New block `MiddleText` (file names in the Couldn't-read list; `fitMiddle`): the end of a long name is what tells two apart, so only the middle goes, and only when it overflows. A watched folder on another drive reads "Drive › rest" (the drive tells which one to connect; it was the first thing the old form cut); folders on the Mac keep "~/…". A file on an offline drive says "Offline: connect the drive" where its spectrum would be (`Spectrum offline`), not "No file yet", and offers no Show in Finder. Seen: `library-offline-*`, `settings-folders-long-names`.
- **2026-10-29 · Watched folders (library stage 4): `WatchedFolderList`, `ImportCard`, `UnreadableList`; Settings row and Setup step.** Settings gains **Watched folders** in This Mac after Music folder (the plan said "the first group", which is Downloads; both rows say where Discjockey looks for music on this Mac), its panel: the import card (head), the folders (`fill`, grow), the unreadable files and Add folder…'s line (`after`), and Add folder… or, while files wait, Add folder… · **Continue import** (foot). An offline drive marks the row `warn` but never makes `#/settings` open it (it only waits). Setup gains step 2 **Your existing music**, optional: Continue is always on and skips it when no folder was added; Add folder… is the filled button until the step is done (`StepFooter filled`). Why: one set of blocks for both places so they can't drift; a growing list of folders anchored in the panel; the path sits on one line with a middle ellipsis (full path as the tooltip; two folders that share a name are told apart by their short path in the × label, the Remove dialog and Settings' offline line); the unreadable rows say "{folder} · {reason}". Seen: `settings-folders-*`, `setup-existing-*`, `base-gallery-watchedfolders`.
- **2026-10-25 · Playlists from more than one service (library stage 3): the service as a word, no mark; read words
  service-neutral; `PageHeader`'s title keeps its width.** A Playlists row's second line starts with its service
  ("Qobuz · "Qobuz Picks" · Example Curator"; AddRow's found card and Setup's list the same), on every row, not only in
  a mixed list, so a row always looks the same. No graphic service mark: a word needs no learning and no brand art,
  brand colours would break colour's fixed jobs, and a new look is the user's call — stage 5's sidebar icons are that
  decision, and the row's word can become its block then. An unreadable playlist says its service's own words (the
  engine's hint), in red, whole in the tooltip. The read slot says "Playlists read …" / "↻ Read playlists"; its
  reason, the banner and Sync's card name the service that blocks the read (`readBlock`, the engine's headline in `ProblemCard`). The
  W10 words made the slot longer and Playlists' title read "Playl…" at 1100: flex cut a short title by its share of
  the shortfall (any shrink factor draws "…" from a fraction of a pixel), so the title no longer shrinks and the status
  line gives way first, as this doc already said it did. Seen: `playlists-qobuz-row`, `playlists-qobuz-unreadable`,
  `playlists-qobuz-not-connected`, `sync-before-qobuz-not-connected`, `dashboard-qobuz-not-connected`,
  `setup-spotify-skipped`, `settings-spotify-skipped`.
- **2026-10-23 · Now playing lives in the frame's foot; hide folds it into the sidebar.** The sidebar and a 44 px
  foot are one L-shaped frame in one material (painted once by `App`), the line only along the page; the page's lower
  edge is the position; the sync's status moves into the same bar; Hide folds the bar into a Now playing row above
  Settings. New: `Foot`, `NowPlayingRow`, `SyncPart` (was `ActivityBar`), `PlayButton`, `PlayerIcon`, `Button icon`
  `pressed` and `xs`. Why: it covers nothing, it costs only the 44 px the sync bar already cost, one bar instead of
  two stacked, and hide/show move along one path (spatial consistency); a floating pill over a reserved strip and a
  player card in the sidebar were rejected by the user. Changed from the mockup: the icon buttons are the system's
  26 px `Button icon` (mockup 28), and while a track loads the bar shows its known length instead of "–:––" (it
  comes from the list, so nothing changes when the file arrives). Seen: `base-gallery-foot`, `library-now-playing`,
  `library-now-playing-hidden`, `base-shell-foot-sync`, `base-shell-foot-hidden-sync`.
- **2026-10-23 · The update notice: one `ExternalLink` line under the brand, no new block.** When a newer version is out
  (`HubState.app_update`), the sidebar's head gets a second line at `--fs-label`, on the brand's left edge, in the
  link's own accent colour (links are the accent's job): no badge, no alarm colour, no animation; the nav moves down
  by that one line only while it shows. The spec's words stay: "Discjockey 1.1 is available ↗" is about 160 px and
  the sidebar text 135 px, so at 168 px it wraps with `text-wrap: balance` into two even lines ("Discjockey 1.1" / "is available ↗"), left-aligned on the
  brand; it looked calm in `base-shell-update`, so no shortened wording and no ellipsis (a cut sentence would read as
  broken). Settings → About shows
  "Up to date" as a quiet state line, or the full sentence as the same link plus one note; with no answer it shows the
  version only. An update is never a problem: the About row's mark stays empty and `firstAttention` ignores it.
  Seen: `base-shell-update`, `settings-about-up-to-date`, `settings-about-update`, `settings-about-unknown`.
- **2026-10-23 · About row and five Setup steps; `ListRow selected` scrolls into view.** The Dock step is gone from
  Setup (it ends after First playlist, whose button reads Finish) and Settings' Dock row became **About Discjockey**
  (the version and Show licences): the app is the bundle now, there is no script app to make. While the status loads
  the About card shows a `Skeleton` line, never "Version " with nothing after it. A selected `ListRow` now scrolls
  itself into view (`nearest`, instant) instead of Settings doing it in the page: any list reached by its address or
  the keyboard, such as the "This Mac" rows below the fold at 1100 x 700, shows its chosen row. Why: a pattern that
  every "one of many" list can need belongs in the block, not in one page. Seen: `settings-about`,
  `settings-about-loading` (1100 and 2560), gallery `ListRow` ("one of many").
- **2026-10-23 · `KeyValue` gains `plain` and `keyWidth`.** Why: its keys are always uppercase captions, which is right for
  words like Format, Source and ISRC but turned the program names in Settings' Download tools into "YT-DLP" and
  "STREAMRIP": identifiers read as shouted acronyms, and spelled differently from the same names in the prose and in
  the "On this Mac" card above. The page had also reached into the block (`:global(.kv)`) to narrow its key column.
  Both are now props, so a page never overrides a block; `plain` renders the key in normal case, muted. Seen:
  `settings-tools`, gallery `KeyValue plain`.
- **2026-10-23 · `FolderField` block, `Hint wrap`.** A folder is chosen with the Mac's dialog, never typed; the field shows where it is and what is there (✓ new · empty · a Discjockey library, ! other files, ▪ the engine's refusal). The path sits in a recessed well, not a TextField box, because a box invites typing. `Hint` gains `wrap` (up to three lines) for a refusal or a warning only: the engine's reasons run to 125 characters and end in what to choose instead, which one line at Setup's 372 px cut off. Why: one way to pick a folder in Setup, Settings and the missing-folder screen. Seen: `base-gallery-folderfield`, `base-shell-music-missing`.
- **2026-10-22 · Final review: no dead ends in `AccountPanel`; `SourceLadder`'s paused chip links to the limits;
  `AddRow` clears only after the add.** Why: a failed Qobuz Check again left a panel with no field and no button, and
  a failed sign-out a message with nothing under it; every result now offers its retry, the Qobuz fields, or an OK
  back. A paused or used-up chip said "see Download limits" but opened the account row, which can't lift a pause; it
  now goes to `#/limits/<service>` (the panel says the same with "Download limits →"). Setup's first playlist vanished
  before its save answered, so a refused save meant pasting the link again. Seen: `settings-paused`,
  `settings-qobuz-rejected`, `setup-downloads-waiting`.
- **2026-10-22 · Setup redesigned (`REDESIGNED` gains `setup`); `CopyCode`, `AccountPanel` fixes.** Setup's shots
  (`pages/setup/shots.json`, 19 states: each step, every sign-in phase, timed out, cancelled, no browsers, Safari
  without Full Disk Access, a console run, the engine not answering) now run under the checker. Fixed in the blocks,
  so Settings gets them too: **`CopyCode`** keeps Copy beside its code when a parent stretches it (`justify-content:
  start`; the two auto tracks shared the free width, so on Setup's Spotify step Copy sat ~70 px right of the
  redirect address); **`AccountPanel compact`** drops "optional" once a login works (it cut the state line,
  "via Chrome (DJ) · 256 kbps · checke…"); a failed or weak result keeps the keychain note in its own column under
  the words (it was a separate row with a gap); and `mainAction` reads **Check again** for a login that answered
  without Premium/Go+ ("Use this login" on a login just saved read as not saved yet). The checker's `button` rule
  allows StepStrip's steps (`data-step-hit`): they fill equal shares by design, like segments. Fake: `logins.ts` holds the
  accounts and browsers Settings' and Setup's scenarios share; `signInTimesOut` and `unanswered` are new knobs.
  Seen: `setup-spotify`, `setup-downloads-all`, `setup-downloads-timeout`, `setup-soundcloud-no-go` at 1100 and 1280,
  `setup-downloads` and `setup-spotify` at 2560, `settings-spotify` and `settings-qobuz-google` at 1280.
- **2026-10-22 · Settings redesigned (`REDESIGNED` gains `settings`).** `ListPanelFrame` with the `PageHeader`
  (was a plain page whose title sat at x 188 at 2560, issue #8). The `SourceLadder` on top says where the music comes
  from; under it three `ListSection` groups (Downloads · Spotify · This Mac) whose rows each say their state, a login
  not set up saying what it would give. The panel is the selected row: an `AccountPanel` for Qobuz, YouTube Premium
  and SoundCloud Go+, a labelled card for Spotify, Programs, About Discjockey and Reports. `#/settings` opens the first
  row that needs the user. Why: the old page was one long column of sentences and buttons on the background (the
  "don't" in §2) and didn't show what each login adds. Explanations in a panel wrap (they sit in a
  Surface, not a one-line Hint); errors show in a `NoteCard`; after an update Quit is the filled button. Seen: the 18
  `settings-*` shots.
- **2026-10-22 · Setup: `StepStrip`, `NumberedSteps`, `AddRow` move into the blocks.** Setup is a `ColumnFrame` with
  the PageHeader, a step strip and a foot (Back · the Hint why Continue is off · Continue). The strip is a new block
  because `Segmented` has no step that can't be chosen yet; the numbered rows were built twice (Qobuz's password
  steps, Setup's Spotify app), so they became `NumberedSteps`; Playlists' add row is now shared with Setup's first
  playlist, its checks in `addRowModel.ts` (a block never imports a page). **One filled button, handed over:** a
  step's own main action (Connect, Qobuz's Sign in, Check again, Add to the list) is filled until the step is done,
  then Continue is; the last step's foot holds Open Discjockey instead. Against the mockup: the strip's current step
  keeps its label when narrow; Spotify connecting no longer jumps on by itself after a second (Continue lights up
  instead, the user stays in control); Programs shows `brew install ffmpeg` once for ffmpeg and ffprobe; the Downloads
  ladder stays in view (sticky) while the cards scroll. Seen: `setup-downloads`, `setup-spotify`, `setup-playlists`,
  `setup-tools-missing` at 1280.
- **2026-10-22 · Settings/Setup: `AccountPanel` and `AccountFlow`; ContextMenu `key` / `note`.** One block shows a
  download login in Settings (a `Panel`) and Setup (`compact` cards), so the two pages can't drift; it renders from
  props (plan R11) and `AccountFlow` holds the bridge calls, the SignInPhase events and a sign-in restored after
  navigating. **A panel has no title on the background:** the card that says the row's state is labelled with the
  row's name (Spotify's, Programs' and the account panels' alike), because a heading above the cards is prose on
  the background (§2) and the selected row already names the panel. The risk note's ⓘ sits at that card head's end,
  as in Playlists' list head (Surface's `header`). Why: the mockup's h3 + ⓘ title was loose on the panel's black.
  Against the mockup (`hub-mockups/design-system/settings.html`): the state row ("Not set up yet", "Not signed in
  any more in Chrome") stays on top in every phase and the sign-in lines come under it (a state is said once and in
  one place, §4; the mockup's green ✓ before "Found your login" read as "works" though nothing was saved yet); a
  failed attempt whose saved state is the same problem (Qobuz's rejected login) takes the headline instead of
  repeating it; every line keeps the mark's 16 px gutter (the mockup's lines started at the card edge under an
  indented title); Sign out sits at the end of the login's line and the menu button reads "Another browser ▾"
  (at the 320 px panel "Check again · Use another browser ▾ · Sign out" wrapped onto three lines: measured at
  248 px card width); the Qobuz link reads "Google, Apple or Facebook account?" in both forms (the spec's "I sign
  in to Qobuz with Google, Apple or Facebook" is wider than the 320 px panel's card and links don't wrap); Qobuz's
  Sign in stays on with empty fields and the flow answers "Type your e-mail and password." (a disabled filled
  button loses its fill, and the screen's one main action then reads as missing); the explanations inside a card
  are quiet wrapping lines, not Hints (a Hint is one cut line; these sit in a Surface). `ContextMenu` items gained
  `key` (plan R27: two Chrome profiles may share a name) and a right-hand `note` column ("signed in" in the
  working colour, "default browser", "needs Full Disk Access"). Seen: `base-gallery-accountpanel`,
  `base-gallery-accountpanel-menu`.

- **2026-10-22 · Settings/Setup: the source ladder (`SourceLadder`, StatusMark `none`).** One block shows what each
  login gives, in Settings (full) and Setup (`compact`), so the two pages can't drift. Why: a list of logins said
  only "signed in" or not; the user couldn't see that Qobuz decides lossless and that an account only lifts the
  songs Qobuz lacks from about 130 to about 256 kbps (spec settings-setup §1, §4). Quality is said in the quality
  colours with a `Badge` (a rung is a quality tier, so no new colour job); a SoundCloud login without confirmed Go+
  lights the Premium rung with a `warn` chip, because the engine still downloads through it (plan R26). Against the
  mockup: the badge sits beside the name only (the sub-lines were cut at 1100 with the badge's column beside them),
  the paused sub-line drops "see Download limits" (the chip says it), type on the scale (13 / 12 / 11, the mockup had
  12.5 and 11.5), the chip marks stay 16 px (a 12 px mark needs an 8 px glyph), the off sub-lines `--text-label`
  instead of the mockup's dimmer grey (4.5:1, §3), and the line stays the `Hint`'s muted colour. `StatusMark none`:
  the mockup's dashed empty circle, a neutral "nothing here" that ✓ ! ▪ couldn't say. Seen: `base-gallery-sourceladder`.

- **2026-10-21 · Library redesigned (`REDESIGNED` gains `library`).** `ListPanelFrame wide`. The header says the track
  count; the quality filter is one `Segmented` (All · Lossless · Good lossy · Weak · Fake when there is one · Upgrade
  ready), was a `ChipGroup` that wrapped at 1100. The tracks are one `Surface kind="table" grow` that fills the list
  area and scrolls inside, its column head fixed above the rows; sort headers keep their natural width (the old ones
  stretched across their columns, 27 of 36 shots failed `button`). Columns: cover + track · artist · optional ·
  length · quality · the UPGRADE slot (To-do's). More width shows Source, then Added; in All tracks Folder first, where
  a track in no playlist reads "Not in a playlist" and keeps its real quality badge (the old badge took the quality
  column's place). The cover is the row's play button (▶ on hover, ❚❚ while it plays); the keys moved behind the ⓘ in
  the column head (was a loose line at the window's bottom). The panel with nothing picked is the folder at a glance
  (the lossless share as a StatCard over the quality bar, then Upgrades ready → filters the table, On the to-do list →
  To-do), not an empty column; a picked track gets To-do's cards in To-do's order (track card · upgrade box or the
  cutoff over the spectrum · Current file with Show in Finder), and the foot holds Swap the files (filled) when the
  upgrade matches, Open in To-do for other to-dos, nothing for a lossless track. Was: a 200 px cover, facts loose on
  the background, the spectrum twice, Swap below the window at 1280. `library()`'s `summary` gained `by_quality`,
  `upgrades_ready` and `to_do` (unaffected by the search and the filter) and sort `folder`. Mockup
  `hub-mockups/design-system/library.html`; shots `library*`.
- **2026-10-21 · Surface `columns` + `scroller`, `SortHeader`, playable `Cover`.** Why: a sortable table needs a column
  head that stays while its rows scroll and lines up with their optional columns (a `list` container of the rows'
  width), and a windowed table needs the scroller; no block drew a header cell of natural width; a track in a list
  had no visible way to play it (only a double-click the page had to explain). `TrackHead` lost `stacked` (Library
  was its only user) and the outdated `--row-h` went (nothing used it). Seen: `library-*`, gallery. Later the same
  day: a Surface's rows no longer shrink (`flex-shrink: 0`). In its flex column the windowed table's spacers
  collapsed to 0, so the user's library (over 300 tracks) ended after two pages and jumped while scrolling; rows
  with a min-height had hidden it. `library-big` now fails if a spacer isn't its full height.

- **2026-10-21 · Download limits redesigned (`REDESIGNED` gains `limits`).** `ListPanelFrame`. The page answers three
  questions in order. Are my accounts okay: the services as `SelectCard`s carrying today's usage (an orange bar) and a
  `StatusMark` status (All good / N new warnings / Paused today). How far am I: two StatCards, what's left today (bar,
  where it comes from, when it resets behind ⓘ) and the backlog with its answer ("done today", "about 3 days at 60 a
  day"), then the last 14 days, each bar in its pace's risk colour, the limit dashed and, while the limit changes, the
  new limit as an orange line. Is something wrong: the warning signs as one `Surface grow` list, new ones marked NEW,
  each with when it clears and its count; **Got it** (`mark_warnings_seen`) dims them and quiets the card and the
  sidebar dot; when new signs from this week say "too fast", a row suggests a slower limit ("Try 40 a day", it only
  moves the draft). A quiet fortnight is one line. The panel is the decision: the limit with its field on a
  `RiskScale`, the verdict in the step's colour (plain words; the honest note behind ⓘ), what it does (backlog days,
  one run, "instead of …" in green when better), the extra for today as a `Segmented` (None · +5 · +10 · +20 · +40,
  was a ± stepper), and Back · **Save** (filled, always there, off until a change) in the foot. Why: the old page sat
  on SplitView (Save fell below the window at 1100), said today's usage twice, used quality colours for pace, and
  floated controls and a six-line note on the background; the user's first-mockup verdict, "a real downgrade",
  asked for a page that communicates, not one converted to the rules. Seen: `limits-*`.

- **2026-10-21 · Risk colours, `SelectCard`, `RiskScale`, `StatusMark`.** Risk becomes a second job for green, yellow
  and red (§2), scoped to Download limits through `--risk-*` tokens, because a pace has to read as safe or risky at a
  glance and grey can't. `SelectCard`: picking one service among three while seeing each one's state (a `Segmented`
  can't hold a bar and a status). `RiskScale`: the limit's steps are what the user decides between, so they get equal
  width; a linear track made "faster 61–79" a sliver. `StatusMark`: one colour-plus-shape mark for a state, shared by
  the cards, the warning rows and the verdict. Seen: `limits-*`, gallery.

- **2026-10-21 · Playlists redesigned (`REDESIGNED` gains `playlists`).** `ListPanelFrame`: header with the Spotify
  slot (the rows' "↻ read Spotify" links and the "Saved, read Spotify again" card are gone: Read Spotify lives only
  there, §4), the paste field and Add on one line, the playlist it found as a Surface card under it, then one
  `Surface grow` list of `ListRow`s: ⋮⋮ · priority · cover · folder over "Spotify name · owner" · quality bar with "N
  of M lossless" (optional column, ≥ 680 px) · tracks · switch · ⋯. Rename and Remove moved into the ⋯ menu
  (`ContextMenu`, also on right-click), so a row has one quiet action instead of ✎ and ✕. The priority rule went
  behind an ⓘ in the list's head. The panel is a `Panel` whose foot is Undo · **Save** (filled; was an outline beside
  an equal Undo). Nothing unsaved: a StatCard and the overlapping tracks as one list with a `ListSection` per playlist
  that loses them. Unsaved: every part that applies, numbers first (new downloads and days, tracks that stop
  updating), then the changed folders on one `DeltaBar` scale, then the moving tracks grouped by route
  ("Hard_Bounce → Set_04") as the panel's growing list, what stays safe as one Hint line ("Nothing is deleted · at the next sync") (the checklist behind its ⓘ). The same change shows in the main
  list under each playlist ("gets 27 more" / "gives 20 away"). Why: every playlist was a bordered box stacked in a
  scrolling column (the anchored-list rule), the panel shouted a 30 px sentence, and the user asked that a move
  shuffling many tracks across several playlists be "displayed pristinely" (mockup state "Big move", approved).
  Mockup `hub-mockups/design-system/playlists.html`; shots `playlists*`, `playlists-big-move`.
- **2026-10-21 · `DeltaBar`.** Why: the move view compares changes of very different size (+27, −3, −20) across
  folders; numbers alone don't show that at a glance (§4: a number plus a visual), and no block draws a signed value.
  Gains use the accent (the user's change), losses grey, so no quality colour gets a second meaning. Seen:
  `playlists-big-move`.

- **2026-10-21 · To-do redesigned (`REDESIGNED` gains `todo`).** `ListPanelFrame`: header, a `Segmented` filter (All ·
  rekordbox · Upgrades · Not found · Weak, the rest under More), then one `Surface grow` list holding every group as
  `ListSection`s (the user's choice, option A); Show hidden in its head. The panel is the selected to-do as a `Panel`:
  track card with Hide at the title's end for every kind, what the to-do needs (NoteCard, upgrade box, Still looking),
  the cutoff as a `StatCard` over the spectrum, Current file, Get a lossless file; the foot holds the to-do's own
  action as the one filled button (Swap / Add as new file, Done, checked in rekordbox, Find a version, Show in Finder),
  none for a lossy file (its buy links and drop zone are its actions; a filled Buy would repeat them, the user agreed).
  Why: chips wrapped at 1100, 299 to-dos stacked so Not found (56) pushed the rest off screen, and each kind hid its
  main action in a different place. Mockup `hub-mockups/design-system/todo.html`; shots `todo*`.
- **2026-10-21 · `ListSection`, `--h-section`, and the frame keeps a self-scroller's neighbours.** Why: a list of
  groups that each grow can't be stacked (the anchored-list rule), so the groups became sections of one list; the
  frame let every child shrink once one scrolled itself, and To-do's filter strip shrank to a sliver at 1100 with 299
  to-dos (`todo-big@1100`). `UpgradeCard` moved onto `Surface` (the last allowed outdated use), `TrackHead` gained
  the compact `beside` form with `action`; Library's details pick both up.

- **2026-10-21 · Dashboard and All runs redesigned (`REDESIGNED` gains `dashboard`).** List = the library (health
  `StatCard` with the quality legend, Needs you, Folders `grow`); panel = the next sync like Sync's (count and time
  StatCards, the day card, the filled Review & start in Start's place), Last runs in `fill`. All runs takes the same
  `ListPanelFrame`, so "All runs →" keeps the title where it was (issue 8: it jumped 570 px at 2560); its panel adds
  the runs up. Why: three tiles and the ready card told the Qobuz day three times, nothing was filled, and Needs you,
  Folders and the runs were rows and sentences on the background. Mockup `hub-mockups/design-system/dashboard.html`;
  shots `dashboard*`, `runs*`.
- **2026-10-21 · `Surface grow` and the shared `growFill` action.** Why: Folders and Last runs grow with the library
  (20 playlists, 30 runs) and pushed each other off screen when stacked; only ToggleGroup could fill and scroll. The
  measuring moved out of ToggleGroup into `growFill.ts`, so both behave the same (one implementation, no fork). Seen:
  `dashboard-grown` at 1100.
- **2026-10-21 · `DayBar` day mode.** The Dashboard draws the whole daily limit (used · this sync · left), not only
  this run against later; "This sync" replaces "Today" there, because beside "Used" it would read as "used today".
  Sync keeps its bar. Why: the user's choice from the mockup, and one bar replaces three tiles. Seen: `dashboard`.
- **2026-10-29 · `PageHeader`'s status line wraps instead of ending in "…".** It goes under the title, balanced, and breaks
  between words and after a "·", never before it (the block writes the separator with a no-break space in front). Why:
  To-do at 1100 lost "5 questions about your files" next to the read note; nothing the header says may be cut, and
  only a name (the title) may be shortened. The header grows by a line only where the words need it. Seen:
  `todo-same-song` at 1100, gallery PageHeader.
- **2026-10-29 · `DropZone` shows the name being added on its own line, through `MiddleText`.** "Adding…" first, then the file name, which
  breaks nowhere and gives way in its middle when it is wider than the zone (the end, ".wav", stays). Why: a name without spaces
  ("Artist_-_Title_(Extended_Mix).wav") ran out of the dashed box at 1100, and a name may be cut only in its middle. Seen:
  `todo-drop-add` at 1100.
- **2026-12-22 · The outdated blocks are gone.** `TrackRow`, `SectionLabel`, `PageStub`, `Card`, `Chip`, `ChipGroup`,
  `Tile`, `SplitView`, Button's `ghost` and the tokens only they read (`--main-w`, `--fs-big`, `--t-fast`, `--t-med`,
  `--r-input`, `--r-btn`, `--r-card`, `--bg-hover`, `--q-other-bar`) are deleted, as are four that nothing read any
  more (`--text-active`, `--risk-notice-line`, `--risk-high-bar`, `--risk-high-line`), with `outdated.ts` and its
  guard. Why: every page is redesigned, so nothing may use them and there is nothing left to guard. Seen: gallery (the
  Outdated section and `TrackRow` left it).
