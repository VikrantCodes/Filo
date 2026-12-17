# Filo — Design notes

## The base theme

Filo's visual identity came from a Figma file with five MacBook frames. The
original palette is preserved exactly:

| Token | Value | Used for |
|---|---|---|
| `--grad-start` | `#DDF1FA` | sky blue end of the pastel gradient |
| `--grad-end` | `#F7DDF5` | soft lavender end of the pastel gradient |
| `--blue` | `#1D39D8` | primary buttons, accents, the logo mark |
| `--blue-hover` | `#2563EB` | button hover |
| `--charcoal` | `#1E1E1E` | the "Filo" wordmark |
| `--dark-a/b/c` | `#0F172A` → `#1E1B4B` → `#2E1065` | cosmic gradient, processing screen |
| `--chat-a/b/c` | `#18181B` → `#1E1B4B` → `#2D1B36` | chat gradient |

Everything else was layered on top without disturbing those values.

## Type

The original design used Playfair Display for the wordmark and Inter for UI.
Both were loaded from Google Fonts, which quietly broke the "offline" promise
— every page load reached out to `fonts.googleapis.com`.

They are now local stacks, declared as tokens in `style.css`:

```css
--font-display: "Iowan Old Style", "Palatino Linotype", Palatino, Georgia,
                "Times New Roman", serif;
--font-ui: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica,
           Arial, sans-serif;
--font-mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas,
             "Liberation Mono", monospace;
```

On macOS the first entry is a high-quality old-style serif that reads very
close to Playfair, and the UI stack is the native system face. No request
leaves the machine.

> The `<link>` to Google Fonts was still sitting in `templates/index.html`
> long after this decision was written down here, so the page kept fetching
> three webfont files on every load. The stylesheet was switched to the
> tokens above and the `<link>` tags were removed from the served template;
> `base.html` had already been clean. `tests/audit_structure.py` and
> `tests/crawl_ui.py` now fail the run if any external origin is contacted.

## Light and dark

Both themes are defined as token sets on `html[data-theme]`. Components never
reference a raw colour; they read a semantic token (`--surface`,
`--text-muted`, `--bubble-ai-bg`), so switching the theme re-colours the
whole app without extra rules.

The theme is applied by a small inline script in `<head>` before first paint,
reading `localStorage` and falling back to `prefers-color-scheme`. Without
that, a dark-mode user sees a white flash on every navigation.

The chat header's outline buttons use `--chat-input-text` rather than a fixed
white — the first version hard-coded near-white text and was unreadable in
light mode.

## The 3D layer

The shared backdrop behind every screen is a `.scene` element holding three
blurred gradient orbs, a perspective grid and a vignette.

The one thing that makes or not make this work is stacking order. The scene
and the per-screen background gradients were both at `z-index: 0`, so the
later-in-DOM gradients painted over the orbs and the 3D layer was invisible.
The fix is two parts:

1. The screen gradients are **translucent** — they use
   `color-mix(in srgb, var(--hero-grad-start) 82%, transparent)` so the scene
   shows through.
2. Cards sit above them with `z-index: 1` and a backdrop blur, which gives
   the glassmorphic look from the original frames.

Cards also get a subtle `translateZ` and a hover lift, and the grid is
rotated on the X axis with `transform-origin: 50% 100%` so it recedes toward
a horizon.

## The five original screens, plus one

1. **Landing** — pastel gradient, glass card, serif "Filo", `START`.
2. **Create workspace** — name field, drag-and-drop zone, `NEXT`.
3. **Processing** — cosmic gradient, spinner, live step checklist, progress bar.
4. **Subject hub** — saved subjects as cards with abbreviation and name.
5. **Chat** — dark gradient, streamed answers, citations, model picker.
6. **Document representation** — added later: shows how each file was parsed,
   how many chunks it produced, which pages were extracted, and any warnings.

## Code highlighting

Code in an answer arrives as a fenced block, and is rendered with a small
highlighter rather than a full parser.

Two things had to be right for that to work:

**1. The code must survive the pipeline.** The chunker used to collapse every
run of whitespace into a single space, which turned

```python
def fib(n):
    # base case
    return n if n < 2 else 5
```

into a single line. Both the parser and the indexer now squeeze only the
*interior* whitespace of a line and leave the leading indentation alone. The
chunker also refuses to cut through a fenced block: if one straddles the
boundary, the chunk ends after the fence so the block stays whole.

**2. The highlighter must not corrupt the code.** Two separate bugs lived
here.

The first version wrapped each match in a `<span>` and left a placeholder
behind — then the *number* pattern matched the digits inside that
placeholder and the markers leaked into the visible text. The highlighter is
now a single pass over one combined pattern, so no pattern can ever match
text inside markup it just produced.

The second was subtler: the Markdown renderer escaped the whole document
first and then the highlighter escaped the code block *again*. `n < 2` was
rendered as the literal text `n < 2`. The renderer now pulls fenced
blocks out of the **raw** source first, highlights and escapes each segment
exactly once, and renders the surrounding prose separately.

Each token colour is tuned per theme:

| Token | Light | Dark |
|---|---|---|
| keyword | `#7C3AED` | `#C4B5FD` |
| string | `#047857` | `#6EE7B7` |
| comment | `#64748B` | `#64748B` |
| number | `#B45309` | `#FCD34D` |

The code background is **opaque** in both themes. A translucent one changes
with whatever is behind it, which made the contrast measurement
unreliable.

## The conversation column

The chat is a centred column, 900px wide, capped so a line never runs the
full width of a display. The avatar sits *beside* the bubble — an earlier
version stacked it on top, which made the thread read as a jumbled pile —
and the citation panel spans underneath, aligned with the bubble.

A code block fills its bubble rather than shrinking to its longest line,
and scrolls horizontally if the code is genuinely wider.

## The document screen

The document representation screen answers "what did Filo actually make of
my file?" in three layers:

1. **Index summary** — files parsed, sections extracted, chunks embedded,
   characters indexed, and the embedding backend in use.
2. **Per file** — the detected format, the section count, the chunk count,
   the character count, and whatever the parser learned about it (language,
   sheet count, row count, OCR status).
3. **Section map** — one bar per section, sized by how much text it
   produced, with its chunk count. Expanding it shows the exact text that
   was indexed.

The screen is cross-checked against `index.json` in the test suite, so the
representation cannot drift from what was really stored.

## Motion

- Screens fade and lift in on entry (`screen-in`, 0.42s).
- Orbs drift on long, offset cycles (24s / 28s / 34s) so the backdrop never
  visibly loops.
- The indexing spinner has a second expanding ring for depth.
- Chat messages fade up as they are appended.
- The cursor on a streaming answer blinks while tokens arrive.

`prefers-reduced-motion` is respected — all decorative animation stops.

## Accessibility

- The message list is a `role="log"` with `aria-live="polite"`, so a
  streamed answer is announced.
- The indexing bar is a `role="progressbar"` with live value attributes.
- Step status changes are announced through `aria-live="polite"`.
- The delete button on a subject card is revealed on `:focus-within`, not
  only on hover.
- Every icon-only control has an accessible name.
