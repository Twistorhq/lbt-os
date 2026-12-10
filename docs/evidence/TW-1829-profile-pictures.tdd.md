# TW-1829 TDD Evidence: Social profile pictures (set, change, announcement post)

Prepared by Twistor Holdings LLC

## 1. Source

Founder direction, Dec 9, 2026 (TW-1829, backend half): members
must be able to add and change profile pictures, and like
Twitter, changing your profile picture posts it — the feed
shows that you got a new profile pic. Sofia's frontend half
consumes the contract in section 3.

Base: main `ba79e07` (PR #11 `claude/social-meat-build` is
unmerged and was NOT used as a base).

## 2. Task report

Branch `dre/tw-1829-avatar-post` off main `ba79e07`. Files:

| File | Change |
|---|---|
| `backend/app/social/service.py` | Media pipeline split into `_validate_social_image` + `_store_social_image` (the `/media` upload rides both, public shape unchanged, upload rows now record `content_sha256`); `set_profile_avatar` / `clear_profile_avatar`; `_create_profile_picture_post`; `create_post` refusal now names profile picture posts as system-generated |
| `backend/app/social/router.py` | `POST /profiles/me/avatar` (multipart, the `/media` read shape), `DELETE /profiles/me/avatar`; registered with the `/profiles/me` routes before `/profiles/{user_id}` |
| `backend/app/social/models.py` | `POST_TYPES` and the `PostCreate` literal widened with `profile_picture` (accepted by the model so the service refuses it as system-generated, the celebration/recap pattern) |
| `supabase/migration_social_v8.sql` | FILE ONLY, never applied: post_type CHECK widens for `'profile_picture'`; `rsn_media_uploads.content_sha256` added. Deploy order becomes v4 → v5 → v6 → v7 → v8 → code |
| `backend/tests/test_social_avatar_tw1829.py` | 27 tests (24 build round + 3 dedupe-edge tests from Rosa's gate nit) |
| `docs/evidence/TW-1829-profile-pictures.tdd.md` | This file |

Design points the tests pin:

- One endpoint does upload + set: the bytes pass the media
  pipeline's exact validation family (extension, declared type,
  magic signature, images only, 10 MB) before anything is
  stored, and a storage outage surfaces as the unmapped
  SocialError (500-class), never a 400.
- The announcement is a system post, like a celebration: a
  member route cannot mint `profile_picture` (create_post
  refuses it), and the post itself is ordinary — metro
  visibility, the picture as its only media ref, reactions,
  comments, and repost fan-out all land on it (each proven).
- Sameness is content: upload rows record the bytes' sha256,
  and re-setting identical bytes (under any filename) stores
  nothing, writes nothing, and posts nothing. An avatar_ref
  with no pipeline row or no recorded hash cannot be proven
  the same picture, so setting over it counts as a change.
- Clearing the picture is supported and never posts; setting
  again after a clear posts again.
- Refusals: no profile yet (404 shape), unverified or banned
  member (voice gate), empty / oversize / wrong-type /
  mismatched-type / bad-signature bytes (the media upload's
  own ValidationError set).

## 3. Contract for the frontend (Sofia)

- `POST /social/profiles/me/avatar` — multipart form, field
  `file` (the `/social/media` shape). 200 with:
  `{profile: ProfileOut, avatar_changed: bool,
  announcement_post: PostOut | null}`.
  `announcement_post` is non-null exactly when `avatar_changed`
  is true.
- `DELETE /social/profiles/me/avatar` — 200 with the same
  shape; `announcement_post` is always null and
  `avatar_changed` says whether a picture had been set.
- The announcement post: `post_type: "profile_picture"`,
  `media_refs: [the new avatar_ref]`, `body: "New profile
  picture"`, `visibility: "metro"`, `group_id: null`. Render
  it as the profile-picture post; every other post field is
  the standard `_post_out` shape.
- Errors ride the router's standard mapping: 400 validation
  (bad bytes), 401 no session, 403 refused (unverified /
  banned / suspended), 404 no profile yet, 500-class on a
  storage outage.

## 4. Proof

- New suite: `tests/test_social_avatar_tw1829.py`, 27 passed.
- Full social suite (`pytest tests/ -k social`): 708 passed,
  1 skipped (681 + the 27 new; no regressions — the `/media`
  response shape is pinned unchanged by test).
- Rosa gate (TW-1829): PASS WITH NITS. Her dedupe-edge nit
  (no-pipeline-row, NULL-hash, and cross-member shapes
  untested) is closed by the 3 added tests; her remaining
  nits are named on the ticket (non-atomic set sequence,
  fenced by the v8 file-only posture; linear upload-row scan,
  fine at current scale). One coordination finding rides
  with her verdict: Sofia's ticket-side frontend contract
  expects a PUT-by-ref shape, this backend ships the POST
  multipart envelope of section 3 — the two halves must be
  reconciled before either merges.
- Router response serialization verified first-hand
  (jsonable_encoder over the set-avatar return: profile +
  announcement post encode cleanly).
- Migration v8 is a file only; nothing was applied anywhere.
  Sequencing watch for the founder's apply: PR #11 also
  drafts a file named `migration_social_v8.sql` (its video
  bucket change). Whichever lands second renumbers; the two
  files' changes are independent.
