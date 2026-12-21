# UI Design Guide

This is a tool engineers open at 2 a.m. while something is broken. The UI should feel like
serious professional software: calm, dense, fast, keyboard-friendly. It must **not** look
AI-generated or template-made.

## 1. What to avoid (the "AI-generated" look)
- Purple/blue gradients, glowing borders, glassmorphism, blurred blobs in the background.
- Every element in a rounded card with a soft shadow; huge padding; giant hero headings.
- Emoji as icons; sparkle ✨ icons for anything "AI"; robot avatars.
- Generic marketing copy ("Supercharge your workflow"). Labels say exactly what things are.
- Centred layouts with too much empty space on a tool page.
- Spinners everywhere; layout jumping when data loads.
- Too many colours. Colour that doesn't carry meaning.
- Default component-library look with no adjustments.

## 2. Direction
Think of well-made engineering tools: dense tables, quiet chrome, strong typography, colour
used only for meaning. Take inspiration from that *quality level*, not from any one product's
look.

- **Calm by default, loud only when it matters.** The UI is neutral grey. Colour is reserved for
  severity, status, risk tier and live/streaming state. Sevline already follows this rule; keep it.
- **Density with breathing room.** A 13–14px base in tables and panels; clear row rhythm; 1px
  hairline borders instead of shadows.
- **Information first.** Numbers, timestamps, service names and queries are the content.
  Make them easy to scan and to copy.
- **The AI is a colleague, not a show.** Agent activity uses the same visual language as
  human activity, marked with a small, quiet "Firebreak" label and a distinct but muted accent.
  No magic effects.

## 3. Tokens
Define these as CSS variables in Tailwind 4's `@theme`. Every colour has a light and a dark
value.

**Type:**
- IBM Plex Sans for the UI (already in use).
- IBM Plex Mono for ids (`INC-12`), timestamps, PromQL, log lines, flag keys and numbers in
  tables. Use tabular figures for all numbers.
- Scale: 12 / 13 / 14 / 16 / 20 / 24. Weights 400, 500 and 600 only.

**Colour:**
- neutrals: 11 steps
- one brand accent, used sparingly: focus rings, primary button
- severity: SEV1 red, SEV2 orange, SEV3 amber, SEV4 slate
- status colours
- risk tier: tier 0 neutral, tier 1 blue, tier 2 orange or red
- live indicator
- Check contrast at WCAG AA in both themes.

**Spacing:** a 4px base scale.

**Radius:** 6px controls, 8px panels; never fully rounded except avatars and dots.

**Motion:** 120–180ms ease-out for hovers and expands. No bouncing. Respect
`prefers-reduced-motion`.

**Elevation:** borders for structure. One subtle shadow, only for floating layers (menus,
dialogs, command palette).

## 4. Layout
- **App shell:**
  - narrow left sidebar: Incidents, Evals, Replays, Settings
  - top bar: breadcrumb, search, ⌘K, theme toggle, user
- **Incident list:**
  - a stats strip on top (open by severity, postmortems owed, MTTA, MTTR, AI-assisted share)
  - a dense table: key, title, severity, status, services, commander, age, AI status
  - filters in the URL
  - `j`/`k` to move between rows and Enter to open
- **Incident detail (the main screen):**
  - Header: key, title, severity and status badges, commander, elapsed time, the
    time-in-status strip (keep it from Sevline), primary actions.
  - Left/centre: the **timeline** (human and agent events in one stream, filterable).
  - Right or tab: the **AI investigation panel**:
    - **Plan** first.
    - **Steps** as a vertical trace: agent name, what it did, duration. Each tool call is
      collapsible and shows the exact query (mono, copyable) and a compact result preview.
    - **Hypotheses:** ranked, with a confidence bar and evidence chips. Clicking a chip
      scrolls to the finding.
    - **Approval card:** shown when there is one.
    - **Cost and time meter:** at the bottom.
  - Details rail: services, links (trace, dashboard), alert payload, postmortem status.
- **Approval card:** this is the most important component, so make it unmistakable.
  - Action and params in mono.
  - Tier badge, rationale, linked evidence, blast radius, undo plan, dry-run output.
  - Buttons: Approve (tier 2 asks for confirmation that states the action) and Reject (needs a
    reason).
  - It shows who decided, and when, after the decision.
  - A 409 conflict shows Sevline's existing message and a reload button.
- **Postmortem:**
  - an editor with "accept draft"
  - a diff view between the AI draft and the human version
  - a clear note that a human must save it
- **Evals page:** a results table per scenario, headline metrics, the multi-agent vs.
  single-agent comparison, the red-team result, and the judge agreement score. Use real
  numbers from `/agent/evals/latest`.
- **Replays page:** a list of recorded incidents. Opening one plays the incident page in
  replay mode with a scrubber and speed control.

## 5. Interaction details
- **Loading:** skeletons shaped like the real content, never full-page spinners.
- **Writes:** optimistic updates where safe. Approvals are **not** optimistic; they wait for
  the server.
- **Timestamps:** relative ("3m ago") with the absolute time in a tooltip. Times are shown
  in the viewer's time zone, with UTC in the tooltip.
- **Live stream:** new steps slide in smoothly. Auto-scroll pauses when the user scrolls up,
  and a "jump to latest" pill appears.
- **Empty states:** one plain sentence plus the next action. No illustrations.
- **Errors:** inline, specific, and recoverable (keep Sevline's error codes).
- **Keyboard:** ⌘K palette (go to incident, filter, toggle theme). `?` opens the list of shortcuts.
- **Accessibility:** focus rings visible, all actions reachable by keyboard, ARIA through
  Radix-style primitives, colour never the only signal (badges also carry text).

## 6. Performance
- **Bundles:** route-level code splitting (incident detail, evals and replays are separate
  chunks). Budget: initial JS under ~200 KB gzipped.
- **Data:** TanStack Query for caching. The SSE stream updates the query cache instead of
  refetching.
- **Rendering:** virtualise long timelines and step lists (for example `@tanstack/react-virtual`).
- **Charts:** for metric sparklines in evidence, use a small fast chart library (for example
  uPlot), not a heavy one.
- **Fonts:** self-hosted, subset, `font-display: swap`.
- **Targets:** Lighthouse performance ≥ 90 on the incident list; no layout shift while loading.

## 7. Libraries (suggested; confirm current versions)
- Keep React 19, Vite, Tailwind 4, TanStack Query and React Router.
- Add:
  - Radix UI primitives (or equivalent headless, accessible components)
  - `cmdk` for the command palette
  - `lucide-react` icons at 16px, stroke 1.5
  - `@tanstack/react-virtual`
  - uPlot
  - a small diff library for the postmortem diff
- Build our own styled components on top of these, so the look is ours and not a library default.