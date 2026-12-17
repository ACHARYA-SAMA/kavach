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

## Left out on purpose

Plain-English questions (needs an API key and the network; the demo must work offline). Dark mode.
