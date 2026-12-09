# TW-1826 — Twistor Social desktop shell: evidence

Prepared by Twistor Holdings LLC

## What shipped on the branch

`sofia/tw-1826-social-desktop` (off origin/main 89dd835): a desktop
shell for the Social home surface, modeled on the three-column
layout pattern of the founder's Facebook desktop screenshot and
expressed entirely in Social's own design language (Arroz con Leche
paper, Indigo Deep, Fraunces, --soc-* tokens only).

- `SocShell.jsx` — top bar (original crescent night mark + wordmark,
  honestly inert search, hand-drawn stroke-icon center nav, the live
  notifications bell, avatar account menu) and the three-column grid.
- `SocTonightRow.jsx` — real listings with source attribution in the
  stories slot; not a stories clone.
- `SocSafetyCard.jsx` — the safety net in the right rail, where other
  products carry sponsored content.
- `SocFeedScreen.jsx` — existing sections (groups, local members,
  nights) relocated into the rails; all state and handlers untouched.
- `SocScreen.jsx` — optional `wide` variant; other surfaces unchanged.

## Proof

- Social suites: 82/82 (`src/components/social` + the feed client
  contract tests), including 5 new `SocShell.test.jsx` tests pinning
  the wordmark/nav/bell, the honest search note, the member card,
  the Tonight attribution inside the row, and the safety card.
- Full frontend suite: 286/286. Vite build clean.
- Real-Chromium member pass against the fixture preview entry
  (`social-preview.html`, production components + fixture client),
  20/20 across 1440px and 390px: three columns in order; composer
  post lands at the top of the feed; bell badge 2 clears on
  mark-all-read; rail follow flips to Following; Tonight card
  carries its attribution; search shows the not-live note; mobile
  stacks center-first with zero horizontal overflow and zero page
  errors. The only failed requests were the fixtures' deliberate
  `example.invalid` clip placeholders (environment noise, named in
  the run).

## Honest gaps named on TW-1826

- No member search endpoint exists; the search field is inert with
  a note. No member messaging surface exists; no messages
  affordance was built. Trusted-contacts management opens with the
  Safety Desk; the safety card is the entry point and claims no
  more.

## Gate

Rosa Delgado: PASS WITH NITS (verdict commented on TW-1826). The
fix round on this branch closed her actionable nits: Your nights
carries attribution, the groups section renders an honest empty
state (so the #soc-groups anchor always lands), the orphaned
nightsTitle strings were removed, the pop shadow rides a token,
the search placeholder/note match the member-search scope, the
safety copy is conditional in tense, and this evidence file exists.
