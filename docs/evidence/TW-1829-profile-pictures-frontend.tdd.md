# TW-1829 profile pictures: frontend evidence

Prepared by Twistor Holdings LLC

Founder direction (Dec 9, 2026): members add and change profile
pictures, and like Twitter, a new profile picture becomes a post
in the feed. This file records the frontend half: the contract it
is built against, what was built, and the proof.

## Contract (Dre's backend, §3 of his evidence file)

The frontend first proposed a PUT/JSON save shape on the ticket;
Dre's built contract superseded it and the client was adapted to
his shape the same day (his branch `dre/tw-1829-avatar-post`,
Rosa-passed; his evidence:
`docs/evidence/TW-1829-profile-pictures.tdd.md` §3 on that
branch).

- Save: `POST /social/profiles/me/avatar`, multipart form, field
  `file` (the `/social/media` shape). One call uploads through
  the media pipeline, sets the avatar, and posts the
  announcement when the picture actually changed. 200 answers
  `{ profile: ProfileOut, avatar_changed, announcement_post }`,
  the announcement non-null exactly when the picture changed.
- Clear: `DELETE /social/profiles/me/avatar`, same envelope;
  never posts; `avatar_changed` says whether a picture was set.
- Identical bytes dedupe server-side (content hash): nothing
  stored, nothing posted. The client carries no same-picture
  guard of its own; it reflects `avatar_changed` /
  `announcement_post` from the response (the editor's
  "already your picture" note is that reflection).
- Announcement post: `post_type: 'profile_picture'`,
  `media_refs: [the new avatar ref]`, body "New profile
  picture", metro visibility; a normal post for reactions,
  comments, and reposts. Format derivation is untouched.
- Errors: 400 bad bytes, 403 unverified/banned, 404 no profile
  yet, 500-class storage outage. The client maps only the save /
  clear routes' 404 to the typed not-live result: the editor
  mounts only for a member whose `/profiles/me` read answered,
  so a 404 in the editor's reach is the route not being on the
  backend yet (it is unmerged), and the not-live note stays
  honest in every reachable state. Every other failure throws
  and surfaces as a retryable error.
- Avatar reads ride the existing profile payloads (`avatar_ref`
  on the public read, the local directory, and `/profiles/me`).

## What was built

- `SocAvatar`: the one avatar component for card bylines, the
  member card, the top bar, and the people rail. Picture where
  one exists, the initials mark where none does. `initialsOf`
  moved here from SocShell (SocShell re-exports it; no cycle).
- `SocAvatarEditor`: pick an image, preview it round-cropped as
  it will appear, save in the one multipart call. Remove rides
  the DELETE when a picture exists. Honest states: work in
  flight disables the controls, a failure is a retryable error,
  a 404 is the not-live note, an identical picture is the
  already-your-picture note, a change is the saved-and-posted
  note. Mounted on the member's own member card and in the top
  bar account menu, which is where the control lives at mobile
  widths (the member card yields there by the TW-1826 design).
  Both instances save through the screen's single handler.
- `SocPostCard`: the `profile_picture` branch renders the
  Twitter shape: "{name} updated their profile picture", the
  new picture large, the standard reaction / comment / repost /
  share row working like any post. The backend's fixed body
  ("New profile picture") is not printed a second time under
  the card's own line; any other body renders as written. The
  large picture is the announcement's image media ref, falling
  back to the author's current avatar; a non-image ref never
  renders as an img. Bylines render through SocAvatar, so a
  saved picture round-trips onto the member's cards, rails,
  and the announcement card itself. A repost of an announcement
  renders through the standard embed path.
- Clients: `updateMyAvatar` / `removeMyAvatar` on the live,
  demo, and fixture clients. The fixture backend stands in for
  the route with the documented behavior (ref derived the way
  its upload derives it, dedupe on identical bytes, profile
  moves, announcement created at the top of the feed, clear
  posts nothing). `fetchMyProfile` carries avatarRef, bio, and
  homeMetro.
- Strings en + es for every new line (parity suite green).

## Review

- Rosa gate on the first tip (5728e89, the proposed-shape
  build): APPROVE. Two nits, both closed in the adaptation
  round: the card's picture ref no longer falls back to a
  non-image media ref, and the orphan-upload concern is moot
  under the one-call contract (there is no separate upload to
  orphan). The adaptation round goes back to Rosa as a delta
  gate on the new tip.

## Proof (adaptation tip)

- `socialAvatarClient.test.js` 10/10: multipart field and path
  pinned, envelope normalized (profile, avatar_changed,
  announcement post), unchanged-picture answer, 404 typed
  not-live, 500 and off-contract 200 throw, DELETE envelope;
  fixture save / dedupe / clear behavior asserted, including
  another member's reads and the feed order.
- `SocProfilePic.test.jsx` 4/4: announcement card with line,
  large picture, full action row, and no duplicated boilerplate
  body; initials fallback kept; the full member flow pick →
  preview → save → picture on the member card → announcement
  on top → identical re-save dedupes with the honest note →
  remove clears the picture and posts nothing; a not-live save
  fakes nothing.
- Full frontend suite: 309/309 (35 files). `vite build` clean.
- Real-Chromium member pass against the fixture preview entry
  (production components; the fixture client stands in for the
  avatar route, named here because Dre's route is not on main
  yet): 19/19 at 1440px and 390px, zero page errors, re-run on
  the adapted one-call flow. Desktop: editor on the member
  card; mobile: editor in the account menu. Both widths:
  round-crop preview after pick, saved note, member card and
  top bar wearing the picture, announcement card first in the
  feed with the line, the large picture, the byline picture,
  and the action row.
