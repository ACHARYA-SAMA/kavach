# Kavach v3: the Masking Machine

Bold flat-colour cartoon with a professional working surface. Follows the owner's references (isometric robots, ribbons and
pipes, heavy clean type) with our own subject.

## Idea

The picture is the product. Cards ride a belt into **Dhaal** (ढाल, shield), a giant robot. A marker as tall as a person paints over
the private part. Three pipes carry out three versions, in three colours, to three people. A burglar watches the belt.

The three colours are the thread through everything: pipe, ribbon, badge, page. Change badge and the whole page changes colour,
because you are now seeing a different version of the same data.

## Parts

| | |
|---|---|
| Ink | `#1B1238`, 2.5px lines, flat ledges under the things you can press |
| Badges | Admin `#7FA7FF`, Support `#FFA14F`, Analyst `#FF93C3`; as text `#1F57D6`, `#B34700`, `#A01F73` (pass the dataviz validator on all pairs) |
| Scenery | rani pink `#FF9CCB`, marigold `#FFC02E`, peacock `#19B5A5`, red `#F2495C` |
| Type | Baloo 2 for headlines (it draws कवच too), Figtree to read, Spline Sans Mono for SQL and values; all self-hosted |

## How each rule looks

| Rule | Drawing | Screen reader says |
|---|---|---|
| partial | the hidden characters on a strip of badge colour that still reads `XXXX` | "card number, partly hidden, shows 4111 1924" |
| hashed | a ticket stub | "card number, hashed to token tok_…" |
| redacted | a black bar naming what was there | "redacted phone number" |
| range | a marigold label | "amount, shown as range ₹1L–5L" |

The strip keeps the X's on purpose: judges check for `4111-XXXX-XXXX-1111`.

## Illustrations

`frontend/art` is a small isometric kit (blocks, rods, balls, things drawn on faces) in three tones per solid. `machine.mjs` has about
770 shapes; `spots.mjs` has one picture per page: a counter, a filing cabinet under a magnifier, a lever desk, a key under glass, a
ledger and stamp, a vault. Motion lives inside the SVGs and stops under `prefers-reduced-motion`.

## Fixed after a first-time-judge walkthrough

PAN and Aadhaar visible without scrolling; tags shown as their codes; partial, hashed and redacted instead of our own slang; the
database named in every answer and always in the top bar; "rows stored are unchanged" under every answer; a purpose says what it
hides even when the question has none of it; oddness points in their own column; attacks end with the seals re-read.

## The front door

The first screen is a cloth: the bank, masked. Rani pink printed with rows of masked values (`4111-XXXX-XXXX-1924`,
`tok_…`, `[PHONE]`), the Kavach wordmark in thick ink, a marigold sticker that says "Grab the cloth and pull", the three badge
ribbons and a dotted tear line. It hangs from red thumbtacks.

It is a real cloth (Verlet points in 3D, WebGL2), drawn the Kavach way: flat cel tones in three steps, the back of the fabric a
deeper pink, ink where a fold turns away, and an ink outline along every edge, including every edge that tears. Pull hard and
it tears where the strain is; tear enough, press "Let it drop" or any key, and the pins pop and it falls with a twist. Behind it
is the sign-in desk: Admin or temporary password, Dhaal reacting to what you type, six code boxes, a ring counting down the
30 seconds a code lives, and a QR code that prints itself line by line under a scanning beam. Without WebGL2, or with reduced motion, there is no cloth.

## Motion

One file, `styles/motion.css`, inside `prefers-reduced-motion: no-preference`; with reduced motion nothing moves
(`scripts/audit.json` checks 0 running animations). Only transform, translate, rotate, scale, opacity and clip-path move.

- Switching between the people signed in on a device floods the page with the new colour, a circle growing out of the badge
  pressed (View Transitions).
- Pages arrive: title, then words, then the picture tumbling in and drifting; cards and lists rise in a short stagger.
- Dhaal breathes; speech bubbles pop; notices slide in, blocks shake, approvals thump; stamps land like stamps.
- While a question runs, the pipeline gauges bounce in turn. Answer rows slide in; masks paint over left to right.
- Bars grow from zero; the break-glass clock wiggles; ribbons on the front page carry light along them; the five pipeline
  gauges on the front page pulse in order with stripes flowing between them; badges sway on their lanyards.

## Left out on purpose

Plain-English questions (needs an API key and the network; the demo must work offline). Dark mode.
