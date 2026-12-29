# Design

**[studio.html](studio.html) is the reference for how Archmorph looks.** Download it and open it in a browser. It has five scenes: `#start`, `#canvas`, `#test`, `#result` and `#phone`. Where this page and the reference differ, this page wins.

It is a picture made of HTML, not product code. Take its colours, sizes, words and layout. Do not copy its markup.

## The idea

People should feel that they are looking at their system, not filling in a form.

1. **One question to start.** A single box takes Terraform, words or a picture, and works out which it is.
2. **The system fills the screen.** Tools float at the edges and open only when they are needed.
3. **Answers are sentences.** "If Orders goes down, 3 of 6 parts stop" comes first. Details come after, next to the parts they describe.

The feeling is warm, light and calm. White space is part of the design.

## Rules

- **One main button on each screen**, in the primary colour.
- **At most one panel is open.** Opening another closes it. The canvas moves so that a panel never covers the parts it talks about.
- **Say it in everyday words.** People see "part", "needs", "stops" and "Azure Container Apps". They never see "node", "graph", "morph", "evidence", request IDs or `aws_ecs_service` unless they open the details.
- **Do not show what is normal.** No label on a connection that was read directly. A dashed line means it was inferred. A tag appears on a part only when there is something to say.
- **Colour never works alone.** Each state also has a word and an icon.
- **Show the limits.** "What this does not check" is always one click away from an answer. An unknown is called unknown.
- **Undo instead of asking.** Ask only before work would be lost.

## Colours

| Role | Light | Used for |
|---|---|---|
| canvas | `#faf8f4` | Background, with dots in `#e2dccf` |
| surface | `#ffffff` | Cards and panels, border `#e8e2d7` |
| ink / muted | `#1f2430` / `#5b6170` | Text |
| primary / soft | `#2457d6` / `#e9effe` | Main button, selection |
| danger / soft | `#b92d1a` / `#fdebe7` | Stops, unsafe |
| warning / soft | `#855300` / `#fff1d1` | Needs attention |
| good / soft | `#186c43` / `#e3f4ea` | Fine |
| connection | `#857c6b` | Lines between parts |

A part that is not a known cloud service has a coloured tile with an icon for the kind of job it does. The kind comes from the catalog's capability, never from the name.

| Kind | Tile / icon | Capabilities |
|---|---|---|
| Runs things | `#ffe8d1` / `#9a4a08` | Containers, functions, virtual machines, Kubernetes |
| Keeps data | `#d9edfd` / `#0b5891` | Databases, storage, caches, warehouses, logs |
| Passes messages | `#ebe4ff` / `#5a3bc0` | Queues, topics, streams |
| Connects | `#daf2ea` / `#0d6450` | Load balancers, CDN, API gateways, networks, DNS |
| Protects | `#ffe1e6` / `#a81c3c` | Secrets, keys, identities, firewalls |
| Unknown or other | `#eceae4` / `#5b6170` | Everything else |

Dark mode uses the same roles with a warm dark canvas (`#1b1a17`) and surface (`#26241f`). Light is the default for everyone, also on a dark device. "Dark mode" is a switch in the menu, remembered in this browser; it sets `data-theme="dark"` on `html`.

## Type, shape and size

- **Figtree** (variable), from `@fontsource-variable/figtree`, served by us. Sizes: 44 for the first question, 22 for an answer, 16 for text and names, 13.5 for the service under a name. No letter-spaced capitals.
- Corners: 24 for the start box, 16 to 18 for cards and panels, 12 for buttons. One soft shadow.
- Spacing: 4, 8, 12, 16, 24, 32. Buttons are at least 44 high.
- A part is 224 by 80 at 100%. The first view never goes below 70%, so that names stay readable. A large system starts zoomed in on its first parts, and "fit to screen" shows it all.
- A cloud service has its real product icon, 40 pixels, never cropped, recoloured or distorted, with the product name beside it. The files and their terms are in [web/public/icons](../../web/public/icons/README.md). Everything else has an icon from `lucide-react`: buttons, messages, parts that are not in the catalog, and the parts that Archmorph adds for AI agents.
- Movement is short (150 to 200 ms) and explains something: a panel slides in, the parts change when moving to another cloud. It is off with `prefers-reduced-motion`.

## On a phone

The panel becomes a sheet at the bottom, at most 58% high. The canvas fits into the space above it. Search moves into the menu, and Save too.

## Licences

Figtree: SIL Open Font License 1.1. Lucide: ISC. Both are embedded in `studio.html`.
