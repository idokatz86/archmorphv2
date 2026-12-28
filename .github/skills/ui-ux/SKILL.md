---
name: ui-ux
description: "Design, build or review web interfaces for clarity, accessibility and speed, including canvases and AI features. Use for screens, components, forms, colour, typography, interface copy and accessibility checks."
metadata:
  last-verified: "2026-12-28"
---

# Interface design

## Before drawing

Who is it for, what are they trying to do, and what is the one thing this screen must make easy?

Make a page that people can open and react to before building. Ask what they dislike and what they admire: "I don't like it" is not a direction yet.

## Accessibility: WCAG 2.2 AA

- Everything works with a keyboard, in a sensible order.
- Focus is visible and is not hidden behind sticky bars.
- Text contrast is at least 4.5:1, or 3:1 for large text and for controls.
- Targets are at least 24 by 24 CSS pixels. Aim for 44 on touch screens.
- Anything done by dragging can also be done with a single click or tap, and with the keyboard.
- Colour is never the only signal.
- Labels stay visible. Errors are in text, next to the field.
- Motion respects `prefers-reduced-motion`.
- Use native elements before ARIA.

Some of these go further than the standard asks, because they help everyone. WCAG 3 is a working draft; keep to 2.2. Since 28 June 2025 the European Accessibility Act covers services such as online shops; very small service companies are exempt.

Automated tools find only some problems. Also try the keyboard, text at 200%, a width of 320 pixels and a screen reader.

## Speed

LCP within 2.5 s, INP within 200 ms and CLS within 0.1, at the 75th percentile of real visits. Reserve space for late content. Aim to respond to every action within 100 ms, even if only to say it has started.

## Layout and type

- One clear main action per screen. A single question is a better start than a form.
- Start an answer with one sentence that a newcomer understands. Put details after it, next to the thing they describe.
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

- Show what was observed and what was inferred, with a link to the evidence. When a model says "observed", that is its claim, not proof. Ask the person to compare.
- Do not show a confidence percentage that nothing measures.
- Stream progress in meaningful steps, with a way to stop.
- Preview changes before applying them. Undo is better than "Are you sure?".
- Make corrections quick, and keep them, also when the input is read again.
- Prefer buttons over chat when the choices are known. Test it when they are not.

## Words

Buttons say what they do ("Compare variants", not "Submit"). Use everyday language, sentence case and the same term throughout. Keep internal words such as "node" and request numbers out of sight. Never blame the user.

## Testing with people

Watch five people from the real audience do a real task, change the design, and repeat. Five is a start, not proof. Include people with disabilities. Ask "What would you do next?" and do not help.

## Sources

- [WCAG 2.2](https://www.w3.org/TR/WCAG22/)
- [Web Vitals](https://web.dev/articles/vitals)
- [Target size](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html) and [dragging](https://www.w3.org/WAI/WCAG22/Understanding/dragging-movements.html)
- [European Accessibility Act](https://commission.europa.eu/strategy-and-policy/policies/justice-and-fundamental-rights/disability/european-accessibility-act-eaa_en)
- [Testing with five users](https://www.nngroup.com/articles/why-you-only-need-to-test-with-5-users/)
- [ARIA Authoring Practices](https://www.w3.org/WAI/ARIA/apg/)
