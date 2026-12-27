---
name: ui-ux
description: "Design, build or review web interfaces for clarity, accessibility and speed, including canvases and AI features. Use for screens, components, forms, colour, typography, interface copy and accessibility checks."
metadata:
  last-verified: "2026-12-27"
---

# Interface design

## Before drawing

Who is it for, what are they trying to do, and what is the one thing this screen must make easy?

## Accessibility: WCAG 2.2 AA

- Everything works with a keyboard, in a sensible order.
- Focus is visible and is not hidden behind sticky bars.
- Text contrast is at least 4.5:1, or 3:1 for large text and for controls.
- Targets are at least 24 by 24 CSS pixels. Aim for 44 on touch screens.
- Anything done by dragging can also be done with a click or key.
- Colour is never the only signal.
- Labels stay visible. Errors are in text, next to the field.
- Motion respects `prefers-reduced-motion`.
- Use native elements before ARIA.

Automated tools find only some problems. Also try the keyboard, 200% zoom and a screen reader.

## Speed

LCP within 2.5 s, INP within 200 ms and CLS within 0.1, at the 75th percentile of real visits. Reserve space for late content. Respond to every action within 100 ms, even if only to say it has started.

## Layout and type

- One clear main action per screen.
- A small spacing scale, such as 4, 8, 12, 16, 24, 32.
- Two or three text sizes do most of the work. Keep lines to about 70 characters.
- Define colours by role (surface, text, accent, danger) so that light and dark themes both work.
- Let content choose the breakpoints. Test at 320 pixels wide.

## Every state

Empty (say what to do), loading, partial, error (what happened and what next), success, no permission, very long content.

## Graphs and canvases

- Offer the same content as a list or table.
- Arrow keys move between nodes. Announce the selection.
- Zoom to fit, search and undo are essential.
- Reduce detail when zoomed out, and group before the picture becomes a tangle.
- When comparing versions, mark added, removed and changed with a shape or label as well as colour.

## AI features

- Show what was observed and what was inferred, with a link to the evidence.
- Stream progress in meaningful steps, with a way to stop.
- Preview changes before applying them. Undo is better than "Are you sure?".
- Make corrections quick, and keep them.
- Prefer buttons and forms over chat when the choices are known.

## Words

Buttons say what they do ("Compare variants", not "Submit"). Use everyday language, sentence case and the same term throughout. Never blame the user.

## Sources

- [WCAG 2.2](https://www.w3.org/TR/WCAG22/)
- [Web Vitals](https://web.dev/articles/vitals)
- [ARIA Authoring Practices](https://www.w3.org/WAI/ARIA/apg/)
