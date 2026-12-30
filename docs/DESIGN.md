# Design system

Binventory should feel like a well-made instrument: black, flat, hairline-ruled,
with a small number of controls that say what they do. Teenage Engineering's
hardware is the reference for the parts, Sony for the type.

## The parts

Each one comes from hardware, and each has a single job.

| Part | Job | Where |
|---|---|---|
| **Display** | figures, on segment digits with the unlit ones faintly visible | `Readouts`, `Segments`, `.display` |
| **Cap** | anything you press; the hard edge below is its side, and pressing takes up the travel | `Button`, `StorageKey`, `.cap` |
| **Tab** | a card's title, solid in the card's colour like a labelled port | `CardHeader`, `.tab` |
| **Grille** | how much is in a place: one lit dot per item | `StorageKey` |
| **Letter tile** | an area, by its initial | `StorageBoard` |
| **Pictogram** | a destination: a hairline drawing with one solid part, which lights blue when selected | `common/Pictograms` |

No glows, gradients, blurs or bevels. The only shadow is a cap's solid side (and
the letter tile's offset). Text is never set in segments, only figures.

## Two colours, two meanings

| Colour | Means | Used for |
|---|---|---|
| **Blue** | places, and anything you can follow | outlines of cards about areas/containers/bins, storage keys, place names, links, focus |
| **Green** | things, and the main action | outlines of cards about items, the one primary button, checked-out markers |

A card with neither (settings, tags) gets the neutral hairline. Red is only for
errors and armed destructive buttons. Don't add a hue to tell categories apart;
use words.

A **dashed green** outline always means *checked out*: the slot is there, the
thing isn't.

## Tokens

Defined as CSS variables in `frontend/src/index.css`, exposed as Tailwind
classes in `frontend/tailwind.config.js`. Tailwind's stock palette is switched
off, so `bg-gray-800` won't compile to anything. There are no `dark:` variants:
the black and grey themes swap token values. Black is the default. A `.display`
keeps the black values in both, like the screen on a pale instrument.

| Token | Role |
|---|---|
| `bg` / `surface` / `raised` | page / card / hover and selected |
| `line` | hairlines that only divide |
| `control` | outlines of things you operate (3:1 or better against the page) |
| `ink` / `muted` | text / secondary text |
| `blue`, `green` | outlines and fills |
| `blue-ink`, `green-ink` | the same colours tuned to be readable as text |
| `green-side` | the side of a green cap |
| `danger` | errors, destructive actions |

## Type

Hanken Grotesk, bundled with the app (no external font requests). It stands in
for Sony's SST, which is a licensed typeface.

- `text-page` and `text-title` are thin (300; dialog titles 400). `text-figure`
  300 is for the count on a key. Body is 400/500. Nothing bolder than 500.
- `text-label` (13px) is the smallest size.
- Labels, navigation and buttons are lowercase. Sentences are written normally.
  Whatever the user typed is never re-cased.

## Components

Import from `frontend/src/components/ui`.

- `Button`, `ButtonLink`, `IconButton`: one `primary` per view or dialog.
- `ConfirmButton`: destructive actions take two presses on the same button.
- `Card` (`tone="blue" | "green"`), `CardHeader`
- `Readouts`: a page's figures on one display. Use it instead of separate stat
  cards. Children become a line along the bottom, for something that needs doing.
- `TextField`, `Field`, and the `.input` class for selects and textareas
- `Modal`, `PageHeader`, `EmptyState`, `ErrorState`, `SkeletonRows`
- `useToast()` for results that outlive the thing that caused them. Errors in a
  form belong in the form.

`StorageKey` / `StorageBoard` (`components/locations`) draw places as keys. Each
lit dot is one item. When the fullest place on a board has more than 24, a dot
stands for 2, 5, 10, 20... items instead (`itemsPerDot`); every key on the board
shares that scale and `DotScale` states it. The count is always printed too.

## Overlays are URLs

The item panel (`?item=12`) and the new-item form (`?new=1&area=Garage`) open
over whatever page you're on. Build those links with `useOverlayLinks()`.
