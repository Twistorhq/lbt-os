# TW-1829 profile pictures: frontend evidence

Prepared by Twistor Holdings LLC

Founder direction (Dec 9, 2026): members add and change profile
pictures, and like Twitter, a new profile picture becomes a post
in the feed. This file records the frontend half: the contract it
is built against, what was built, and the proof.

## Contract (documented on TW-1829 for the backend round)

- Upload rides the existing live `POST /social/media`: file in,
  `{ ref }` out. No change.
- Save: `PUT /social/profiles/me/avatar` with `{ avatar_ref }`.
  Success returns the member's own profile in the public profile
  shape. Server side effects: sets `rsn_profiles.avatar_ref` and
  creates the announcement post. Until the route lands, the
  client maps its 404 to a typed NOT_LIVE result and the editor
  says profile pictures are not live yet; it never fakes a save.
  The path is isolated in one constant (`AVATAR_PATH`) so a
  backend naming change is a one-line client change.
- Announcement post: `post_type: 'profile_picture'` (the
  established discriminator beside 'celebration' and
  'event_recap'), `media_refs: [the new avatar ref]`. Format
  derivation is untouched.
- Avatar reads ride the existing profile payloads (`avatar_ref`
  on the public read, the local directory, and `/profiles/me`).

## What was built

- `SocAvatar`: the one avatar component for card bylines, the
  member card, the top bar, and the people rail. Picture where
  one exists, the initials mark where none does. `initialsOf`
  moved here from SocShell (SocShell re-exports it; no cycle).
- `SocAvatarEditor`: pick an image, preview it round-cropped as
  it will appear, save through upload + the avatar contract.
  Honest states: saving disables the controls, a failure is a
  retryable error, a 404 from the save route is the not-live
  note. Mounted on the member's own member card and in the top
  bar account menu, which is where the control lives at mobile
  widths (the member card yields there by the TW-1826 design).
- `SocPostCard`: the `profile_picture` branch renders the
  Twitter shape: "{name} updated their profile picture", the
  new picture large, the standard reaction / comment / repost /
  share row working like any post. Bylines render through
  SocAvatar, so a saved picture round-trips onto the member's
  cards, rails, and the announcement card itself.
- Clients: `updateMyAvatar` on the live, demo, and fixture
  clients. The fixture backend stands in for the route with the
  documented side effects (profile moves, announcement post
  created at the top of the feed). `fetchMyProfile` now carries
  avatarRef, bio, and homeMetro.
- Strings en + es for every new line (parity suite green).

## Proof

- New tests: `socialAvatarClient.test.js` 6/6 (path and payload
  pinned, 404 typed not-live, 500 and off-contract 200 throw;
  fixture side effects asserted in another member's reads and in
  the feed order). `SocProfilePic.test.jsx` 4/4 (announcement
  card with line, large picture, and full action row; initials
  fallback kept; the full member flow pick → preview → save →
  picture on the member card → announcement on top; a not-live
  save fakes nothing).
- Social-area suites after the build: 10 files, 101/101.
  Full frontend suite: 305/305 (35 files) and `vite build`
  clean, run before the account-menu mount; the mount touches
  only SocShell and SocFeedScreen, both re-run green inside the
  101 above (SocShell 5/5, SocProfilePic 4/4 included).
- Real-Chromium member pass against the fixture preview entry
  (production components; the fixture client stands in for the
  avatar route, named here because Dre's route is not on main
  yet): 19/19 at 1440px and 390px, zero page errors. Desktop:
  editor on the member card; mobile: editor in the account menu.
  Both widths: round-crop preview after pick, saved note, member
  card and top bar wearing the picture, announcement card first
  in the feed with the line, the large picture, the byline
  picture, and the action row.
