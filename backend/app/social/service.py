"""TW-650/TW-660 Twistor Social: service layer.

Phase 4 core loop (TW-660) is implemented here: groups, events,
recurring series, RSVPs, and the location reveal, over the merged
rsn_ schema (TW-650), plus the member-facing read of the TW-651 gold
events index. TW-673 adds the Phase 5 safety check-in loop below
(geo arrival, encounter confirms, welfare checks, write-ups, and
the standing recompute). TW-941 adds the feed (posts, comments,
reactions, celebrations), the rewards read (tier + progress from
the same projection), and report intake into rsn_reports (the
safety queue the TW-940 Safety Desk triages). Profiles remain a
later Phase 4 slice.

Contracts (from the TW-650 skeleton, unchanged):

- db is the Supabase client (app.database.get_db), service role only;
  every table is RLS deny-all to anything else.
- user_id always comes from the verified Identity token, never from
  a request body.
- reads are viewer-relative: get_group / get_event / get_series /
  get_listing take the viewer's user_id because the band filter
  (spec Section 5.9), audience scope, and block checks that make a
  read legal are all computed against a specific viewer.

Cross-cutting enforcement (TW-660 brief, spec Sections 5.9-5.11):

- Member context is resolved per request from the verify service's
  own tables: vfy_verification_states (status + tier) and
  vfy_age_attestations (band, via the identity anchor) are what RSN
  reads; RSN never touches bronze document data. Standing and the
  safety band come from rsn_trust_scores (the trust job's output;
  absent a row, a member reads as Verified / good standing).
- Voice: every write requires a passed T2 verdict plus a live band
  attestation. T1 (vouches and history) unlocks nothing (spec
  Section 11). An unverified account is the ghost town: read-only
  skeleton surfaces, and every write refused at this layer. Token
  scope minting is Identity-side; this per-request re-check is the
  enforcement that binds until scopes land, and it is also what
  makes a revocation or ban land immediately (spec Section 5.11).
- Band invisibility is fail-closed and applied before any count or
  page is produced: under-band and (for non-top-band members)
  unrated content does not exist on member surfaces, and a shared
  link to it answers the same NotFoundError as a target that was
  never there.
- The exact location lives only in rsn_event_locations (bronze) and
  leaves this layer only through reveal_event_location, which checks
  the full Section 8 condition set at request time and logs every
  successful reveal to rsn_location_reveals. No list or detail
  payload ever carries an address, coordinates, or arrival
  instructions.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from dateutil.rrule import rrulestr

from . import channel_directory, models, rewards, safety

log = logging.getLogger(__name__)

_PHASE_5 = "Phase 5 (tasks.md items 19-23)"
_PHASE_6 = "Phase 6 (tasks.md items 24-27)"


def _todo(phase: str) -> NotImplementedError:
    return NotImplementedError(f"TW-650 skeleton: implemented in {phase}")


# ---------------------------------------------------------------------------
# Errors. The router maps these: NotFoundError is the standard
# restricted shell (Section 5.9: an invisible target answers exactly
# like a nonexistent one), ForbiddenError is an entitlement refusal
# the caller may know about, ConflictError is a state conflict.
# ---------------------------------------------------------------------------


class SocialError(Exception):
    """Base class for service-layer refusals."""


class NotFoundError(SocialError):
    def __init__(self, detail: str = "not found"):
        super().__init__(detail)


class ForbiddenError(SocialError):
    pass


class ConflictError(SocialError):
    pass


class ValidationError(SocialError):
    """A member-supplied payload failed content validation (the
    media upload's type / signature / size checks, TW-1823). The
    router maps it to 400; it is a refusal of the bytes, not of
    the member."""


# ---------------------------------------------------------------------------
# Constants (spec Sections 5.8-5.10, 7.5, 7.7; reward catalog values)
# ---------------------------------------------------------------------------

BAND_RANK = {"under_16": 0, "age_16_17": 1, "age_18_20": 2, "age_21_plus": 3}
MIN_BAND_RANK = {"age_16_plus": 1, "age_18_plus": 2, "age_21_plus": 3}
BAND_LABEL = {"age_16_plus": "16+", "age_18_plus": "18+", "age_21_plus": "21+"}
STANDING_RANK = {
    "verified": 0,
    "regular": 1,
    "fixture": 2,
    "pillar": 3,
    "keyholder": 4,
}
# Host capacity by standing (Section 7.7): below Fixture 12, Fixture
# 25, Pillar 50, Keyholder 100.
HOST_CAPACITY = {
    "verified": 12,
    "regular": 12,
    "fixture": 25,
    "pillar": 50,
    "keyholder": 100,
}
# RSVP early-access waves (Section 7.7 + reward catalog): how long
# before the general opening (rsn_events.rsvp_opens_at, TW-661) each
# standing tier may RSVP. Verified is the general opening itself.
RSVP_WAVE_EARLY_ACCESS = {
    "verified": timedelta(hours=0),
    "regular": timedelta(hours=12),
    "fixture": timedelta(hours=24),
    "pillar": timedelta(hours=48),
    "keyholder": timedelta(hours=72),
}
# Waitlist promotion order (Section 7.5): band, then RSVP time.
TRUST_BAND_PROMOTION_ORDER = {
    "trusted": 0,
    "good_standing": 1,
    "watch": 2,
    "restricted": 3,
}
HOSTING_BANDS = ("trusted", "good_standing")
VENUE_REVEAL_WINDOW = timedelta(hours=48)
HOME_REVEAL_WINDOW = timedelta(hours=3)
SERIES_HORIZON_DAYS = 28
# rsn_event_series carries no default-duration column; a materialized
# instance runs two hours unless a later schema slice says otherwise
# (flagged in the TW-660 evidence doc).
SERIES_INSTANCE_DURATION = timedelta(hours=2)


# ---------------------------------------------------------------------------
# Clock + row plumbing. The service speaks the small fluent subset of
# the Supabase client that the whole codebase uses; timestamps are
# normalized on read because the real client returns ISO strings.
# ---------------------------------------------------------------------------


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _resolve_now(now: datetime | None) -> datetime:
    return now if now is not None else _utcnow()


def _parse_ts(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _iso(value) -> str | None:
    parsed = _parse_ts(value)
    return parsed.isoformat() if parsed else None


def _fetch(db, table: str, **filters) -> list[dict]:
    query = db.table(table).select("*")
    for col, val in filters.items():
        query = query.eq(col, val)
    return query.execute().data or []


def _fetch_one(db, table: str, **filters) -> dict | None:
    rows = _fetch(db, table, **filters)
    return rows[0] if rows else None


def _insert(db, table: str, row: dict) -> dict:
    data = db.table(table).insert(row).execute().data
    return data[0] if data else row


def _update_by_id(db, table: str, row_id, patch: dict) -> dict | None:
    data = db.table(table).update(patch).eq("id", str(row_id)).execute().data
    return data[0] if data else None


def _delete_by_id(db, table: str, row_id) -> None:
    db.table(table).delete().eq("id", str(row_id)).execute()


# ---------------------------------------------------------------------------
# Member context: the per-request resolution every rule reads from.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MemberContext:
    user_id: str
    verified: bool
    tier: int
    band: str | None
    standing_tier: str
    trust_band: str
    banned: bool
    anchor_hash: str | None
    # TW-940 Safety Desk enforcement state, resolved from active
    # rsn_sanctions rows for this user (see the Safety Desk section).
    suspended: bool = False
    suspended_until: datetime | None = None
    restricted: bool = False
    # TW-945 item 3: group-scope bans, resolved from active
    # rsn_bans rows for this identity anchor. A group ban binds
    # only the named group; it is never a platform ban.
    group_banned_ids: frozenset[str] = frozenset()

    def is_group_banned(self, group_id) -> bool:
        return str(group_id) in self.group_banned_ids

    @property
    def band_rank(self) -> int:
        return BAND_RANK.get(self.band or "", 0)

    @property
    def can_write(self) -> bool:
        """Voice (Sections 5.10-5.11): a passed T2 verdict. The band
        gate is applied separately by _require_voice, because a
        verified member whose attestation is gone has a verdict
        record but nothing a gate may lawfully read."""
        return (
            self.verified and self.tier >= 2 and not self.banned and not self.suspended
        )

    @property
    def is_skeleton(self) -> bool:
        """Skeleton viewers (the ghost town) are everyone without
        voice, plus anyone with no live band attestation: Section
        5.9 puts a member with no attestation in the ghost town
        whatever their self-attested age."""
        return not self.can_write or self.band_rank == 0


def _live_band(attestations: list[dict]) -> str | None:
    """Resolve the one live age band deterministically.

    The verify schema keys attestations by anchor, so a single live
    row is the contract. If an engine fault ever leaves two, the
    newest band_as_of governs (computed_at breaks that tie), never
    storage order: a safety input must not depend on which row a
    query happened to return first. Two live rows tied on both
    timestamps with different bands are ambiguous and fail closed
    to no band."""
    if not attestations:
        return None

    def _key(row: dict) -> tuple[str, str]:
        return (
            str(row.get("band_as_of") or ""),
            str(row.get("computed_at") or ""),
        )

    ordered = sorted(attestations, key=_key, reverse=True)
    top = ordered[0]
    for other in ordered[1:]:
        if _key(other) == _key(top) and other.get("band") != top.get("band"):
            return None
    return top.get("band")


def get_member_context(
    db, user_id: UUID | str, *, now: datetime | None = None
) -> MemberContext:
    uid = str(user_id)
    verified = False
    tier = 0
    band = None
    anchor = None
    banned = False
    group_banned_ids: set[str] = set()
    state = _fetch_one(db, "vfy_verification_states", user_id=uid)
    if state is not None:
        anchor = state.get("identity_anchor_hash")
        tier = int(state.get("current_tier") or 0)
        verified = state.get("status") == "verified"
        if anchor:
            attestations = (
                db.table("vfy_age_attestations")
                .select("*")
                .eq("identity_anchor_hash", anchor)
                .is_("superseded_at", "null")
                .execute()
                .data
                or []
            )
            if attestations:
                band = _live_band(attestations)
            anchor_row = _fetch_one(db, "vfy_identity_anchors", anchor_hash=anchor)
            if anchor_row is not None and anchor_row.get("is_banned"):
                banned = True
            for ban in _fetch(db, "rsn_bans", identity_anchor_hash=anchor):
                if ban.get("lifted_at") is not None:
                    continue
                if ban.get("scope") == "platform":
                    banned = True
                elif ban.get("scope") == "group" and ban.get("group_id"):
                    group_banned_ids.add(str(ban["group_id"]))
    scores = _fetch_one(db, "rsn_trust_scores", user_id=uid)
    standing = scores.get("standing_tier") if scores else "verified"
    trust_band = scores.get("band") if scores else "good_standing"
    # TW-940: active Safety Desk sanctions bind at this layer, the
    # same place bans already bind. A suspension removes voice until
    # its expiry (an expired suspension no longer binds); a
    # restriction removes hosting / RSVP via the gates below.
    suspended = False
    suspended_until = None
    restricted = False
    now = _resolve_now(now)
    for sanction in _fetch(db, "rsn_sanctions", user_id=uid):
        if sanction.get("status") != "active":
            continue
        expires = _parse_ts(sanction.get("expires_at"))
        if expires is not None and expires <= now:
            continue
        if sanction.get("level") == "suspension":
            suspended = True
            suspended_until = expires
        elif sanction.get("level") == "restriction":
            restricted = True
    return MemberContext(
        user_id=uid,
        verified=verified,
        tier=tier,
        band=band,
        standing_tier=standing or "verified",
        trust_band=trust_band or "good_standing",
        banned=banned,
        anchor_hash=anchor,
        suspended=suspended,
        suspended_until=suspended_until,
        restricted=restricted,
        group_banned_ids=frozenset(group_banned_ids),
    )


def _require_not_banned(ctx: MemberContext) -> None:
    if ctx.banned:
        # Section 5.11: a banned identity gets less than the ghost
        # town: refusal, on reads as well as writes.
        raise ForbiddenError("account refused")


def _require_not_group_banned(ctx: MemberContext, group_id) -> None:
    # TW-945 item 3: a group-scope ban is a real refusal for that
    # group, in the same fail-closed shape as a platform ban.
    if ctx.is_group_banned(group_id):
        raise ForbiddenError("banned from this group")


def _require_voice(ctx: MemberContext) -> None:
    _require_not_banned(ctx)
    if ctx.suspended:
        raise ForbiddenError("account suspended by the safety desk")
    if not ctx.can_write:
        raise ForbiddenError(
            "verification required: speaking requires a passed T2 verification"
        )
    if ctx.band_rank == 0:
        raise ForbiddenError("no live age-band attestation")


def _require_hosting_band(ctx: MemberContext) -> None:
    # TW-940: an active safety-desk restriction removes hosting
    # outright, whatever the trust band says.
    if ctx.restricted:
        raise ForbiddenError(
            "hosting is suspended while a safety restriction is active"
        )
    # Section 7.5: watch band and below cannot host until the band
    # recovers or staff reviews.
    if ctx.trust_band not in HOSTING_BANDS:
        raise ForbiddenError(
            f"hosting is suspended while the safety band is {ctx.trust_band}"
        )


# ---------------------------------------------------------------------------
# Relationship helpers (membership, blocks, close friends, couples)
# ---------------------------------------------------------------------------


def _membership(db, group_id, user_id) -> dict | None:
    return _fetch_one(
        db, "rsn_group_memberships", group_id=str(group_id), user_id=str(user_id)
    )


def _active_member_ids(db, group_id) -> list[str]:
    rows = _fetch(db, "rsn_group_memberships", group_id=str(group_id))
    return [r["user_id"] for r in rows if r.get("status") == "active"]


def _member_count(db, group_id) -> int:
    return len(_active_member_ids(db, group_id))


def _blocked_between(db, a, b) -> bool:
    if _fetch_one(db, "rsn_blocks", blocker_id=str(a), blocked_id=str(b)):
        return True
    return (
        _fetch_one(db, "rsn_blocks", blocker_id=str(b), blocked_id=str(a)) is not None
    )


def _follow_row(db, follower_id, followee_id) -> dict | None:
    return _fetch_one(
        db,
        "rsn_follows",
        follower_id=str(follower_id),
        followee_id=str(followee_id),
    )


def _sever_follows(db, a, b) -> None:
    """Delete any follow rows between the pair, in both directions
    (TW-1824). Called when a block lands; see block_member."""
    for follower, followee in ((a, b), (b, a)):
        row = _follow_row(db, follower, followee)
        if row is not None:
            _delete_by_id(db, "rsn_follows", row["id"])


def _is_close_friend(db, owner_id, friend_id) -> bool:
    return (
        _fetch_one(
            db,
            "rsn_close_friends",
            owner_id=str(owner_id),
            friend_id=str(friend_id),
        )
        is not None
    )


def _couple_partner_ids(db, user_id) -> set[str]:
    partners: set[str] = set()
    uid = str(user_id)
    for row in _fetch(db, "rsn_couple_links", user_low_id=uid):
        if row.get("status") == "active":
            partners.add(row["user_high_id"])
    for row in _fetch(db, "rsn_couple_links", user_high_id=uid):
        if row.get("status") == "active":
            partners.add(row["user_low_id"])
    return partners


def _member_count_band(count: int) -> str:
    if count <= 0:
        return "0"
    if count < 10:
        return "under 10"
    if count < 25:
        return "10 to 24"
    if count <= 50:
        return "25 to 50"
    if count <= 100:
        return "51 to 100"
    return "over 100"


# ---------------------------------------------------------------------------
# Blocks (TW-1500, Phase 1 finding X5): the writer for rsn_blocks.
# Six read paths already enforce blocks through _blocked_between
# (group visibility, join, event view, series view, profile-adjacent
# reads, feed); until this slice nothing could create one, so the
# enforcement was dead code. Blocking is mutual invisibility
# (Section 4): _blocked_between checks both directions, so one row
# hides each member from the other everywhere it is enforced.
# Attendee-versus-attendee effects are the founder's Q3, ruled
# Dec 1, 2026 and built in the Q3 extension: a block between two
# guests of the same event also binds on RSVPs (the plus-one anchor
# and the couple paired write are refused across a block in
# request_rsvp; the host direction already follows from event
# invisibility), on check-in visibility (the encounter confirm, the
# only attendee-to-attendee read of a check-in, refuses across a
# block), and on location reveals (refused in both directions
# through _can_view_event). Existing RSVPs stand when a block
# lands: a block never cancels (cancelling is the TW-1498
# restriction path), and no refusal names the block as its reason.
# ---------------------------------------------------------------------------


def _block_out(row: dict) -> dict:
    return {
        "id": row["id"],
        "blocker_id": row["blocker_id"],
        "blocked_id": row["blocked_id"],
        "created_at": _iso(row.get("created_at")),
    }


def block_member(db, user_id: UUID, payload: models.BlockCreate, *, now=None) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    target = str(payload.user_id)
    if target == ctx.user_id:
        raise ConflictError("a member cannot block themselves")
    existing = _fetch_one(db, "rsn_blocks", blocker_id=ctx.user_id, blocked_id=target)
    if existing is None:
        existing = _insert(
            db,
            "rsn_blocks",
            {
                "id": str(uuid4()),
                "blocker_id": ctx.user_id,
                "blocked_id": target,
                "created_at": _resolve_now(now),
            },
        )
    # TW-1824: a block severs the follow graph in both directions.
    # The pair is mutually invisible on every read path already;
    # leaving follow rows standing would let an unblock silently
    # restore an audience the blocker never re-chose, and would
    # keep fan-out edges alive underneath the block.
    _sever_follows(db, ctx.user_id, target)
    # Idempotent: a second block of the same member returns the
    # row that already enforces it (the table is UNIQUE on the
    # pair, so a blind insert would fail against the real DB).
    return _block_out(existing)


def unblock_member(db, user_id: UUID, blocked_id: UUID) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    row = _fetch_one(
        db, "rsn_blocks", blocker_id=ctx.user_id, blocked_id=str(blocked_id)
    )
    if row is not None:
        _delete_by_id(db, "rsn_blocks", row["id"])
    # Idempotent: unblocking a member who is not blocked is a no-op
    # success, so a client retry never errors.
    return {"blocked_id": str(blocked_id), "blocked": False}


# ---------------------------------------------------------------------------
# Profiles (TW-1501, Phase 1 finding X6): the member's own rsn_profiles
# row. The member is resolved from the verified token by the router;
# nothing here takes an identity from a request body. A display name
# is not cosmetic: hosts are promised as named on the public page,
# and the location reveal carries the viewer's display name as its
# screenshot watermark (Section 8), so reveal refuses a viewer who
# has none (see reveal_event_location).
# ---------------------------------------------------------------------------


def _profile_out(row: dict) -> models.ProfileOut:
    created = _parse_ts(row.get("created_at")) or _utcnow()
    updated = _parse_ts(row.get("updated_at")) or created
    return models.ProfileOut(
        user_id=UUID(str(row["user_id"])),
        display_name=row["display_name"],
        bio=row.get("bio"),
        avatar_ref=row.get("avatar_ref"),
        home_metro=row.get("home_metro"),
        locale=row.get("locale") or "en",
        show_attendance_default=bool(row.get("show_attendance_default", True)),
        show_standing_default=bool(row.get("show_standing_default", True)),
        created_at=created,
        updated_at=updated,
    )


def get_my_profile(db, user_id: UUID) -> models.ProfileOut:
    ctx = get_member_context(db, user_id)
    _require_not_banned(ctx)
    row = _fetch_one(db, "rsn_profiles", user_id=ctx.user_id)
    if row is None:
        raise NotFoundError("no profile yet")
    return _profile_out(row)


def upsert_my_profile(
    db, user_id: UUID, payload: models.ProfileIn
) -> models.ProfileOut:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    now = _utcnow()
    fields = {
        "display_name": payload.display_name,
        "bio": payload.bio,
        "avatar_ref": payload.avatar_ref,
        "home_metro": payload.home_metro,
        "locale": payload.locale,
        "show_attendance_default": payload.show_attendance_default,
        "show_standing_default": payload.show_standing_default,
    }
    existing = _fetch_one(db, "rsn_profiles", user_id=ctx.user_id)
    if existing is None:
        row = _insert(
            db,
            "rsn_profiles",
            {"user_id": ctx.user_id, **fields, "created_at": now, "updated_at": now},
        )
        return _profile_out(row)
    # rsn_profiles is keyed by user_id (its primary key), not by an id
    # column, so the update filters on user_id directly.
    db.table("rsn_profiles").update({**fields, "updated_at": now}).eq(
        "user_id", ctx.user_id
    ).execute()
    return _profile_out(_fetch_one(db, "rsn_profiles", user_id=ctx.user_id))


# ---------------------------------------------------------------------------
# Groups
# ---------------------------------------------------------------------------


def _group_card(db, group: dict) -> dict:
    """The ghost-town directory card (Section 5.11): the closed
    preview field list, nothing more. No description, no host
    identity, counts as ranges, never exact."""
    return {
        "id": group["id"],
        "name": group["name"],
        "slug": group["slug"],
        "category": group["category"],
        "metro": group["metro"],
        "min_age_band": group["min_age_band"],
        "band_label": BAND_LABEL[group["min_age_band"]],
        "member_count_band": _member_count_band(_member_count(db, group["id"])),
        "host_verified": True,
        "shell": "preview",
    }


def _group_out(db, group: dict, membership: dict | None) -> dict:
    return {
        "id": group["id"],
        "name": group["name"],
        "slug": group["slug"],
        "description": group.get("description"),
        "category": group["category"],
        "metro": group["metro"],
        "visibility": group["visibility"],
        "meetup_min_tier": group["meetup_min_tier"],
        "min_age_band": group["min_age_band"],
        "band_label": BAND_LABEL[group["min_age_band"]],
        "created_by": group["created_by"],
        "created_at": _iso(group.get("created_at")),
        "member_count": _member_count(db, group["id"]),
        "viewer_role": (
            membership.get("role")
            if membership is not None and membership.get("status") == "active"
            else None
        ),
        "viewer_membership_status": (
            membership.get("status") if membership is not None else None
        ),
    }


def _group_visible_to_member(db, ctx: MemberContext, group: dict) -> bool:
    """Band, block, and hidden rules for a verified viewer. Private
    groups are visible as directory cards; their detail is members
    only (get_group applies that second step)."""
    if ctx.is_group_banned(group["id"]):
        return False
    if ctx.band_rank < MIN_BAND_RANK[group["min_age_band"]]:
        return False
    if _blocked_between(db, ctx.user_id, group["created_by"]):
        return False
    if group["visibility"] == "hidden":
        # A hidden group exists only for its active members. A
        # pending (invited) requester holds no visibility until the
        # owner or an admin approves (Rosa M2): the directory,
        # detail, and hosting paths all read through this gate.
        membership = _membership(db, group["id"], ctx.user_id)
        if membership is None or membership.get("status") != "active":
            return False
    return True


def create_group(db, user_id: UUID, payload: models.GroupCreate, *, now=None) -> dict:
    ctx = get_member_context(db, user_id, now=now)
    _require_voice(ctx)
    # Section 7.7: group creation requires Regular standing or
    # better, and a safety band of trusted or good standing.
    if STANDING_RANK[ctx.standing_tier] < STANDING_RANK["regular"]:
        raise ForbiddenError("group creation requires Regular standing or better")
    _require_hosting_band(ctx)
    if _fetch_one(db, "rsn_groups", slug=payload.slug) is not None:
        raise ConflictError("slug is already taken")
    now = _resolve_now(now)
    group = _insert(
        db,
        "rsn_groups",
        {
            "id": str(uuid4()),
            "name": payload.name,
            "slug": payload.slug,
            "description": payload.description,
            "category": payload.category,
            "metro": payload.metro,
            "visibility": payload.visibility,
            "meetup_min_tier": payload.meetup_min_tier,
            "min_age_band": payload.min_age_band,
            "created_by": ctx.user_id,
            "created_at": now,
            "updated_at": now,
        },
    )
    membership = _insert(
        db,
        "rsn_group_memberships",
        {
            "id": str(uuid4()),
            "group_id": group["id"],
            "user_id": ctx.user_id,
            "role": "owner",
            "status": "active",
            "created_at": now,
        },
    )
    return _group_out(db, group, membership)


def list_groups(
    db, viewer_user_id: UUID, *, metro=None, category=None, now=None
) -> list[dict]:
    ctx = get_member_context(db, viewer_user_id)
    _require_not_banned(ctx)
    groups = _fetch(db, "rsn_groups")
    if metro is not None:
        groups = [g for g in groups if g.get("metro") == metro]
    if category is not None:
        groups = [g for g in groups if g.get("category") == category]
    if ctx.is_skeleton:
        # The ghost directory: public, lowest band, previews only.
        cards = [
            _group_card(db, g)
            for g in groups
            if g["visibility"] == "public"
            and g["min_age_band"] == "age_16_plus"
            and not ctx.is_group_banned(g["id"])
        ]
        return sorted(cards, key=lambda c: c["name"])
    visible = [g for g in groups if _group_visible_to_member(db, ctx, g)]
    out = []
    for group in visible:
        membership = _membership(db, group["id"], ctx.user_id)
        out.append(_group_out(db, group, membership))
    return sorted(out, key=lambda c: c["name"])


def get_group(db, viewer_user_id: UUID, group_id: UUID, *, now=None) -> dict:
    ctx = get_member_context(db, viewer_user_id)
    _require_not_banned(ctx)
    group = _fetch_one(db, "rsn_groups", id=str(group_id))
    if group is None:
        raise NotFoundError()
    if ctx.is_skeleton:
        if ctx.is_group_banned(group["id"]):
            raise NotFoundError()
        if group["visibility"] != "public" or group["min_age_band"] != "age_16_plus":
            raise NotFoundError()
        shell = _group_card(db, group)
        shell["next_gathering"] = _next_gathering(db, group, _resolve_now(now))
        return shell
    if not _group_visible_to_member(db, ctx, group):
        raise NotFoundError()
    membership = _membership(db, group["id"], ctx.user_id)
    if group["visibility"] == "private" and not (
        membership is not None and membership.get("status") == "active"
    ):
        raise NotFoundError()
    return _group_out(db, group, membership)


def _next_gathering(db, group: dict, now: datetime) -> dict | None:
    """The ghost shell's next public gathering, in index form only:
    title, start, coarse area, band. No host, no location."""
    events = _fetch(db, "rsn_events", group_id=group["id"])
    upcoming = []
    for event in events:
        if event.get("status") != "published":
            continue
        # The shell is public index content (Section 5.11), so only
        # a group-scope gathering may appear on it. Connections and
        # close_friends scopes are audience-restricted (Section 8):
        # neither admits a non-member, and their titles and times
        # never reach an unverified viewer. The check is a positive
        # allowlist, so any future stricter scope fails closed here.
        if (event.get("audience_scope") or "group") != "group":
            continue
        if MIN_BAND_RANK[event["min_age_band"]] > MIN_BAND_RANK["age_16_plus"]:
            continue
        starts = _parse_ts(event.get("starts_at"))
        if starts is not None and starts >= now:
            upcoming.append((starts, event))
    if not upcoming:
        return None
    starts, event = min(upcoming, key=lambda pair: pair[0])
    return {
        "title": event["title"],
        "starts_at": starts.isoformat(),
        "metro": group["metro"],
        "min_age_band": event["min_age_band"],
    }


def _membership_out(row: dict) -> dict:
    return {
        "id": row["id"],
        "group_id": row["group_id"],
        "user_id": row["user_id"],
        "role": row["role"],
        "status": row["status"],
        "created_at": _iso(row.get("created_at")),
    }


def join_group(db, user_id: UUID, group_id: UUID, *, now=None) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    group = _fetch_one(db, "rsn_groups", id=str(group_id))
    if group is None:
        raise NotFoundError()
    _require_not_group_banned(ctx, group["id"])
    if ctx.band_rank < MIN_BAND_RANK[group["min_age_band"]]:
        raise NotFoundError()
    if _blocked_between(db, ctx.user_id, group["created_by"]):
        raise NotFoundError()
    existing = _membership(db, group["id"], ctx.user_id)
    if existing is not None:
        if existing.get("status") == "active":
            return _membership_out(existing)
        if existing.get("status") == "invited":
            return _membership_out(existing)
        if existing.get("status") == "removed":
            raise ForbiddenError("removed members cannot rejoin")
        # status "left": fall through and re-join on the same row.
    # Private and hidden groups land joins as pending requests the
    # owner or an admin decides (hidden: Rosa M2, decided by Justynn
    # 2026-10-20; the id is a request, not an invitation).
    pending = group["visibility"] in ("private", "hidden") or (
        group["meetup_min_tier"] == "host_approved"
    )
    status = "invited" if pending else "active"
    now = _resolve_now(now)
    if existing is not None:
        updated = _update_by_id(
            db, "rsn_group_memberships", existing["id"], {"status": status}
        )
        return _membership_out(updated or existing)
    row = _insert(
        db,
        "rsn_group_memberships",
        {
            "id": str(uuid4()),
            "group_id": group["id"],
            "user_id": ctx.user_id,
            "role": "member",
            "status": status,
            "created_at": now,
        },
    )
    if status == "active":
        # TW-1823: group activity lands in the group creator's
        # member inbox. A pending request is not yet activity.
        _notify_member(
            db,
            group["created_by"],
            ctx.user_id,
            "group",
            f"A member joined {group['name']}.",
            group_id=group["id"],
            now=now,
        )
    return _membership_out(row)


def decide_membership(
    db,
    actor_user_id: UUID,
    group_id: UUID,
    member_user_id: UUID,
    payload: models.MembershipDecision,
    *,
    now=None,
) -> dict:
    ctx = get_member_context(db, actor_user_id)
    _require_voice(ctx)
    group = _fetch_one(db, "rsn_groups", id=str(group_id))
    if group is None:
        raise NotFoundError()
    _require_not_group_banned(ctx, group["id"])
    actor = _membership(db, group["id"], ctx.user_id)
    if (
        actor is None
        or actor.get("status") != "active"
        or actor.get("role") not in ("owner", "admin")
    ):
        raise ForbiddenError("only the group owner or an admin decides membership")
    target = _membership(db, group["id"], str(member_user_id))
    if target is None or target.get("status") != "invited":
        raise ConflictError("no pending membership request")
    if payload.decision == "approve":
        updated = _update_by_id(
            db, "rsn_group_memberships", target["id"], {"status": "active"}
        )
        return _membership_out(updated or target)
    # Declined requests leave no membership: memberships are owned,
    # ephemeral rows, not evidence (schema header, TW-650).
    _delete_by_id(db, "rsn_group_memberships", target["id"])
    return {
        "group_id": group["id"],
        "user_id": str(member_user_id),
        "status": "declined",
    }


def set_member_role(
    db,
    actor_user_id: UUID,
    group_id: UUID,
    member_user_id: UUID,
    payload: models.MemberRoleUpdate,
    *,
    now=None,
) -> dict:
    ctx = get_member_context(db, actor_user_id)
    _require_voice(ctx)
    group = _fetch_one(db, "rsn_groups", id=str(group_id))
    if group is None:
        raise NotFoundError()
    _require_not_group_banned(ctx, group["id"])
    actor = _membership(db, group["id"], ctx.user_id)
    if actor is None or actor.get("status") != "active" or actor.get("role") != "owner":
        raise ForbiddenError("only the group owner assigns roles")
    target = _membership(db, group["id"], str(member_user_id))
    if target is None:
        raise NotFoundError()
    if target.get("role") == "owner":
        raise ConflictError("the owner's role cannot be reassigned")
    updated = _update_by_id(
        db, "rsn_group_memberships", target["id"], {"role": payload.role}
    )
    return _membership_out(updated or target)


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------


def _event_location_row(db, event_id) -> dict | None:
    return _fetch_one(db, "rsn_event_locations", event_id=str(event_id))


def _going_count(db, event_id) -> int:
    rows = _fetch(db, "rsn_rsvps", event_id=str(event_id))
    return sum(1 for r in rows if r.get("status") == "going")


def _release_expired_holds(db, event_id, now: datetime) -> None:
    """Lazy half of the TW-661 release rules: a hold whose
    release_at has passed settles to 'expired' the next time the
    event's capacity is consulted (the SQL function
    rsn_release_expired_seat_holds is the sweeper half)."""
    for hold in _fetch(db, "rsn_event_seat_holds", event_id=str(event_id)):
        if hold.get("status") != "held":
            continue
        release_at = _parse_ts(hold.get("release_at"))
        if release_at is not None and release_at <= now:
            _update_by_id(
                db,
                "rsn_event_seat_holds",
                hold["id"],
                {"status": "expired", "released_at": now},
            )


def _active_held_seats(db, event_id, now: datetime) -> int:
    """Seats a host is holding against this event right now. Held
    seats are counted here and nowhere else: they are not RSVPs, so
    _going_count never sees them, and a seat is never counted
    twice (TW-661 accounting rule)."""
    total = 0
    for hold in _fetch(db, "rsn_event_seat_holds", event_id=str(event_id)):
        if hold.get("status") != "held":
            continue
        release_at = _parse_ts(hold.get("release_at"))
        if release_at is not None and release_at > now:
            total += int(hold.get("seats") or 0)
    return total


def _seats_taken(db, event, now: datetime) -> int:
    """Capacity consumption: going RSVPs + active held seats."""
    _release_expired_holds(db, event["id"], now)
    return _going_count(db, event["id"]) + _active_held_seats(db, event["id"], now)


def _rsvp_opening(ctx: MemberContext, event: dict, now: datetime):
    """The member's opening for this event and the window label a
    row written now must carry (TW-661). No rsvp_opens_at means
    TW-660 behavior exactly: open at publish, window 'general'."""
    opens = _parse_ts(event.get("rsvp_opens_at"))
    if opens is None:
        return "general", None
    early = RSVP_WAVE_EARLY_ACCESS.get(ctx.standing_tier, timedelta(0))
    window = ctx.standing_tier if now < opens else "general"
    return window, opens - early


def _can_view_event(db, ctx: MemberContext, event: dict, group: dict) -> bool:
    """Section 5.9 band invisibility (the event's rating and its
    container's, so a low-rated event inside a high-rated group
    inherits the stricter wall, the Section 4 container rule) plus
    Section 8 audience scopes and blocks. Skeleton viewers see no
    member events at all (Section 5.11)."""
    if ctx.is_skeleton:
        return False
    if ctx.is_group_banned(group["id"]):
        return False
    if ctx.band_rank < MIN_BAND_RANK[group["min_age_band"]]:
        return False
    if ctx.band_rank < MIN_BAND_RANK[event["min_age_band"]]:
        return False
    if _blocked_between(db, ctx.user_id, event["host_user_id"]):
        return False
    membership = _membership(db, group["id"], ctx.user_id)
    is_member = membership is not None and membership.get("status") == "active"
    is_host = ctx.user_id == event["host_user_id"]
    if group["visibility"] in ("private", "hidden") and not is_member and not is_host:
        return False
    if event.get("status") == "draft" and not is_host:
        return False
    scope = event.get("audience_scope") or "group"
    if scope == "group":
        return is_member or is_host
    if scope == "close_friends":
        return is_host or _is_close_friend(db, event["host_user_id"], ctx.user_id)
    # connections: group members, the host's close friends, and
    # members couple-linked to the host or to an active member.
    if is_member or is_host:
        return True
    if _is_close_friend(db, event["host_user_id"], ctx.user_id):
        return True
    partners = _couple_partner_ids(db, ctx.user_id)
    return bool(
        partners & (set(_active_member_ids(db, group["id"])) | {event["host_user_id"]})
    )


def _event_out(db, event: dict, group: dict, ctx: MemberContext) -> dict:
    location = _event_location_row(db, event["id"])
    viewer_rsvp = _fetch_one(db, "rsn_rsvps", event_id=event["id"], user_id=ctx.user_id)
    out = {
        "id": event["id"],
        "group_id": event["group_id"],
        "host_user_id": event["host_user_id"],
        "title": event["title"],
        "description": event.get("description"),
        "starts_at": _iso(event.get("starts_at")),
        "ends_at": _iso(event.get("ends_at")),
        "rsvp_opens_at": _iso(event.get("rsvp_opens_at")),
        "capacity": event.get("capacity"),
        "going_count": _going_count(db, event["id"]),
        "guests_enabled": event.get("guests_enabled"),
        "min_tier_view": event["min_tier_view"],
        "min_tier_rsvp": event["min_tier_rsvp"],
        "min_age_band": event["min_age_band"],
        "venue_type": event["venue_type"],
        "audience_scope": event.get("audience_scope"),
        "series_id": event.get("series_id"),
        "status": event["status"],
        "coarse_area": group["metro"],
        "is_host": ctx.user_id == event["host_user_id"],
        "viewer_rsvp": _rsvp_out(viewer_rsvp) if viewer_rsvp else None,
        "created_at": _iso(event.get("created_at")),
    }
    # A public venue's name is a public fact and rides the detail
    # payload; a home's label never does, and the exact address,
    # coordinates, and arrival instructions never ride any payload
    # (they leave only through the gated reveal).
    if event["venue_type"] == "venue" and location is not None:
        out["venue_name"] = location.get("venue_name")
    return out


def create_event(db, user_id: UUID, payload: models.EventCreate, *, now=None) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    group = _fetch_one(db, "rsn_groups", id=str(payload.group_id))
    if group is None:
        raise NotFoundError()
    if not _group_visible_to_member(db, ctx, group):
        raise NotFoundError()
    membership = _membership(db, group["id"], ctx.user_id)
    if membership is None or membership.get("status") != "active":
        raise ForbiddenError("only active group members host events in the group")
    _require_hosting_band(ctx)
    if MIN_BAND_RANK[payload.min_age_band] > ctx.band_rank:
        raise ForbiddenError("a host cannot rate content above their own verified band")
    capacity_cap = HOST_CAPACITY[ctx.standing_tier]
    capacity = payload.capacity if payload.capacity is not None else capacity_cap
    if capacity > capacity_cap:
        raise ForbiddenError(
            f"capacity {capacity} exceeds the host standing cap of {capacity_cap}"
        )
    if payload.series_id is not None:
        series = _fetch_one(db, "rsn_event_series", id=str(payload.series_id))
        if (
            series is None
            or series["group_id"] != group["id"]
            or series["host_user_id"] != ctx.user_id
        ):
            raise ForbiddenError("series_id must name the host's series in this group")
    now = _resolve_now(now)
    event = _insert(
        db,
        "rsn_events",
        {
            "id": str(uuid4()),
            "group_id": group["id"],
            "host_user_id": ctx.user_id,
            "title": payload.title,
            "description": payload.description,
            "starts_at": payload.starts_at,
            "ends_at": payload.ends_at,
            "capacity": capacity,
            "guests_enabled": payload.guests_enabled,
            "min_tier_view": payload.min_tier_view,
            "min_tier_rsvp": payload.min_tier_rsvp,
            "min_age_band": payload.min_age_band,
            "venue_type": payload.venue_type,
            "audience_scope": payload.audience_scope,
            "rsvp_opens_at": payload.rsvp_opens_at,
            "series_id": str(payload.series_id) if payload.series_id else None,
            "status": "published",
            "created_at": now,
            "updated_at": now,
        },
    )
    return _event_out(db, event, group, ctx)


def get_event(db, viewer_user_id: UUID, event_id: UUID, *, now=None) -> dict:
    ctx = get_member_context(db, viewer_user_id)
    _require_not_banned(ctx)
    event = _fetch_one(db, "rsn_events", id=str(event_id))
    if event is None:
        raise NotFoundError()
    group = _fetch_one(db, "rsn_groups", id=event["group_id"])
    if group is None or not _can_view_event(db, ctx, event, group):
        raise NotFoundError()
    # TW-1828 finish: the member-event detail the night page reads.
    # The social layer is computed only after the visibility check.
    out = _event_out(db, event, group, ctx)
    out.update(_event_social(db, event, group, ctx, _resolve_now(now)))
    return out


# ---------------------------------------------------------------------------
# Nights (TW-1828 finish): one list of upcoming nights over the two
# event kinds, fitted to the TW-1830 settlement.
#
# rsn_events (member-hosted) and evt_gold_listings (the ingested
# index) are SIBLING kinds. They are never merged into one store and
# never share a bare id: every card carries kind, and the client keys
# it as kind:id. Each kind keeps its own canonical detail read:
# kind "member_event" details through GET /social/events/{id},
# kind "listing" through GET /social/listings/{listing_id}.
#
# The list applies each domain's OWN visibility rule before merging
# (_can_view_event for member events, list_listings' _listing_visible
# for listings), drops ended entries, and sorts by start time.
#
# Shared card fields: kind, id, title, starts_at, ends_at,
# venue_label, city. Kind-specific fields stay with their kind:
# - member_event: group, host, going_count, friends_going, the
#   viewer's own RSVP. RSVP and social proof live only here.
# - listing: neighborhood, band label, attribution, and the source
#   link. Listings have no native RSVP by design, and the
#   friends_going field is ABSENT on listing cards (never inferred).
#
# Who's going (member events only) names a member only when ALL hold:
# - their RSVP is 'going';
# - the viewer follows them (a "people you follow" read, not an
#   attendee list);
# - their profile exists with show_attendance_default on (the
#   member's own setting, rsn_profiles, migration v1);
# - no block between them and the viewer, and they are not banned;
# - they are not the viewer.
# It is computed only after the event passed the viewer's visibility
# check. Everyone else counts only toward going_count, which the
# event detail already exposes. Display names only, no other field.
# ---------------------------------------------------------------------------

NIGHT_DEFAULT_SPAN = timedelta(hours=6)
FRIENDS_GOING_SHOWN = 5


def _night_over(event: dict, now: datetime) -> bool:
    ends = _parse_ts(event.get("ends_at"))
    if ends is None:
        starts = _parse_ts(event.get("starts_at"))
        if starts is None:
            return False
        ends = starts + NIGHT_DEFAULT_SPAN
    return ends < now


def _friends_going(db, ctx: MemberContext, event: dict) -> tuple[list[dict], int]:
    following = {
        r["followee_id"] for r in _fetch(db, "rsn_follows", follower_id=ctx.user_id)
    }
    shown: list[dict] = []
    for rsvp in _fetch(db, "rsn_rsvps", event_id=str(event["id"])):
        uid = str(rsvp.get("user_id"))
        if rsvp.get("status") != "going" or uid == ctx.user_id:
            continue
        if uid not in following:
            continue
        profile = _fetch_one(db, "rsn_profiles", user_id=uid)
        if profile is None or not profile.get("show_attendance_default", True):
            continue
        if _blocked_between(db, ctx.user_id, uid):
            continue
        if get_member_context(db, uid).banned:
            continue
        shown.append({"user_id": uid, "display_name": profile["display_name"]})
    shown.sort(key=lambda p: p["display_name"].lower())
    return shown[:FRIENDS_GOING_SHOWN], len(shown)


def _event_social(db, event: dict, group: dict, ctx: MemberContext, now) -> dict:
    """The member-event extras the night surfaces read, layered on the
    canonical _event_out. Call only after _can_view_event passed."""
    friends, friends_count = _friends_going(db, ctx, event)
    host_profile = _fetch_one(db, "rsn_profiles", user_id=event["host_user_id"])
    return {
        "group_name": group["name"],
        "host_display_name": host_profile["display_name"] if host_profile else None,
        "friends_going": friends,
        "friends_going_count": friends_count,
        "has_ended": _night_over(event, now),
    }


def _member_event_card(db, event: dict, group: dict, ctx: MemberContext, now) -> dict:
    detail = _event_out(db, event, group, ctx)
    social = _event_social(db, event, group, ctx, now)
    rsvp = detail.get("viewer_rsvp")
    return {
        "kind": "member_event",
        "id": event["id"],
        "title": event["title"],
        "starts_at": detail["starts_at"],
        "ends_at": detail["ends_at"],
        "venue_label": detail.get("venue_name"),
        "city": group["metro"],
        "group_id": group["id"],
        "group_name": social["group_name"],
        "host_display_name": social["host_display_name"],
        "is_host": detail["is_host"],
        "going_count": detail["going_count"],
        "friends_going": social["friends_going"],
        "friends_going_count": social["friends_going_count"],
        "viewer_rsvp_status": rsvp["status"] if rsvp else None,
    }


def _listing_night_card(card: dict) -> dict:
    # No friends_going / going_count / RSVP keys: listings carry no
    # native RSVP, and social proof is never inferred for them.
    return {
        "kind": "listing",
        "id": card["listing_id"],
        "title": card["title"],
        "starts_at": card["starts_at"],
        "ends_at": card["ends_at"],
        "venue_label": card.get("venue_name"),
        "city": card.get("city"),
        "neighborhood": card.get("neighborhood"),
        "band_label": card.get("band_label"),
        "attribution_text": card.get("attribution_text"),
        "primary_source_url": card.get("primary_source_url"),
    }


def list_nights(db, viewer_user_id: UUID, *, now=None) -> list[dict]:
    """Upcoming nights of both kinds the viewer may see, soonest first.
    Ghost-town viewers see no member events (Section 5.11) but keep
    the listings their band allows, exactly as list_listings rules."""
    ctx = get_member_context(db, viewer_user_id)
    _require_not_banned(ctx)
    now = _resolve_now(now)
    cards: list[dict] = []
    if not ctx.is_skeleton:
        groups = {g["id"]: g for g in _fetch(db, "rsn_groups")}
        for event in _fetch(db, "rsn_events"):
            if event.get("status") != "published" or _night_over(event, now):
                continue
            group = groups.get(event["group_id"])
            if group is None or not _can_view_event(db, ctx, event, group):
                continue
            cards.append(_member_event_card(db, event, group, ctx, now))
    for card in list_listings(db, viewer_user_id, now=now):
        cards.append(_listing_night_card(card))
    cards.sort(key=lambda c: (_parse_ts(c["starts_at"]) or now, c["kind"], c["id"]))
    return cards


def set_event_location(
    db, user_id: UUID, event_id: UUID, payload: models.EventLocationIn, *, now=None
) -> dict:
    """The bronze write path: host-only, stored only in
    rsn_event_locations, echoed back as nothing but a receipt."""
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    event = _fetch_one(db, "rsn_events", id=str(event_id))
    if event is None:
        raise NotFoundError()
    if event["host_user_id"] != ctx.user_id:
        raise ForbiddenError("only the host sets the event location")
    _require_not_group_banned(ctx, event["group_id"])
    now = _resolve_now(now)
    fields = {
        "venue_name": payload.venue_name,
        "street_address": payload.street_address,
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "arrival_instructions": payload.arrival_instructions,
    }
    existing = _event_location_row(db, event["id"])
    if existing is not None:
        _update_by_id(db, "rsn_event_locations", existing["id"], fields)
    else:
        _insert(
            db,
            "rsn_event_locations",
            {"id": str(uuid4()), "event_id": event["id"], "created_at": now, **fields},
        )
    return {"event_id": event["id"], "location_set": True}


# ---------------------------------------------------------------------------
# Series: first-class recurring objects. Instances are ordinary
# rsn_events rows materialized on a rolling 4-week horizon, each with
# its own RSVPs (spec Section 4).
# ---------------------------------------------------------------------------


def _series_out(db, series: dict) -> dict:
    instances = _fetch(db, "rsn_events", series_id=series["id"])
    return {
        "id": series["id"],
        "group_id": series["group_id"],
        "host_user_id": series["host_user_id"],
        "title": series["title"],
        "description_template": series.get("description_template"),
        "recurrence_rule": series["recurrence_rule"],
        "default_capacity": series.get("default_capacity"),
        "default_guests_enabled": series.get("default_guests_enabled"),
        "default_min_tier_view": series["default_min_tier_view"],
        "default_min_tier_rsvp": series["default_min_tier_rsvp"],
        "default_min_age_band": series["default_min_age_band"],
        "default_rsvp_opens_at": _iso(series.get("default_rsvp_opens_at")),
        "venue_ref": series.get("venue_ref"),
        "status": series["status"],
        "instance_count": len(instances),
        "created_at": _iso(series.get("created_at")),
    }


def _bake_dtstart(rule_text: str, first_starts_at: datetime) -> str:
    """rsn_event_series has no first-start column, so the DTSTART
    anchor is baked into the stored RRULE text at creation; the
    stored rule is then self-contained for every later tick."""
    if "dtstart" in rule_text.lower():
        return rule_text
    start = _parse_ts(first_starts_at)
    stamp = start.strftime("%Y%m%dT%H%M%SZ")
    return f"DTSTART:{stamp}\n{rule_text.strip()}"


def create_series(db, user_id: UUID, payload: models.SeriesCreate, *, now=None) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    # Section 7.7: series creation requires Fixture standing or
    # better, and hosting is band-gated like any hosting.
    if STANDING_RANK[ctx.standing_tier] < STANDING_RANK["fixture"]:
        raise ForbiddenError("series creation requires Fixture standing or better")
    _require_hosting_band(ctx)
    group = _fetch_one(db, "rsn_groups", id=str(payload.group_id))
    if group is None:
        raise NotFoundError()
    if not _group_visible_to_member(db, ctx, group):
        raise NotFoundError()
    membership = _membership(db, group["id"], ctx.user_id)
    if membership is None or membership.get("status") != "active":
        raise ForbiddenError("only active group members host a series in the group")
    if MIN_BAND_RANK[payload.default_min_age_band] > ctx.band_rank:
        raise ForbiddenError("a host cannot rate content above their own verified band")
    capacity_cap = HOST_CAPACITY[ctx.standing_tier]
    default_capacity = (
        payload.default_capacity
        if payload.default_capacity is not None
        else capacity_cap
    )
    if default_capacity > capacity_cap:
        raise ForbiddenError(
            f"default capacity {default_capacity} exceeds the host standing cap of {capacity_cap}"
        )
    now = _resolve_now(now)
    series = _insert(
        db,
        "rsn_event_series",
        {
            "id": str(uuid4()),
            "group_id": group["id"],
            "host_user_id": ctx.user_id,
            "title": payload.title,
            "description_template": payload.description_template,
            "recurrence_rule": _bake_dtstart(
                payload.recurrence_rule, payload.first_starts_at
            ),
            "default_capacity": default_capacity,
            "default_guests_enabled": payload.default_guests_enabled,
            "default_min_tier_view": payload.default_min_tier_view,
            "default_min_tier_rsvp": payload.default_min_tier_rsvp,
            "default_min_age_band": payload.default_min_age_band,
            "default_rsvp_opens_at": payload.default_rsvp_opens_at,
            "venue_ref": None,
            "status": "active",
            "created_at": now,
            "updated_at": now,
        },
    )
    materialize_series(
        db,
        series["id"],
        now=now,
        venue_type=payload.venue_type,
        audience_scope=payload.audience_scope,
    )
    return _series_out(db, series)


def get_series(db, viewer_user_id: UUID, series_id: UUID, *, now=None) -> dict:
    ctx = get_member_context(db, viewer_user_id)
    _require_not_banned(ctx)
    series = _fetch_one(db, "rsn_event_series", id=str(series_id))
    if series is None:
        raise NotFoundError()
    group = _fetch_one(db, "rsn_groups", id=series["group_id"])
    if group is None or ctx.is_skeleton:
        raise NotFoundError()
    if ctx.is_group_banned(group["id"]):
        raise NotFoundError()
    if ctx.band_rank < MIN_BAND_RANK[group["min_age_band"]]:
        raise NotFoundError()
    if ctx.band_rank < MIN_BAND_RANK[series["default_min_age_band"]]:
        raise NotFoundError()
    if _blocked_between(db, ctx.user_id, series["host_user_id"]):
        raise NotFoundError()
    if group["visibility"] in ("private", "hidden"):
        membership = _membership(db, group["id"], ctx.user_id)
        if (
            not (membership is not None and membership.get("status") == "active")
            and ctx.user_id != series["host_user_id"]
        ):
            raise NotFoundError()
    return _series_out(db, series)


def set_series_location(
    db, user_id: UUID, series_id: UUID, payload: models.EventLocationIn, *, now=None
) -> dict:
    """The series' usual location (the venue_ref template row, the
    schema's single source of truth for series locations). Existing
    instances that have no location row yet receive their own copy,
    so a template set after materialization still reaches them."""
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    series = _fetch_one(db, "rsn_event_series", id=str(series_id))
    if series is None:
        raise NotFoundError()
    if series["host_user_id"] != ctx.user_id:
        raise ForbiddenError("only the host sets the series location")
    _require_not_group_banned(ctx, series["group_id"])
    now = _resolve_now(now)
    fields = {
        "venue_name": payload.venue_name,
        "street_address": payload.street_address,
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "arrival_instructions": payload.arrival_instructions,
    }
    template = None
    if series.get("venue_ref"):
        template = _fetch_one(db, "rsn_event_locations", id=series["venue_ref"])
    if template is not None:
        _update_by_id(db, "rsn_event_locations", template["id"], fields)
        template = {**template, **fields}
    else:
        template = _insert(
            db,
            "rsn_event_locations",
            {"id": str(uuid4()), "event_id": None, "created_at": now, **fields},
        )
        _update_by_id(
            db, "rsn_event_series", series["id"], {"venue_ref": template["id"]}
        )
    for instance in _fetch(db, "rsn_events", series_id=series["id"]):
        if _event_location_row(db, instance["id"]) is None:
            _insert(
                db,
                "rsn_event_locations",
                {
                    "id": str(uuid4()),
                    "event_id": instance["id"],
                    "venue_name": template.get("venue_name"),
                    "street_address": template["street_address"],
                    "latitude": template["latitude"],
                    "longitude": template["longitude"],
                    "arrival_instructions": template.get("arrival_instructions"),
                    "created_at": now,
                },
            )
    return {"series_id": series["id"], "location_set": True}


def materialize_series(
    db,
    series_id,
    *,
    now=None,
    horizon_days: int = SERIES_HORIZON_DAYS,
    venue_type: str | None = None,
    audience_scope: str | None = None,
) -> dict:
    """Expand the series' RRULE into rsn_events rows inside the
    horizon, skipping occurrences already materialized. Idempotent:
    the scheduler tick (sessions.run_tick, Phase 5) calls this per
    active series; creation calls it with the payload's venue type
    and audience scope, and later calls inherit both from the
    series' most recent instance (the schema stores them nowhere
    else; flagged in the TW-660 evidence doc)."""
    series = _fetch_one(db, "rsn_event_series", id=str(series_id))
    if series is None:
        raise NotFoundError()
    now = _resolve_now(now)
    horizon_end = now + timedelta(days=horizon_days)
    existing = _fetch(db, "rsn_events", series_id=series["id"])
    existing_starts = {_parse_ts(e.get("starts_at")) for e in existing}
    if existing:
        latest = max(existing, key=lambda e: _parse_ts(e.get("starts_at")))
        venue_type = venue_type or latest.get("venue_type") or "venue"
        audience_scope = audience_scope or latest.get("audience_scope") or "group"
    venue_type = venue_type or "venue"
    audience_scope = audience_scope or "group"
    template = None
    if series.get("venue_ref"):
        template = _fetch_one(db, "rsn_event_locations", id=series["venue_ref"])
    rule = rrulestr(series["recurrence_rule"])
    created = 0
    for occurrence in rule.between(now, horizon_end, inc=True):
        if occurrence.tzinfo is None:
            occurrence = occurrence.replace(tzinfo=timezone.utc)
        if occurrence in existing_starts:
            continue
        event = _insert(
            db,
            "rsn_events",
            {
                "id": str(uuid4()),
                "group_id": series["group_id"],
                "host_user_id": series["host_user_id"],
                "title": series["title"],
                "description": series.get("description_template"),
                "starts_at": occurrence,
                "ends_at": occurrence + SERIES_INSTANCE_DURATION,
                "capacity": series.get("default_capacity"),
                "guests_enabled": series.get("default_guests_enabled", True),
                "min_tier_view": series["default_min_tier_view"],
                "min_tier_rsvp": series["default_min_tier_rsvp"],
                "min_age_band": series["default_min_age_band"],
                "venue_type": venue_type,
                "audience_scope": audience_scope,
                "rsvp_opens_at": series.get("default_rsvp_opens_at"),
                "series_id": series["id"],
                "status": "published",
                "created_at": now,
                "updated_at": now,
            },
        )
        existing_starts.add(occurrence)
        created += 1
        if template is not None:
            _insert(
                db,
                "rsn_event_locations",
                {
                    "id": str(uuid4()),
                    "event_id": event["id"],
                    "venue_name": template.get("venue_name"),
                    "street_address": template["street_address"],
                    "latitude": template["latitude"],
                    "longitude": template["longitude"],
                    "arrival_instructions": template.get("arrival_instructions"),
                    "created_at": now,
                },
            )
    return {"series_id": series["id"], "created": created, "horizon_days": horizon_days}


# ---------------------------------------------------------------------------
# RSVPs: per-instance state. Home events and host-approved-tier
# events enter `requested` until the host decides; the host's close
# friends never enter requested (schema contract, TW-650).
# ---------------------------------------------------------------------------


def _rsvp_out(row: dict) -> dict:
    return {
        "id": row["id"],
        "event_id": row["event_id"],
        "user_id": row["user_id"],
        "status": row["status"],
        "couple_link_id": row.get("couple_link_id"),
        "plus_one_of_rsvp_id": row.get("plus_one_of_rsvp_id"),
        "rsvp_window": row.get("rsvp_window"),
        "host_decided_by": row.get("host_decided_by"),
        "host_decided_at": _iso(row.get("host_decided_at")),
        "created_at": _iso(row.get("created_at")),
    }


def _initial_status(db, event: dict, user_id: str, now: datetime) -> str:
    needs_request = (
        event["venue_type"] == "home" or event["min_tier_rsvp"] == "host_approved"
    ) and not _is_close_friend(db, event["host_user_id"], user_id)
    if needs_request:
        return "requested"
    capacity = event.get("capacity")
    if capacity is not None and _seats_taken(db, event, now) >= capacity:
        return "waitlist"
    return "going"


def _create_rsvp_row(
    db,
    event,
    user_id,
    now,
    *,
    couple_link_id=None,
    plus_one_of=None,
    rsvp_window="general",
):
    row = _insert(
        db,
        "rsn_rsvps",
        {
            "id": str(uuid4()),
            "event_id": event["id"],
            "user_id": user_id,
            "status": _initial_status(db, event, user_id, now),
            "couple_link_id": couple_link_id,
            "plus_one_of_rsvp_id": plus_one_of,
            # TW-661: rsvp_opens_at now anchors the Section 7.7
            # standing waves, so the window recorded is the one the
            # caller actually entered through (its standing tier in
            # an early wave, 'general' at/after the general opening);
            # waitlist promotion still relabels its own rows.
            "rsvp_window": rsvp_window,
            "host_decided_by": None,
            "host_decided_at": None,
            "created_at": now,
        },
    )
    return row


def _try_couple_rpc(db, params: dict) -> list[dict] | None:
    """The rsn_rsvp_couple RPC (TW-661): both rows in one database
    transaction, or neither. Returns the two written rows, or None
    when the RPC is unavailable (client without rpc, function not
    yet deployed): the caller then runs the TW-660 service path,
    which validates both partners before either row exists, so
    the observable behavior is the same. A failed or malformed RPC
    result logs a warning before the fallback runs (Rosa TW-661
    m1): a broken or undeployed RPC must not stay invisible while
    the fallback quietly carries production."""
    rpc = getattr(db, "rpc", None)
    if rpc is None:
        return None
    try:
        data = rpc("rsn_rsvp_couple", params).execute().data
    except Exception:
        log.warning(
            "rsn_rsvp_couple RPC failed; falling back to service inserts",
            exc_info=True,
        )
        return None
    rows = [r for r in (data or []) if isinstance(r, dict)]
    if len(rows) != 2:
        log.warning(
            "rsn_rsvp_couple returned %d rows, expected 2; "
            "falling back to service inserts",
            len(rows),
        )
        return None
    return rows


def request_rsvp(db, user_id: UUID, payload: models.RsvpCreate, *, now=None) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    event = _fetch_one(db, "rsn_events", id=str(payload.event_id))
    if event is None:
        raise NotFoundError()
    group = _fetch_one(db, "rsn_groups", id=event["group_id"])
    if group is None or not _can_view_event(db, ctx, event, group):
        raise NotFoundError()
    if ctx.trust_band == "restricted" or ctx.restricted:
        raise ForbiddenError("RSVP is suspended while the safety band is restricted")
    now = _resolve_now(now)
    if event["status"] != "published":
        raise ConflictError(f"event is {event['status']}")
    starts = _parse_ts(event.get("starts_at"))
    if starts is not None and starts <= now:
        raise ConflictError("event has already started")
    rsvp_window, member_opens = _rsvp_opening(ctx, event, now)
    if member_opens is not None and now < member_opens:
        raise ConflictError("RSVP has not opened for your standing tier yet")
    existing = _fetch_one(db, "rsn_rsvps", event_id=event["id"], user_id=ctx.user_id)
    if existing is not None:
        if existing.get("status") in ("going", "waitlist", "requested"):
            return _rsvp_out(existing)
        raise ConflictError(f"existing RSVP is {existing.get('status')}")
    plus_one_of = None
    if payload.plus_one_of_rsvp_id is not None:
        anchor = _fetch_one(db, "rsn_rsvps", id=str(payload.plus_one_of_rsvp_id))
        if (
            anchor is None
            or anchor["event_id"] != event["id"]
            or anchor["user_id"] == ctx.user_id
            # TW-1500 Q3: an anchor across a block is an unusable
            # anchor, refused with this same generic error. Anchoring
            # links the requester's RSVP to the other member's row,
            # which surfaces the pair to each other; the refusal must
            # not say a block caused it (block privacy), so it is
            # indistinguishable from any other unusable anchor and
            # the member can still RSVP plainly.
            or _blocked_between(db, ctx.user_id, anchor["user_id"])
        ):
            raise ConflictError(
                "plus_one_of_rsvp_id must name another member's RSVP on this event"
            )
        plus_one_of = anchor["id"]
    if payload.couple_link_id is None:
        row = _create_rsvp_row(
            db,
            event,
            ctx.user_id,
            now,
            plus_one_of=plus_one_of,
            rsvp_window=rsvp_window,
        )
        return _rsvp_out(row)
    # A couple RSVP is two first-class rows (spec Section 4), and it
    # is atomic here: both partners must independently pass every
    # gate before either row exists.
    link = _fetch_one(db, "rsn_couple_links", id=str(payload.couple_link_id))
    if link is None or link.get("status") != "active":
        raise ConflictError("couple link is not active")
    if ctx.user_id not in (link["user_low_id"], link["user_high_id"]):
        raise ForbiddenError("only a partner on the couple link RSVPs as a pair")
    partner_id = (
        link["user_high_id"]
        if link["user_low_id"] == ctx.user_id
        else link["user_low_id"]
    )
    partner_ctx = get_member_context(db, partner_id)
    if not partner_ctx.can_write or partner_ctx.band_rank == 0:
        raise ForbiddenError("couple partner has no voice or band attestation")
    if not _can_view_event(db, partner_ctx, event, group):
        raise NotFoundError()
    if partner_ctx.trust_band == "restricted" or partner_ctx.restricted:
        # Both restriction sources, matching the single path above:
        # the trust band AND the Safety Desk restriction flag
        # (TW-940 fix round 1, Rosa nit).
        raise ForbiddenError("couple partner is in the restricted safety band")
    if _blocked_between(db, ctx.user_id, partner_id):
        # TW-1500 Q3: a block between the partners themselves refuses
        # the paired write. A couple RSVP creates a row FOR the
        # partner and links the two rows, the most explicit
        # two-member surface in the product, so it cannot cross a
        # block in either direction. The refusal names no reason:
        # neither partner may learn from it that a block caused it
        # (block privacy). Like every couple gate it fires before
        # either row exists, so the refusal is atomic.
        raise ForbiddenError("couple partner is not available for a paired RSVP")
    partner_existing = _fetch_one(
        db, "rsn_rsvps", event_id=event["id"], user_id=partner_id
    )
    if partner_existing is not None:
        raise ConflictError("couple partner already holds an RSVP on this event")
    # The partner's own wave gates the pair (Rosa TW-661 M1): the
    # opening is computed from partner_ctx, never borrowed from the
    # requester, and the pair is refused with zero rows written
    # while the partner's window has not opened. Eligibility is
    # atomic with the write: both partners eligible or neither row.
    partner_window, partner_opens = _rsvp_opening(partner_ctx, event, now)
    if partner_opens is not None and now < partner_opens:
        raise ConflictError(
            "RSVP has not opened for your couple partner's standing tier yet"
        )
    # Both partners validated above; the write itself now prefers
    # the rsn_rsvp_couple RPC so the pair lands in one database
    # transaction (TW-661), falling back to the two service inserts
    # when the RPC is unavailable. Each row records the wave that
    # admitted THAT member (Section 7.7), in both paths.
    rpc_rows = _try_couple_rpc(
        db,
        {
            "p_event_id": event["id"],
            "p_user_id": ctx.user_id,
            "p_partner_id": partner_id,
            "p_couple_link_id": link["id"],
            "p_user_status": _initial_status(db, event, ctx.user_id, now),
            "p_partner_status": _initial_status(db, event, partner_id, now),
            "p_rsvp_window": rsvp_window,
            "p_partner_rsvp_window": partner_window,
            "p_user_plus_one_of": plus_one_of,
            "p_now": now,
        },
    )
    if rpc_rows is not None:
        own = next((r for r in rpc_rows if r["user_id"] == ctx.user_id), rpc_rows[0])
        return _rsvp_out(own)
    own = _create_rsvp_row(
        db,
        event,
        ctx.user_id,
        now,
        couple_link_id=link["id"],
        plus_one_of=plus_one_of,
        rsvp_window=rsvp_window,
    )
    _create_rsvp_row(
        db,
        event,
        partner_id,
        now,
        couple_link_id=link["id"],
        rsvp_window=partner_window,
    )
    return _rsvp_out(own)


def decide_rsvp(
    db, host_user_id: UUID, rsvp_id: UUID, payload: models.RsvpDecision, *, now=None
) -> dict:
    ctx = get_member_context(db, host_user_id)
    _require_voice(ctx)
    row = _fetch_one(db, "rsn_rsvps", id=str(rsvp_id))
    if row is None:
        raise NotFoundError()
    event = _fetch_one(db, "rsn_events", id=row["event_id"])
    if event is None:
        raise NotFoundError()
    if event["host_user_id"] != ctx.user_id:
        raise ForbiddenError("only the host decides a requested RSVP")
    _require_not_group_banned(ctx, event["group_id"])
    if row.get("status") != "requested":
        raise ConflictError("only a requested RSVP awaits a host decision")
    now = _resolve_now(now)
    if payload.decision == "decline":
        patch = {
            "status": "declined",
            "host_decided_by": ctx.user_id,
            "host_decided_at": now,
        }
    else:
        capacity = event.get("capacity")
        status = "going"
        if capacity is not None and _seats_taken(db, event, now) >= capacity:
            status = "waitlist"
        patch = {
            "status": status,
            "host_decided_by": ctx.user_id,
            "host_decided_at": now,
        }
    updated = _update_by_id(db, "rsn_rsvps", row["id"], patch)
    return _rsvp_out(updated or {**row, **patch})


def withdraw_rsvp(db, user_id: UUID, rsvp_id: UUID, *, now=None) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    row = _fetch_one(db, "rsn_rsvps", id=str(rsvp_id))
    if row is None:
        raise NotFoundError()
    if row["user_id"] != ctx.user_id:
        raise ForbiddenError("a member withdraws only their own RSVP")
    if row.get("status") not in ("going", "waitlist", "requested"):
        raise ConflictError(f"RSVP is {row.get('status')}")
    now = _resolve_now(now)
    was_going = row.get("status") == "going"
    # The schema has no "withdrawn" status: a member withdrawal
    # writes "declined" with host_decided_by left null, which is
    # what distinguishes it from a host decline in the raw rows.
    updated = _update_by_id(db, "rsn_rsvps", row["id"], {"status": "declined"})
    if was_going:
        event = _fetch_one(db, "rsn_events", id=row["event_id"])
        if event is not None:
            _promote_waitlist(db, event, now)
    return _rsvp_out(updated or {**row, "status": "declined"})


def _promote_waitlist(db, event: dict, now: datetime) -> None:
    """Fill freed seats from the waitlist in Section 7.5 order:
    safety band first, then RSVP time. Restricted-band members are
    never promoted into a seat they could not claim directly."""
    capacity = event.get("capacity")
    if capacity is None:
        return
    while _seats_taken(db, event, now) < capacity:
        waiters = [
            r
            for r in _fetch(db, "rsn_rsvps", event_id=event["id"])
            if r.get("status") == "waitlist"
        ]
        if not waiters:
            return

        def sort_key(item):
            idx, waiter = item
            scores = _fetch_one(db, "rsn_trust_scores", user_id=waiter["user_id"])
            band = scores.get("band") if scores else "good_standing"
            return (
                TRUST_BAND_PROMOTION_ORDER.get(band or "good_standing", 1),
                _parse_ts(waiter.get("created_at")) or now,
                idx,
            )

        ordered = [w for _, w in sorted(enumerate(waiters), key=sort_key)]
        promoted = False
        for waiter in ordered:
            scores = _fetch_one(db, "rsn_trust_scores", user_id=waiter["user_id"])
            band = scores.get("band") if scores else "good_standing"
            if band == "restricted":
                continue
            _update_by_id(
                db,
                "rsn_rsvps",
                waiter["id"],
                {"status": "going", "rsvp_window": "waitlist_promotion"},
            )
            promoted = True
            break
        if not promoted:
            return


# ---------------------------------------------------------------------------
# Location reveal: the only path an exact location ever leaves this
# layer. Every condition is re-evaluated at request time (Sections
# 5.9 and 8), failures answer one generic refusal, and every success
# writes its evidence row before the payload is returned.
# ---------------------------------------------------------------------------


def reveal_event_location(db, user_id: UUID, event_id: UUID, *, now=None) -> dict:
    ctx = get_member_context(db, user_id)
    _require_not_banned(ctx)
    event = _fetch_one(db, "rsn_events", id=str(event_id))
    if event is None:
        raise NotFoundError()
    group = _fetch_one(db, "rsn_groups", id=event["group_id"])
    if group is None or not _can_view_event(db, ctx, event, group):
        raise NotFoundError()
    now = _resolve_now(now)
    starts = _parse_ts(event.get("starts_at"))
    ends = _parse_ts(event.get("ends_at"))
    window = (
        HOME_REVEAL_WINDOW if event["venue_type"] == "home" else VENUE_REVEAL_WINDOW
    )
    if starts is None or now < starts - window or (ends is not None and now > ends):
        raise ForbiddenError("location is not available")
    viewer_profile = _fetch_one(db, "rsn_profiles", user_id=ctx.user_id)
    if (
        viewer_profile is None
        or not str(viewer_profile.get("display_name") or "").strip()
    ):
        # TW-1501 (Phase 1 finding X6): the payload below carries the
        # viewer's display name as the Section 8 watermark. A viewer
        # with no profile has no name to watermark with; refuse rather
        # than let the watermark silently disappear. This binds every
        # viewer, the host included: the first build gated only the
        # non-host path, and Rosa's gate probe showed a host revealing
        # their own event still shipped watermark_display_name as None.
        raise ForbiddenError("location is not available")
    if ctx.user_id != event["host_user_id"]:
        if not ctx.can_write or ctx.band_rank == 0:
            raise ForbiddenError("location is not available")
        membership = _membership(db, group["id"], ctx.user_id)
        if membership is None or membership.get("status") != "active":
            raise ForbiddenError("location is not available")
        if ctx.trust_band == "restricted":
            raise ForbiddenError("location is not available")
        if ctx.restricted or ctx.suspended:
            # TW-1498 (Phase 1 finding X3): a Safety Desk restriction
            # or suspension binds at reveal time too. New RSVPs were
            # already refused, but the exact address of an event the
            # member joined before the sanction must not leak either.
            # The suspension half is belt-and-braces (can_write above
            # already excludes suspended members); the restriction
            # half is the hole this closes. Same generic refusal as
            # every other reveal failure.
            raise ForbiddenError("location is not available")
        rsvp = _fetch_one(db, "rsn_rsvps", event_id=event["id"], user_id=ctx.user_id)
        if rsvp is None or rsvp.get("status") != "going":
            raise ForbiddenError("location is not available")
        host_decided = rsvp.get("host_decided_by") is not None
        close_friend = _is_close_friend(db, event["host_user_id"], ctx.user_id)
        if event["min_tier_view"] == "host_approved" and not (
            host_decided or close_friend
        ):
            raise ForbiddenError("location is not available")
        if event["venue_type"] == "home" and not (host_decided or close_friend):
            # A home address reaches only the host's close friends
            # and host-approved confirmed guests (TW-660 brief).
            raise ForbiddenError("location is not available")
    location = _event_location_row(db, event["id"])
    if location is None:
        raise ForbiddenError("location is not available")
    _insert(
        db,
        "rsn_location_reveals",
        {
            "id": str(uuid4()),
            "event_id": event["id"],
            "user_id": ctx.user_id,
            "revealed_at": now,
        },
    )
    profile = _fetch_one(db, "rsn_profiles", user_id=ctx.user_id)
    return {
        "event_id": event["id"],
        "venue_name": location.get("venue_name"),
        "street_address": location["street_address"],
        "latitude": location["latitude"],
        "longitude": location["longitude"],
        "arrival_instructions": location.get("arrival_instructions"),
        # Section 8: the revealed view carries the viewer's display
        # name as a visible watermark; screenshots cannot be
        # prevented, so attribution does the deterring.
        "watermark_display_name": profile.get("display_name") if profile else None,
    }


# ---------------------------------------------------------------------------
# Gold listings on the member surface: read-only facts from the
# TW-651 index. Claiming is out of scope here; a listing that exists
# in gold is unclaimed by construction (the publish step owns gold).
# The payload is the public fact set: no street address and no
# coordinates leave through the member API (Section 10 owns the
# public map surface; the member's need is discovery, not the door).
# ---------------------------------------------------------------------------


def _listing_card(row: dict) -> dict:
    return {
        "listing_id": row["listing_id"],
        "title": row["title"],
        "starts_at": _iso(row.get("starts_at")),
        "ends_at": _iso(row.get("ends_at")),
        "venue_name": row.get("venue_name"),
        "city": row.get("city"),
        "neighborhood": row.get("neighborhood"),
        "category": row.get("category"),
        "min_age_band": row.get("min_age_band"),
        "band_label": BAND_LABEL.get(row.get("min_age_band") or ""),
        "attribution_text": row.get("attribution_text"),
        "primary_source_url": row.get("primary_source_url"),
    }


def _listing_visible(ctx: MemberContext, row: dict) -> bool:
    band = row.get("min_age_band")
    if ctx.band_rank == 0:
        # Skeleton and bandless viewers: lowest band only, unrated
        # excluded (Sections 5.9 and 5.11 fail-closed).
        return band == "age_16_plus"
    if band is None:
        # Unrated content is invisible below the top band.
        return ctx.band_rank >= BAND_RANK["age_21_plus"]
    return ctx.band_rank >= MIN_BAND_RANK[band]


# TW-1828: a listing with no end time counts as over this long
# after it starts, so a stale card never sits in Tonight forever.
LISTING_DEFAULT_SPAN = timedelta(hours=6)


def _listing_over(row: dict, now: datetime) -> bool:
    ends = _parse_ts(row.get("ends_at"))
    if ends is None:
        starts = _parse_ts(row.get("starts_at"))
        if starts is None:
            return False
        ends = starts + LISTING_DEFAULT_SPAN
    return ends < now


def list_listings(db, viewer_user_id: UUID, *, now=None) -> list[dict]:
    """The member's nights: band-visible listings that have not
    ended yet, soonest first (TW-1828: ended listings drop off the
    list; a direct get_listing read still resolves them)."""
    ctx = get_member_context(db, viewer_user_id)
    _require_not_banned(ctx)
    now = _resolve_now(now)
    rows = _fetch(db, "evt_gold_listings")
    visible = [
        r for r in rows if _listing_visible(ctx, r) and not _listing_over(r, now)
    ]
    visible.sort(key=lambda r: _parse_ts(r.get("starts_at")) or now)
    return [_listing_card(r) for r in visible]


def get_listing(db, viewer_user_id: UUID, listing_id, *, now=None) -> dict:
    ctx = get_member_context(db, viewer_user_id)
    _require_not_banned(ctx)
    row = _fetch_one(db, "evt_gold_listings", listing_id=str(listing_id))
    if row is None or not _listing_visible(ctx, row):
        raise NotFoundError()
    return _listing_card(row)


# ---------------------------------------------------------------------------
# The safety check-in loop (TW-673, Phase 5; spec Section 7).
#
# Stage 1 geo arrival: the geofence verdict is computed ON-DEVICE.
# This layer receives a verdict, an accuracy bucket, and a
# timestamp (models.CheckinCreate has no coordinate field, and
# rsn_checkins has no coordinate column): there is nothing here
# that could store a location diary even if a caller wanted one.
# Stage 2 encounter confirms keep identity honest socially: a "no"
# on identity is a strike on the subject's ledger and opens a
# verification review (the strike event plus the confirm row are
# the review record the Phase 6 safety console consumes; RSN never
# writes into the verify service's session-bound bronze signals).
# Stage 3 welfare records are enums and timestamps only. Stage 4
# write-ups feed reputation through the trust ledger, and standing
# is recomputed from the records: it accrues only from showing up.
# ---------------------------------------------------------------------------

ARRIVAL_WINDOW_EARLY = timedelta(minutes=30)
ARRIVAL_CLASS_LATE_AFTER = timedelta(minutes=30)
# Proof quality (Section 7.5): a host-confirmed arrival outweighs a
# geo_soft verdict in the trust model. qr_strong carries NO weight
# here on purpose: it is refused in create_checkin until the venue
# token registry lands (Rosa TW-673 M3), so no code path can record
# an unvalidated QR assertion at any weight, let alone strong.
CHECKIN_WEIGHTS = {"geo_soft": 2, "host_confirm": 3}
IDENTITY_CONFIRM_WEIGHT = 1
IDENTITY_STRIKE_WEIGHT = -10
NO_SHOW_WEIGHT = -3
REVIEW_WEIGHTS = {True: 1, False: -1, None: 0}
HELP_OPTIONS = (
    "notify_trusted_contact",
    "share_location_with_trusted_contact",
    "exit_help",
    "emergency_services",
)


def _append_trust_event(
    db, user_id: str, event_type: str, weight, *, ref_type, ref_id, now
) -> dict:
    return _insert(
        db,
        "rsn_trust_events",
        {
            "id": str(uuid4()),
            "user_id": user_id,
            "event_type": event_type,
            "weight": weight,
            "ref_type": ref_type,
            "ref_id": str(ref_id) if ref_id else None,
            "created_at": now,
        },
    )


def _trust_event_exists(db, user_id: str, event_type: str, ref_id) -> bool:
    for row in _fetch(db, "rsn_trust_events", user_id=user_id):
        if row.get("event_type") == event_type and row.get("ref_id") == str(ref_id):
            return True
    return False


def _event_group_or_404(db, event_id) -> tuple[dict, dict]:
    event = _fetch_one(db, "rsn_events", id=str(event_id))
    if event is None:
        raise NotFoundError()
    group = _fetch_one(db, "rsn_groups", id=event["group_id"])
    if group is None:
        raise NotFoundError()
    return event, group


def _going_rsvp(db, event_id, user_id: str) -> dict | None:
    row = _fetch_one(db, "rsn_rsvps", event_id=str(event_id), user_id=user_id)
    if row is not None and row.get("status") == "going":
        return row
    return None


def _checkin_row(db, event_id, user_id: str) -> dict | None:
    return _fetch_one(db, "rsn_checkins", event_id=str(event_id), user_id=user_id)


def _arrival_class(event: dict, now: datetime) -> str:
    starts = _parse_ts(event.get("starts_at"))
    if starts is None or now < starts:
        return "early"
    if now > starts + ARRIVAL_CLASS_LATE_AFTER:
        return "late"
    return "on_time"


def _checkin_out(row: dict, event: dict, now: datetime) -> dict:
    return {
        "id": row["id"],
        "event_id": row["event_id"],
        "user_id": row["user_id"],
        "proof_type": row["proof_type"],
        "arrived_at": _iso(row.get("arrived_at")),
        "arrival_class": _arrival_class(event, _parse_ts(row.get("arrived_at")) or now),
    }


def _require_arrival_window(event: dict, now: datetime) -> None:
    starts = _parse_ts(event.get("starts_at"))
    ends = _parse_ts(event.get("ends_at"))
    if starts is None or now < starts - ARRIVAL_WINDOW_EARLY:
        raise ConflictError("the arrival window has not opened for this event")
    if ends is not None and now > ends:
        raise ConflictError("the event has ended; check-in is closed")


def _record_checkin(db, event: dict, user_id: str, proof_type: str, now) -> dict:
    existing = _checkin_row(db, event["id"], user_id)
    if existing is not None:
        return _checkin_out(existing, event, now)
    row = _insert(
        db,
        "rsn_checkins",
        {
            "id": str(uuid4()),
            "event_id": event["id"],
            "user_id": user_id,
            "proof_type": proof_type,
            "arrived_at": now,
            "departed_at": None,
        },
    )
    _append_trust_event(
        db,
        user_id,
        "checkin_completed",
        CHECKIN_WEIGHTS[proof_type],
        ref_type="event",
        ref_id=event["id"],
        now=now,
    )
    return _checkin_out(row, event, now)


def create_checkin(
    db, user_id: UUID, payload: models.CheckinCreate, *, now=None
) -> dict:
    """Stage 1: a member's own arrival, by geo verdict.

    host_confirm is refused here by design: the model contract says
    a host confirmation carries nothing the member asserts, so it
    can only be recorded by the host (host_confirm_checkin below).
    qr_strong is refused until the venue token registry lands
    (Rosa TW-673 M3): Section 7.1's strong proof is the host's
    issued venue QR code, and a non-empty string from the member's
    own client proves nothing, so an unvalidated QR assertion is
    never recorded as a check-in at any weight. The token value is
    never stored either way (rsn_checkins has no token column)."""
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    if payload.proof_type == "host_confirm":
        raise ForbiddenError(
            "host confirmation is recorded by the host, never self-asserted"
        )
    event, group = _event_group_or_404(db, payload.event_id)
    if not _can_view_event(db, ctx, event, group):
        raise NotFoundError()
    if event["status"] != "published":
        raise ConflictError(f"event is {event['status']}")
    now = _resolve_now(now)
    _require_arrival_window(event, now)
    if ctx.user_id != event["host_user_id"]:
        if ctx.trust_band == "restricted":
            raise ForbiddenError(
                "restricted-band members arrive by host confirmation at the door"
            )
        if _going_rsvp(db, event["id"], ctx.user_id) is None:
            raise ForbiddenError("check-in requires a going RSVP")
    if payload.proof_type == "qr_strong":
        raise ForbiddenError(
            "venue QR check-in is not yet available: QR tokens are "
            "unvalidated until the venue token registry lands; check "
            "in by geo verdict or host confirmation at the door"
        )
    if payload.proof_type == "geo_soft":
        if payload.within_geofence is not True:
            raise ForbiddenError("geofence verdict is outside the venue geofence")
        if payload.observed_at is not None and payload.observed_at > (
            now + timedelta(minutes=5)
        ):
            raise ConflictError("observed_at is in the future")
        starts = _parse_ts(event.get("starts_at"))
        if (
            payload.observed_at is not None
            and starts is not None
            and payload.observed_at < starts - ARRIVAL_WINDOW_EARLY
        ):
            raise ConflictError(
                "observed_at predates the arrival window: a verdict "
                "observed before the window opened is not an arrival verdict"
            )
    return _record_checkin(db, event, ctx.user_id, payload.proof_type, now)


def host_confirm_checkin(
    db, host_user_id: UUID, event_id: UUID, subject_id: UUID, *, now=None
) -> dict:
    """The door path: the event's host stamps an attendee's arrival.
    This is the strong corroboration in the trust model and the
    only arrival path open to a restricted-band member."""
    ctx = get_member_context(db, host_user_id)
    _require_voice(ctx)
    event, _group = _event_group_or_404(db, event_id)
    if event["host_user_id"] != ctx.user_id:
        raise ForbiddenError("only the event host confirms arrivals at the door")
    _require_not_group_banned(ctx, _group["id"])
    if event["status"] != "published":
        raise ConflictError(f"event is {event['status']}")
    now = _resolve_now(now)
    _require_arrival_window(event, now)
    subject = get_member_context(db, subject_id)
    if subject.banned:
        raise ForbiddenError("account refused")
    if subject.is_group_banned(_group["id"]):
        raise ForbiddenError("banned from this group")
    if str(subject_id) != event["host_user_id"] and (
        _going_rsvp(db, event["id"], str(subject_id)) is None
    ):
        raise ForbiddenError("host confirmation requires a going RSVP")
    return _record_checkin(db, event, str(subject_id), "host_confirm", now)


# ---------------------------------------------------------------------------
# Stage 2: encounter confirms (Section 7.2)
# ---------------------------------------------------------------------------


def _confirm_out(row: dict, *, review_opened: bool) -> dict:
    return {
        "id": row["id"],
        "event_id": row["event_id"],
        "confirmer_id": row["confirmer_id"],
        "subject_id": row["subject_id"],
        "met_them": row["met_them"],
        "identity_matched": row.get("identity_matched"),
        "identity_review_opened": review_opened,
        "created_at": _iso(row.get("created_at")),
    }


def record_encounter_confirm(
    db, user_id: UUID, payload: models.EncounterConfirmCreate, *, now=None
) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    event, group = _event_group_or_404(db, payload.event_id)
    if not _can_view_event(db, ctx, event, group):
        raise NotFoundError()
    subject_id = str(payload.subject_id)
    if subject_id == ctx.user_id:
        raise ForbiddenError("a member cannot confirm an encounter with themselves")
    if _blocked_between(db, ctx.user_id, subject_id):
        raise NotFoundError()
    if _checkin_row(db, event["id"], ctx.user_id) is None:
        raise ForbiddenError(
            "encounter confirms are written from the room: check in first"
        )
    subject_checkin = _checkin_row(db, event["id"], subject_id)
    subject_rsvp = _fetch_one(db, "rsn_rsvps", event_id=event["id"], user_id=subject_id)
    if (
        subject_checkin is None
        and subject_rsvp is None
        and subject_id != event["host_user_id"]
    ):
        raise NotFoundError()
    existing = None
    for row in _fetch(db, "rsn_encounter_confirms", event_id=event["id"]):
        if row["confirmer_id"] == ctx.user_id and row["subject_id"] == subject_id:
            existing = row
            break
    if existing is not None:
        if (
            existing.get("met_them") == payload.met_them
            and existing.get("identity_matched") == payload.identity_matched
        ):
            return _confirm_out(
                existing, review_opened=existing.get("identity_matched") is False
            )
        raise ConflictError("this encounter was already confirmed differently")
    now = _resolve_now(now)
    row = _insert(
        db,
        "rsn_encounter_confirms",
        {
            "id": str(uuid4()),
            "event_id": event["id"],
            "confirmer_id": ctx.user_id,
            "subject_id": subject_id,
            "met_them": payload.met_them,
            "identity_matched": payload.identity_matched,
            "created_at": now,
        },
    )
    review_opened = False
    if payload.met_them is False and subject_checkin is None:
        # A "did not meet them" against a member with no arrival of
        # their own is the possible no-show / phantom signal.
        if not _trust_event_exists(db, subject_id, "no_show", event["id"]):
            _append_trust_event(
                db,
                subject_id,
                "no_show",
                NO_SHOW_WEIGHT,
                ref_type="event",
                ref_id=event["id"],
                now=now,
            )
    if payload.identity_matched is False:
        # The identity strike: a trust event against the subject and
        # an automatically opened verification review. One strike
        # starts the review; it does not convict.
        _append_trust_event(
            db,
            subject_id,
            "identity_strike",
            IDENTITY_STRIKE_WEIGHT,
            ref_type="encounter_confirm",
            ref_id=row["id"],
            now=now,
        )
        review_opened = True
        recompute_member_standing(db, subject_id, now=now)
    elif payload.met_them is True and payload.identity_matched is True:
        _append_trust_event(
            db,
            subject_id,
            "identity_confirm_positive",
            IDENTITY_CONFIRM_WEIGHT,
            ref_type="encounter_confirm",
            ref_id=row["id"],
            now=now,
        )
    return _confirm_out(row, review_opened=review_opened)


# ---------------------------------------------------------------------------
# Stage 3: welfare checks (Section 7.3). Records are enums and
# timestamps only. TW-1496: the escalation EXECUTES. On need_help,
# a silent alert, or two unanswered prompts, the server opens a
# priority Safety Desk case, freezes the session's welfare records
# into an evidence packet under legal hold, and enqueues a Notify
# message to the member's trusted contact. The response reports
# only what actually happened (notify_status: sent, queued, or
# no_contact_on_file). It never dispatches rescue, and no state
# anywhere claims a notification that has not been sent.
# ---------------------------------------------------------------------------


def _welfare_out(row: dict, escalation: dict | None) -> dict:
    return {
        "id": row["id"],
        "event_id": row["event_id"],
        "user_id": row["user_id"],
        "prompted_at": _iso(row.get("prompted_at")),
        "response": row.get("response"),
        "help_action": row.get("help_action") or "none",
        "responded_at": _iso(row.get("responded_at")),
        "escalation": escalation,
    }


# ---------------------------------------------------------------------------
# Trusted contacts (TW-1496): the member-settable record the
# welfare flow notifies. Only the channel hash is ever stored.
# ---------------------------------------------------------------------------


def _normalize_channel(channel: str) -> str:
    """Canonicalize a contact channel. Email channels fold case;
    phone channels fold to digits (a bare 10-digit number gains
    the leading 1), so the same channel written two ways is one
    contact. This normalized string is the channel's identity:
    it is what gets hashed for storage, and (TW-1750) what the
    Notify-side directory records for delivery."""
    text = channel.strip()
    if "@" in text:
        return text.lower()
    digits = "".join(c for c in text if c.isdigit())
    if len(digits) == 10:
        digits = "1" + digits
    return digits


def _channel_hash(channel: str) -> str:
    """The storage hash of a contact channel: sha256 of its
    normalized form. The raw channel is never stored here."""
    return hashlib.sha256(_normalize_channel(channel).encode("utf-8")).hexdigest()


def _trusted_contact_out(row: dict) -> dict:
    return {
        "id": row["id"],
        "contact_name": row["contact_name"],
        "relationship": row.get("relationship"),
        "created_at": _iso(row.get("created_at")),
    }


def add_trusted_contact(
    db, user_id: UUID, payload: models.TrustedContactCreate, *, now=None
) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    channel_hash = _channel_hash(payload.contact_channel)
    existing = _fetch_one(
        db,
        "rsn_trusted_contacts",
        user_id=ctx.user_id,
        contact_channel_hash=channel_hash,
    )
    if existing is not None:
        # TW-1750: re-adding backfills the Notify-side directory
        # for a contact added before provisioning existed.
        _provision_channel_directory(channel_hash, payload.contact_channel)
        return _trusted_contact_out(existing)
    row = _insert(
        db,
        "rsn_trusted_contacts",
        {
            "id": str(uuid4()),
            "user_id": ctx.user_id,
            "contact_name": payload.contact_name,
            "contact_channel_hash": channel_hash,
            "relationship": payload.relationship,
            "created_at": _resolve_now(now),
        },
    )
    _provision_channel_directory(channel_hash, payload.contact_channel)
    return _trusted_contact_out(row)


def _provision_channel_directory(channel_hash: str, raw_channel: str) -> None:
    """TW-1750: record hash -> channel in the Notify-side
    channel directory. This call is the ONLY place the
    plaintext channel leaves this layer, and it goes to the
    Notify layer's own store (channel_directory), never into
    the Social schema. Best-effort by contract: record_channel
    never raises, and a failed provision leaves the delivery
    worker at its honest channel_unresolved — it never breaks
    the member's add."""
    channel_directory.record_channel(channel_hash, _normalize_channel(raw_channel))


def list_trusted_contacts(db, user_id: UUID, *, now=None) -> list[dict]:
    ctx = get_member_context(db, user_id)
    _require_not_banned(ctx)
    rows = _fetch(db, "rsn_trusted_contacts", user_id=ctx.user_id)
    rows.sort(key=lambda r: str(r.get("created_at") or ""))
    return [_trusted_contact_out(r) for r in rows]


def _trusted_contact_row(db, user_id: str) -> dict | None:
    rows = _fetch(db, "rsn_trusted_contacts", user_id=user_id)
    if not rows:
        return None
    rows.sort(key=lambda r: str(r.get("created_at") or ""))
    return rows[0]


# ---------------------------------------------------------------------------
# Notify seam (TW-1496): rsn_notifications is the outbox between
# this service and the Notify delivery layer (migration_social_
# v4). The service enqueues; the delivery layer sends and records
# the outcome through mark_notification_sent, the ONLY writer of
# a 'sent' status. Until a delivery worker exists, an enqueued
# message honestly sits at 'queued'.
# ---------------------------------------------------------------------------


def enqueue_notification(
    db,
    *,
    user_id: str,
    kind: str,
    contact_row: dict | None,
    event_id,
    case_ref,
    now: datetime,
) -> dict:
    return _insert(
        db,
        "rsn_notifications",
        {
            "id": str(uuid4()),
            "user_id": user_id,
            "kind": kind,
            "trusted_contact_id": contact_row["id"] if contact_row else None,
            "contact_channel_hash": (
                contact_row["contact_channel_hash"] if contact_row else None
            ),
            "event_id": str(event_id) if event_id else None,
            "case_ref": str(case_ref) if case_ref else None,
            "status": "queued",
            "created_at": now,
            "sent_at": None,
        },
    )


def mark_notification_sent(db, notification_id, *, now=None) -> dict:
    """The Notify delivery layer's completion hook: a send that
    actually happened is recorded here, and only here."""
    row = _fetch_one(db, "rsn_notifications", id=str(notification_id))
    if row is None:
        raise NotFoundError()
    now = _resolve_now(now)
    updated = _update_by_id(
        db, "rsn_notifications", row["id"], {"status": "sent", "sent_at": now}
    )
    return updated or {**row, "status": "sent", "sent_at": now}


# ---------------------------------------------------------------------------
# The executed escalation (TW-1496). Every step is idempotent: a
# member who asks twice, or a console read after the fact, lands
# on the same case, packet, and notification.
# ---------------------------------------------------------------------------

_WELFARE_CASE_MARKER = "WELFARE ESCALATION (priority)"


def _welfare_case_for(db, member_id: str, event_id) -> dict | None:
    rows = _fetch(db, "rsn_reports", reporter_id=member_id, target_id=str(event_id))
    for row in rows:
        if row.get("status") in ("open", "triaged") and str(
            row.get("description") or ""
        ).startswith(_WELFARE_CASE_MARKER):
            return row
    return None


def _open_welfare_case(db, *, member_id: str, event: dict, reason: str, now) -> dict:
    existing = _welfare_case_for(db, member_id, event["id"])
    if existing is not None:
        return existing
    row = _insert(
        db,
        "rsn_reports",
        {
            "id": str(uuid4()),
            "reporter_id": member_id,
            "subject_user_id": member_id,
            "target_type": "event",
            "target_id": event["id"],
            "category": "other_serious",
            "description": (
                f"{_WELFARE_CASE_MARKER}: {reason} during event "
                f"{event['id']}. Opened automatically by the welfare "
                "flow; the member asked for help or did not answer."
            ),
            "status": "open",
            "assigned_to": None,
            # No metro on purpose: ambassador queue scoping fails
            # closed on a metro-less case, so a welfare case is
            # staff-queue only (the _report_metro rule).
            "metro": None,
            "resolution_note": None,
            "created_at": now,
            "resolved_at": None,
        },
    )
    _audit(db, member_id, "welfare.escalated", f"report:{row['id']}", reason, now=now)
    return row


def _freeze_welfare_evidence(db, *, member_id: str, case: dict, event_id, now) -> dict:
    existing = _fetch_one(
        db, "rsn_evidence_packets", case_type="report", case_ref=case["id"]
    )
    if existing is not None:
        return existing
    rows = _fetch(db, "rsn_welfare_checks", event_id=str(event_id), user_id=member_id)
    rows.sort(key=lambda r: str(r.get("prompted_at") or ""))
    items: list[dict] = []
    prev_hash = None
    added_at = now.isoformat()
    for r in rows:
        content = json.dumps(
            {
                "id": r["id"],
                "event_id": r["event_id"],
                "user_id": r["user_id"],
                "prompted_at": _iso(r.get("prompted_at")),
                "response": r.get("response"),
                "help_action": r.get("help_action"),
                "responded_at": _iso(r.get("responded_at")),
            },
            sort_keys=True,
        )
        content_sha256 = hashlib.sha256(content.encode("utf-8")).hexdigest()
        item_hash = safety.evidence_item_hash(
            prev_hash,
            kind="welfare_check",
            ref=r["id"],
            content_sha256=content_sha256,
            actor=member_id,
            added_at=added_at,
        )
        items.append(
            {
                "kind": "welfare_check",
                "ref": r["id"],
                "content_sha256": content_sha256,
                "note": "welfare record frozen at escalation",
                "added_by": member_id,
                "added_at": added_at,
                "item_hash": item_hash,
                "prev_hash": prev_hash,
            }
        )
        prev_hash = item_hash
    packet = _insert(
        db,
        "rsn_evidence_packets",
        {
            "id": str(uuid4()),
            "case_type": "report",
            "case_ref": case["id"],
            "snapshot_manifest": {"items": items, "chain_head": prev_hash},
            "created_by": member_id,
            "created_at": now,
            # Legal hold IS the freeze: attach_evidence refuses a
            # held packet, so the snapshot cannot be amended.
            "legal_hold": True,
            "retention_until": now + timedelta(days=365),
        },
    )
    _audit(
        db,
        member_id,
        "welfare.evidence_frozen",
        f"packet:{packet['id']}",
        f"items={len(items)}",
        now=now,
    )
    return packet


def _execute_welfare_escalation(
    db, *, member_id: str, event: dict, reason: str, now: datetime
) -> dict:
    case = _open_welfare_case(
        db, member_id=member_id, event=event, reason=reason, now=now
    )
    packet = _freeze_welfare_evidence(
        db, member_id=member_id, case=case, event_id=event["id"], now=now
    )
    contact = _trusted_contact_row(db, member_id)
    notify_status = "no_contact_on_file"
    if contact is not None:
        note = next(
            (
                n
                for n in _fetch(db, "rsn_notifications", case_ref=case["id"])
                if n.get("trusted_contact_id") == contact["id"]
            ),
            None,
        )
        if note is None:
            note = enqueue_notification(
                db,
                user_id=member_id,
                kind="welfare_trusted_contact",
                contact_row=contact,
                event_id=event["id"],
                case_ref=case["id"],
                now=now,
            )
        notify_status = note.get("status") or "queued"
    return {
        "reason": reason,
        "help_options": list(HELP_OPTIONS),
        "case_id": case["id"],
        "evidence_packet_id": packet["id"],
        "evidence_frozen": bool(packet.get("legal_hold")),
        "notify_status": notify_status,
        "dispatches_rescue": False,
        "recorded_at": _iso(now),
    }


def _escalation_for(db, event_id, user_id: str, now: datetime) -> dict | None:
    rows = _fetch(db, "rsn_welfare_checks", event_id=str(event_id), user_id=user_id)
    reason = None
    if any(r.get("help_action") == "silent_alert" for r in rows):
        reason = "silent_alert"
    elif any(r.get("response") == "need_help" for r in rows):
        reason = "need_help"
    else:
        unanswered = [r for r in rows if r.get("response") is None]
        if len(unanswered) >= 2:
            reason = "no_response"
    if reason is None:
        return None
    event = _fetch_one(db, "rsn_events", id=str(event_id))
    if event is None:
        return None
    return _execute_welfare_escalation(
        db, member_id=user_id, event=event, reason=reason, now=now
    )


def welfare_escalation(db, event_id: UUID, user_id: UUID, *, now=None) -> dict | None:
    """The escalation state of one member's welfare record on one
    event, readable by the safety console slice (Phase 6)."""
    return _escalation_for(db, event_id, str(user_id), _resolve_now(now))


def prompt_welfare_check(db, event_id: UUID, user_id: UUID, *, now=None) -> dict:
    """Record one welfare prompt (scheduler tick / safety button).
    Prompts are production records, not sends: Notify delivery is
    the scheduler's concern (Section 7.6)."""
    event, _group = _event_group_or_404(db, event_id)
    if _checkin_row(db, event["id"], str(user_id)) is None:
        raise ForbiddenError("welfare prompts go to checked-in attendees")
    now = _resolve_now(now)
    row = _insert(
        db,
        "rsn_welfare_checks",
        {
            "id": str(uuid4()),
            "event_id": event["id"],
            "user_id": str(user_id),
            "prompted_at": now,
            "response": None,
            "help_action": "none",
            "responded_at": None,
        },
    )
    # TW-1496: the second unanswered prompt is an escalation
    # trigger in its own right, so it executes here, on the prompt
    # path, not only when someone later reads the state.
    _escalation_for(db, event["id"], str(user_id), now)
    return _welfare_out(row, None)


def respond_welfare_check(
    db, user_id: UUID, payload: models.WelfareResponseIn, *, now=None
) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    event, group = _event_group_or_404(db, payload.event_id)
    if not _can_view_event(db, ctx, event, group):
        raise NotFoundError()
    if _checkin_row(db, event["id"], ctx.user_id) is None:
        raise ForbiddenError("welfare checks answer from the room: check in first")
    now = _resolve_now(now)
    pending = [
        r
        for r in _fetch(
            db, "rsn_welfare_checks", event_id=event["id"], user_id=ctx.user_id
        )
        if r.get("response") is None
    ]
    help_action = payload.help_action
    if help_action == "trusted_contact_notified":
        # TW-1496: a notification outcome is a server fact, never a
        # client claim. The member cannot record that a contact was
        # notified; the honest status is derived from the
        # rsn_notifications row in the escalation payload.
        help_action = "none"
    patch = {
        "response": payload.response,
        "help_action": help_action,
        "responded_at": now,
    }
    if pending:
        pending.sort(key=lambda r: _parse_ts(r.get("prompted_at")) or now)
        row = _update_by_id(db, "rsn_welfare_checks", pending[0]["id"], patch)
        row = row or {**pending[0], **patch}
    else:
        row = _insert(
            db,
            "rsn_welfare_checks",
            {
                "id": str(uuid4()),
                "event_id": event["id"],
                "user_id": ctx.user_id,
                "prompted_at": now,
                **patch,
            },
        )
    return _welfare_out(row, _escalation_for(db, event["id"], ctx.user_id, now))


# ---------------------------------------------------------------------------
# Session completion + Stage 4 write-ups (Sections 7.4, 7.5)
# ---------------------------------------------------------------------------


def complete_event(db, host_user_id: UUID, event_id: UUID, *, now=None) -> dict:
    """Close a session: the event completes, going RSVPs with no
    arrival become no-shows on the record and the ledger, and every
    attendee's standing is recomputed now that nights can count."""
    ctx = get_member_context(db, host_user_id)
    _require_voice(ctx)
    event, _group = _event_group_or_404(db, event_id)
    if event["host_user_id"] != ctx.user_id:
        raise ForbiddenError("only the host completes their event")
    _require_not_group_banned(ctx, _group["id"])
    if event["status"] != "published":
        raise ConflictError(f"event is {event['status']}")
    now = _resolve_now(now)
    updated = _update_by_id(db, "rsn_events", event["id"], {"status": "completed"})
    event = updated or {**event, "status": "completed"}
    no_show_ids: list[str] = []
    for rsvp_row in _fetch(db, "rsn_rsvps", event_id=event["id"]):
        if rsvp_row.get("status") != "going":
            continue
        member_id = rsvp_row["user_id"]
        if _checkin_row(db, event["id"], member_id) is not None:
            continue
        _update_by_id(db, "rsn_rsvps", rsvp_row["id"], {"status": "no_show"})
        if not _trust_event_exists(db, member_id, "no_show", event["id"]):
            _append_trust_event(
                db,
                member_id,
                "no_show",
                NO_SHOW_WEIGHT,
                ref_type="event",
                ref_id=event["id"],
                now=now,
            )
        no_show_ids.append(member_id)
    touched = {r["user_id"] for r in _fetch(db, "rsn_checkins", event_id=event["id"])}
    for member_id in touched | set(no_show_ids):
        recompute_member_standing(db, member_id, now=now)
    recompute_member_standing(db, ctx.user_id, now=now)
    return {
        "id": event["id"],
        "status": "completed",
        "no_show_user_ids": sorted(no_show_ids),
    }


def _review_out(row: dict) -> dict:
    return {
        "id": row["id"],
        "event_id": row["event_id"],
        "reviewer_id": row["reviewer_id"],
        "subject_type": row["subject_type"],
        "subject_id": row.get("subject_id"),
        "guest_pass_id": row.get("guest_pass_id"),
        "interaction_rating": row.get("interaction_rating"),
        "good_person": row.get("good_person"),
        "would_meet_again": row.get("would_meet_again"),
        "would_join_again": row.get("would_join_again"),
        "free_text": row.get("free_text"),
        "created_at": _iso(row.get("created_at")),
    }


def create_review(db, user_id: UUID, payload: models.ReviewCreate, *, now=None) -> dict:
    """Stage 4: the structured write-up. One live review per
    (event, reviewer, subject) triple, the latest submission
    counting (Section 7.5). Person-review free text is staff-side
    pattern data; no member surface in this slice serves it back
    to the subject (my_review_summary is aggregates only)."""
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    event, group = _event_group_or_404(db, payload.event_id)
    if not _can_view_event(db, ctx, event, group):
        raise NotFoundError()
    if event["status"] != "completed":
        raise ConflictError("write-ups open when the event has completed")
    if _checkin_row(db, event["id"], ctx.user_id) is None:
        raise ForbiddenError("write-ups are written by attendees: check in first")
    subject_id = str(payload.subject_id) if payload.subject_id else None
    if payload.subject_type == "person":
        if subject_id is None:
            raise ConflictError("a person review names its subject")
        if subject_id == ctx.user_id:
            raise ForbiddenError("a member cannot review themselves")
        # Section 7.5's rate is defined over reviews where reviewer
        # and subject both completed the session, so the subject
        # must have arrived (check-in) or hosted; an RSVP alone is
        # not attendance (Rosa TW-673 m2).
        attended = (
            subject_id == event["host_user_id"]
            or _checkin_row(db, event["id"], subject_id) is not None
        )
        if not attended:
            raise NotFoundError()
        if (
            payload.would_meet_again is None
            and payload.good_person is None
            and payload.interaction_rating is None
        ):
            raise ConflictError(
                "a person review carries at least one structured answer"
            )
    elif payload.subject_type == "event":
        if subject_id is not None:
            raise ConflictError("an event review carries no person subject")
        if payload.would_join_again is None:
            raise ConflictError("an event review answers would_join_again")
    else:  # guest_pass
        if payload.guest_pass_id is None:
            raise ConflictError("a guest review names its guest pass")
        guest_pass = _fetch_one(db, "rsn_guest_passes", id=str(payload.guest_pass_id))
        if guest_pass is None or guest_pass["event_id"] != event["id"]:
            raise NotFoundError()
    now = _resolve_now(now)
    fields = {
        "interaction_rating": payload.interaction_rating,
        "good_person": payload.good_person,
        "would_meet_again": payload.would_meet_again,
        "would_join_again": payload.would_join_again,
        "free_text": payload.free_text,
    }
    existing = None
    for row in _fetch(db, "rsn_reviews", event_id=event["id"]):
        if (
            row["reviewer_id"] != ctx.user_id
            or row["subject_type"] != payload.subject_type
        ):
            continue
        if payload.subject_type == "person" and row.get("subject_id") == subject_id:
            existing = row
            break
        if payload.subject_type == "event" and row.get("subject_id") is None:
            existing = row
            break
        if payload.subject_type == "guest_pass" and row.get("guest_pass_id") == str(
            payload.guest_pass_id
        ):
            existing = row
            break
    if existing is not None:
        updated = _update_by_id(db, "rsn_reviews", existing["id"], fields)
        if payload.subject_type == "person" and subject_id is not None:
            # The latest submission counts (Section 7.5) for the
            # ledger too, not just the row and the rates: the insert
            # wrote REVIEW_WEIGHTS[old answer], so an edit writes the
            # compensating review_received delta referencing the same
            # review row and recomputes the subject. Without this the
            # stored score keeps the first submission forever while
            # the summary reads the latest (Rosa TW-673 M1).
            delta = (
                REVIEW_WEIGHTS[payload.would_meet_again]
                - REVIEW_WEIGHTS[existing.get("would_meet_again")]
            )
            if delta != 0:
                _append_trust_event(
                    db,
                    subject_id,
                    "review_received",
                    delta,
                    ref_type="review",
                    ref_id=existing["id"],
                    now=now,
                )
            recompute_member_standing(db, subject_id, now=now)
        return _review_out(updated or {**existing, **fields})
    row = _insert(
        db,
        "rsn_reviews",
        {
            "id": str(uuid4()),
            "event_id": event["id"],
            "reviewer_id": ctx.user_id,
            "subject_id": subject_id,
            "subject_type": payload.subject_type,
            "guest_pass_id": str(payload.guest_pass_id)
            if payload.guest_pass_id
            else None,
            "created_at": now,
            **fields,
        },
    )
    if payload.subject_type == "person" and subject_id is not None:
        _append_trust_event(
            db,
            subject_id,
            "review_received",
            REVIEW_WEIGHTS[payload.would_meet_again],
            ref_type="review",
            ref_id=row["id"],
            now=now,
        )
        recompute_member_standing(db, subject_id, now=now)
    return _review_out(row)


def my_review_summary(db, user_id: UUID, *, now=None) -> dict:
    """A member's own reputation aggregate (Section 7.4): rates and
    counts over person reviews received. No reviewer identity, no
    free text: a reputation you can see and improve, not a dossier
    on who said what."""
    ctx = get_member_context(db, user_id)
    _require_not_banned(ctx)
    rows = [
        r
        for r in _fetch(db, "rsn_reviews", subject_id=ctx.user_id)
        if r.get("subject_type") == "person"
    ]
    wma = [r["would_meet_again"] for r in rows if r.get("would_meet_again") is not None]
    good = [r["good_person"] for r in rows if r.get("good_person") is not None]
    ratings = [
        r["interaction_rating"] for r in rows if r.get("interaction_rating") is not None
    ]
    return {
        "user_id": ctx.user_id,
        "reviews_received": len(rows),
        "would_meet_again_rate": (sum(1 for v in wma if v) / len(wma)) if wma else None,
        "good_person_rate": (sum(1 for v in good if v) / len(good)) if good else None,
        "average_interaction_rating": (sum(ratings) / len(ratings))
        if ratings
        else None,
    }


# ---------------------------------------------------------------------------
# Standing recompute (Section 7.5): the projection that turns loop
# records into tier, band, and score. Pure rules live in trust.py;
# this is the I/O that feeds them. Standing is earned only by
# showing up: nothing in this projection reads a payment, a post,
# or a hand-set tier, and a stored row claiming more than the
# records support is overwritten by the records.
# ---------------------------------------------------------------------------


def _project_member_stats(db, uid: str, now: datetime):
    """Project one member's loop records into (MemberStats,
    dormant_days, ledger). Pure I/O: no writes, no tier decision
    (trust.py decides), no stored-row trust."""
    from . import trust

    events = {r["id"]: r for r in _fetch(db, "rsn_events")}
    my_rsvps = _fetch(db, "rsn_rsvps", user_id=uid)
    my_checkins = _fetch(db, "rsn_checkins", user_id=uid)
    all_checkins = _fetch(db, "rsn_checkins")
    confirms = _fetch(db, "rsn_encounter_confirms", subject_id=uid)
    ledger = _fetch(db, "rsn_trust_events", user_id=uid)

    checked_in_events = {c["event_id"] for c in my_checkins}
    confirmed_events = {c["event_id"] for c in confirms if c.get("met_them") is True}

    def _night_completed(event_id: str) -> bool:
        event = events.get(event_id)
        if event is None or event.get("status") != "completed":
            return False
        if event_id not in checked_in_events:
            return False
        mine = [c for c in my_checkins if c["event_id"] == event_id]
        if any(c.get("proof_type") == "host_confirm" for c in mine):
            return True
        if event_id in confirmed_events:
            return True
        # The host's own night is corroborated by any other verified
        # attendee's arrival in their room.
        if event["host_user_id"] == uid:
            return any(
                c["event_id"] == event_id and c["user_id"] != uid for c in all_checkins
            )
        return False

    night_event_ids = {eid for eid in checked_in_events if _night_completed(eid)}
    completed_nights = len(night_event_ids)

    no_shows = 0
    for rsvp_row in my_rsvps:
        event = events.get(rsvp_row["event_id"])
        if rsvp_row.get("status") == "no_show":
            no_shows += 1
        elif (
            rsvp_row.get("status") == "going"
            and event is not None
            and event.get("status") == "completed"
            and rsvp_row["event_id"] not in checked_in_events
        ):
            no_shows += 1
    # Hosted events are the host's own obligation (Section 7.5).
    for event in events.values():
        if (
            event["host_user_id"] == uid
            and event.get("status") == "completed"
            and not any(
                c["event_id"] == event["id"] and c["user_id"] != uid
                for c in all_checkins
            )
            and event["id"] not in checked_in_events
        ):
            no_shows += 1

    reviews = [
        r
        for r in _fetch(db, "rsn_reviews", subject_id=uid)
        if r.get("subject_type") == "person"
    ]
    hosted_clean = 0
    for event in events.values():
        if event["host_user_id"] != uid or event.get("status") != "completed":
            continue
        if not any(
            c["event_id"] == event["id"] and c["user_id"] != uid for c in all_checkins
        ):
            continue
        if any(
            e.get("event_type") == "report_substantiated"
            and e.get("ref_id") == event["id"]
            for e in ledger
        ):
            continue
        hosted_clean += 1

    # Series streaks: walk each series' held instances in order from
    # the member's first attended one; a held instance they did not
    # complete a night at resets the current run (Section 7.5).
    best_streak = 0
    series_ids = {
        events[eid].get("series_id")
        for eid in night_event_ids
        if events.get(eid) and events[eid].get("series_id")
    }
    for series_id in series_ids:
        instances = sorted(
            (
                e
                for e in events.values()
                if e.get("series_id") == series_id
                and e.get("status") != "cancelled"
                and (_parse_ts(e.get("starts_at")) or now) <= now
            ),
            key=lambda e: _parse_ts(e.get("starts_at")) or now,
        )
        attended = [i for i, e in enumerate(instances) if e["id"] in night_event_ids]
        if not attended:
            continue
        run = 0
        for instance in instances[attended[0] :]:
            if instance["id"] in night_event_ids:
                run += 1
                best_streak = max(best_streak, run)
            else:
                run = 0

    state = _fetch_one(db, "vfy_verification_states", user_id=uid)
    verified_at = _parse_ts(state.get("verified_at")) if state else None
    tenure_days = max(0, (now - verified_at).days) if verified_at else 0

    stats = trust.MemberStats(
        completed_nights=completed_nights,
        no_shows=no_shows,
        reviews_received=len(reviews),
        would_meet_again_positive=sum(
            1 for r in reviews if r.get("would_meet_again") is True
        ),
        hosted_clean=hosted_clean,
        best_series_streak=best_streak,
        distinct_vouches=len(_fetch(db, "rsn_vouches", vouchee_id=uid)),
        tenure_days=tenure_days,
        substantiated_reports=sum(
            1 for e in ledger if e.get("event_type") == "report_substantiated"
        ),
        identity_strikes=sum(
            1 for e in ledger if e.get("event_type") == "identity_strike"
        ),
    )

    signals: list[datetime] = []
    for c in my_checkins:
        ts = _parse_ts(c.get("arrived_at"))
        if ts:
            signals.append(ts)
    for r in _fetch(db, "rsn_reviews", reviewer_id=uid):
        ts = _parse_ts(r.get("created_at"))
        if ts:
            signals.append(ts)
    for c in _fetch(db, "rsn_encounter_confirms", confirmer_id=uid):
        ts = _parse_ts(c.get("created_at"))
        if ts:
            signals.append(ts)
    dormant_days = max(0, (now - max(signals)).days) if signals else 0

    return stats, dormant_days, ledger


def recompute_member_standing(db, user_id: UUID | str, *, now=None) -> dict:
    from . import trust

    uid = str(user_id)
    now = _resolve_now(now)
    stats, dormant_days, ledger = _project_member_stats(db, uid, now)
    earned = trust.earned_tier(stats)
    result = trust.compute_standing(stats, dormant_days=dormant_days)
    score = sum(float(e.get("weight") or 0) for e in ledger)
    if float(score).is_integer():
        score = int(score)
    existing = _fetch_one(db, "rsn_trust_scores", user_id=uid)
    patch = {
        "score": score,
        "band": result.band,
        "standing_tier": result.tier,
        "computed_at": now,
    }
    if existing is not None:
        db.table("rsn_trust_scores").update(patch).eq("user_id", uid).execute()
    else:
        _insert(db, "rsn_trust_scores", {"user_id": uid, **patch})
    return {
        "user_id": uid,
        "standing_tier": result.tier,
        "earned_tier": earned,
        "band": result.band,
        "suspended": result.suspended,
        "score": score,
        "completed_nights": stats.completed_nights,
        "no_shows": stats.no_shows,
        "show_rate": trust.show_rate(stats),
        "would_meet_again_rate": trust.would_meet_again_rate(stats),
        "hosted_clean": stats.hosted_clean,
        "best_series_streak": stats.best_series_streak,
        "dormant_days": dormant_days,
    }


# ---------------------------------------------------------------------------
# The feed (TW-941; spec Sections 4, 5.9-5.11, pattern 03).
#
# Chronological only: there is no ranking and no engagement economy
# (Section 7.5), so the feed is a bulletin of a real social life in
# time order. A post carries no rating of its own: visibility
# inherits its container's rating, enforced here at the query
# layer, before any count or page is produced. The ghost town has
# no feed surface at all (Section 5.11's closed list contains no
# feed): skeleton viewers are refused on reads and writes alike.
# Audience scope composes with the band filter; neither substitutes
# for the other. Celebrations are system-generated (catalog
# Section 4): the member API refuses them, and the system path
# honors the member's standing-display toggle.
# ---------------------------------------------------------------------------

FEED_DEFAULT_LIMIT = 50
FEED_MAX_LIMIT = 100


def _post_out(db, post: dict, ctx: MemberContext) -> dict:
    reactions = _fetch(db, "rsn_reactions", post_id=post["id"])
    counts = {"like": 0, "congrats": 0, "celebrate": 0}
    viewer_kinds = []
    for row in reactions:
        if row.get("kind") in counts:
            counts[row["kind"]] += 1
        if row.get("user_id") == ctx.user_id:
            viewer_kinds.append(row.get("kind"))
    comments = _fetch(db, "rsn_comments", post_id=post["id"])
    # TW-1824: repost counts ride the post payload. A repost is a
    # post row whose repost_of_id names its root; the count is the
    # number of live repost rows pointing at this post, and the
    # viewer's own repost state lets a card render its undo.
    reposts = _fetch(db, "rsn_posts", repost_of_id=post["id"])
    return {
        "id": post["id"],
        "author_id": post["author_id"],
        "group_id": post.get("group_id"),
        "post_type": post["post_type"],
        "body": post["body"],
        "media_refs": post.get("media_refs") or [],
        "visibility": post["visibility"],
        "audience_scope": post.get("audience_scope") or "group",
        "created_at": _iso(post.get("created_at")),
        "reaction_counts": counts,
        "viewer_reactions": sorted(viewer_kinds),
        "comment_count": sum(1 for c in comments if c.get("status") == "published"),
        "repost_count": len(reposts),
        "viewer_reposted": any(r.get("author_id") == ctx.user_id for r in reposts),
        "repost_of_id": post.get("repost_of_id"),
        "reposted_by_id": None,
        "repost_id": None,
    }


def _repost_entry_out(db, repost: dict, root: dict, ctx: MemberContext) -> dict:
    """A feed entry for one repost (TW-1824): the root post's
    payload, credited to the root's author, carrying the chain —
    whose repost put it on this viewer's timeline, and when. The
    entry's id stays the root post's id so comments and reactions
    land on the original, never on the share row."""
    out = _post_out(db, root, ctx)
    out["repost_id"] = repost["id"]
    out["reposted_by_id"] = repost["author_id"]
    out["repost_created_at"] = _iso(repost.get("created_at"))
    return out


def _root_post(db, post: dict) -> dict:
    """Resolve a post row to its root: a repost row resolves to
    the original it points at; anything else is its own root."""
    root_id = post.get("repost_of_id")
    if not root_id:
        return post
    root = _fetch_one(db, "rsn_posts", id=str(root_id))
    return root if root is not None else post


def _can_view_post(db, ctx: MemberContext, post: dict) -> bool:
    """The feed's fail-closed visibility predicate. Mirrors the
    event rules (_can_view_event) with the author in the host's
    place; a post in no container (metro) fails closed on the
    author's own band, and the teen wall holds in both directions
    there, because no container rating mediates it."""
    if ctx.is_skeleton:
        return False
    # TW-945 fix round (Rosa HOLD hole 1): the group-ban check must
    # precede the author shortcut, or a banned author keeps full
    # read/write access to their own post in the banned group.
    if post.get("group_id") and ctx.is_group_banned(post["group_id"]):
        return False
    author_id = post["author_id"]
    if _blocked_between(db, ctx.user_id, author_id):
        return False
    if ctx.user_id == author_id:
        return True
    scope = post.get("audience_scope") or "group"
    if post.get("visibility") == "connections" and scope == "group":
        scope = "connections"
    group = None
    if post.get("group_id"):
        group = _fetch_one(db, "rsn_groups", id=post["group_id"])
        if group is None or not _group_visible_to_member(db, ctx, group):
            return False
        membership = _membership(db, group["id"], ctx.user_id)
        is_member = membership is not None and membership.get("status") == "active"
        if group["visibility"] in ("private", "hidden") and not is_member:
            return False
        if scope == "group":
            # A group post surfaced to the metro reaches any member
            # who passes the container's band wall; a group-scoped
            # post stays inside the room.
            return post.get("visibility") == "metro" or is_member
        if scope == "close_friends":
            return _is_close_friend(db, author_id, ctx.user_id)
        # connections: members, the author's close friends, and
        # members couple-linked to the author or an active member.
        if is_member or _is_close_friend(db, author_id, ctx.user_id):
            return True
        partners = _couple_partner_ids(db, ctx.user_id)
        return bool(partners & (set(_active_member_ids(db, group["id"])) | {author_id}))
    # Metro post, no container: fail closed on the author's band.
    author_ctx = get_member_context(db, author_id)
    if author_ctx.band_rank == 0:
        return False
    if (ctx.band == "age_16_17") != (author_ctx.band == "age_16_17"):
        return False
    if ctx.band_rank < author_ctx.band_rank:
        return False
    if scope == "close_friends":
        return _is_close_friend(db, author_id, ctx.user_id)
    if scope == "connections":
        return _is_close_friend(
            db, author_id, ctx.user_id
        ) or author_id in _couple_partner_ids(db, ctx.user_id)
    return True


def create_post(db, user_id: UUID, payload: models.PostCreate, *, now=None) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    if payload.post_type != "update":
        raise ForbiddenError(
            "celebrations, recaps, and profile picture posts are "
            "system-generated; members post updates"
        )
    group = None
    if payload.group_id is not None:
        group = _fetch_one(db, "rsn_groups", id=str(payload.group_id))
        if group is None or not _group_visible_to_member(db, ctx, group):
            raise NotFoundError()
        membership = _membership(db, group["id"], ctx.user_id)
        if membership is None or membership.get("status") != "active":
            raise ForbiddenError("only active group members post in the group")
    elif payload.visibility != "metro":
        raise ForbiddenError("a post with no group is a metro post")
    now = _resolve_now(now)
    post = _insert(
        db,
        "rsn_posts",
        {
            "id": str(uuid4()),
            "author_id": ctx.user_id,
            "group_id": group["id"] if group else None,
            "post_type": payload.post_type,
            "body": payload.body,
            "media_refs": payload.media_refs,
            "visibility": payload.visibility,
            "audience_scope": payload.audience_scope,
            "created_at": now,
        },
    )
    return _post_out(db, post, ctx)


def create_celebration_post(
    db, subject_id: UUID | str, body: str, *, group_id=None, now=None
) -> dict | None:
    """The system path for catalog Section 4 moments. There is no
    member route to this function: a celebration is a fact from
    the ledger before it is a post. Honors the member's standing
    display toggle (Section 8): a member who turned celebrations
    off gets no post; the moment still lives on their shelf and
    standing detail. Returns the post, or None when the toggle
    suppresses it."""
    subject = get_member_context(db, subject_id)
    if subject.banned:
        raise ForbiddenError("account refused")
    profile = _fetch_one(db, "rsn_profiles", user_id=subject.user_id)
    if profile is not None and profile.get("show_standing_default") is False:
        return None
    group = None
    if group_id is not None:
        group = _fetch_one(db, "rsn_groups", id=str(group_id))
        if group is None:
            raise NotFoundError()
        if subject.is_group_banned(group["id"]):
            raise ForbiddenError("banned from this group")
        membership = _membership(db, group["id"], subject.user_id)
        if membership is None or membership.get("status") != "active":
            raise ForbiddenError("celebrations post to the member's own groups")
    now = _resolve_now(now)
    post = _insert(
        db,
        "rsn_posts",
        {
            "id": str(uuid4()),
            "author_id": subject.user_id,
            "group_id": group["id"] if group else None,
            "post_type": "celebration",
            "body": body,
            "media_refs": [],
            "visibility": "group" if group else "metro",
            "audience_scope": "group",
            "created_at": now,
        },
    )
    return _post_out(db, post, subject)


def list_feed(
    db,
    viewer_user_id: UUID,
    *,
    group_id=None,
    limit: int = FEED_DEFAULT_LIMIT,
    now=None,
) -> list[dict]:
    ctx = get_member_context(db, viewer_user_id)
    _require_not_banned(ctx)
    if ctx.is_skeleton:
        # Section 5.11: the skeleton is a closed list and the feed
        # is not on it. The surface does not exist for this state.
        raise ForbiddenError("the feed is a member surface: verification required")
    if group_id is not None:
        group = _fetch_one(db, "rsn_groups", id=str(group_id))
        if group is None or not _group_visible_to_member(db, ctx, group):
            raise NotFoundError()
    posts = _fetch(db, "rsn_posts")
    if group_id is not None:
        posts = [p for p in posts if p.get("group_id") == str(group_id)]
    originals = [p for p in posts if not p.get("repost_of_id")]
    visible = [p for p in originals if _can_view_post(db, ctx, p)]
    entries: list[tuple[datetime, dict]] = [
        (_parse_ts(p.get("created_at")) or _resolve_now(now), _post_out(db, p, ctx))
        for p in visible
    ]
    # TW-1824 follower fan-out: a repost by a member the viewer
    # follows (or by the viewer) puts the root post on the viewer's
    # timeline at the repost's moment, credited to the root author
    # with the chain visible. Fan-out never widens access: the
    # viewer must independently pass _can_view_post on the root, a
    # block between viewer and reposter kills the edge, and the
    # viewer's own group ban on the root's group binds here too.
    following_ids = {
        r["followee_id"] for r in _fetch(db, "rsn_follows", follower_id=ctx.user_id)
    }
    roots_by_id = {p["id"]: p for p in originals}
    for repost in posts:
        if not repost.get("repost_of_id"):
            continue
        reposter_id = repost.get("author_id")
        if reposter_id != ctx.user_id and reposter_id not in following_ids:
            continue
        if _blocked_between(db, ctx.user_id, reposter_id):
            continue
        root = roots_by_id.get(repost["repost_of_id"])
        if root is None:
            continue
        if group_id is not None and root.get("group_id") != str(group_id):
            continue
        if root.get("group_id") and ctx.is_group_banned(root["group_id"]):
            continue
        if not _can_view_post(db, ctx, root):
            continue
        entries.append(
            (
                _parse_ts(repost.get("created_at")) or _resolve_now(now),
                _repost_entry_out(db, repost, root, ctx),
            )
        )
    entries.sort(key=lambda e: e[0], reverse=True)
    limit = max(1, min(int(limit), FEED_MAX_LIMIT))
    return [out for _ts, out in entries[:limit]]


def get_post(db, viewer_user_id: UUID, post_id: UUID, *, now=None) -> dict:
    ctx = get_member_context(db, viewer_user_id)
    _require_not_banned(ctx)
    post = _fetch_one(db, "rsn_posts", id=str(post_id))
    if post is None:
        raise NotFoundError()
    root = _root_post(db, post)
    if not _can_view_post(db, ctx, root):
        raise NotFoundError()
    if root["id"] != post["id"]:
        return _repost_entry_out(db, post, root, ctx)
    return _post_out(db, post, ctx)


def _comment_out(row: dict) -> dict:
    return {
        "id": row["id"],
        "post_id": row["post_id"],
        "author_id": row["author_id"],
        "body": row.get("body"),
        "status": row.get("status") or "published",
        "screening_verdict": row.get("screening_verdict") or "clean",
        "created_at": _iso(row.get("created_at")),
    }


def create_comment(
    db, user_id: UUID, post_id: UUID, payload: models.CommentCreate, *, now=None
) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    post = _fetch_one(db, "rsn_posts", id=str(post_id))
    if post is None or not _can_view_post(db, ctx, post):
        raise NotFoundError()
    now = _resolve_now(now)
    row = _insert(
        db,
        "rsn_comments",
        {
            "id": str(uuid4()),
            "post_id": post["id"],
            "author_id": ctx.user_id,
            "body": payload.body,
            "status": "published",
            "screening_verdict": "clean",
            "screening_categories": [],
            "human_review_state": None,
            "created_at": now,
        },
    )
    _notify_member(
        db,
        post["author_id"],
        ctx.user_id,
        "comment",
        _activity_text(db, "commented on your post", post),
        post_id=post["id"],
        group_id=post.get("group_id"),
        now=now,
    )
    return _comment_out(row)


def list_comments(db, viewer_user_id: UUID, post_id: UUID, *, now=None) -> list[dict]:
    ctx = get_member_context(db, viewer_user_id)
    _require_not_banned(ctx)
    post = _fetch_one(db, "rsn_posts", id=str(post_id))
    if post is None or not _can_view_post(db, ctx, post):
        raise NotFoundError()
    out = []
    rows = _fetch(db, "rsn_comments", post_id=post["id"])
    rows.sort(key=lambda r: _parse_ts(r.get("created_at")) or _resolve_now(now))
    for row in rows:
        if row.get("status") == "published":
            out.append(_comment_out(row))
        elif row.get("author_id") == ctx.user_id:
            # Pattern 03: a held or removed comment leaves a plain
            # tombstone for its author only, never the body.
            tombstone = _comment_out(row)
            tombstone["body"] = None
            out.append(tombstone)
    return out


def add_reaction(db, user_id: UUID, post_id: UUID, kind: str, *, now=None) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    if kind not in models.REACTION_KINDS:
        raise ForbiddenError(f"unknown reaction kind: {kind}")
    post = _fetch_one(db, "rsn_posts", id=str(post_id))
    if post is None or not _can_view_post(db, ctx, post):
        raise NotFoundError()
    existing = [
        r
        for r in _fetch(db, "rsn_reactions", post_id=post["id"])
        if r.get("user_id") == ctx.user_id and r.get("kind") == kind
    ]
    if not existing:
        now = _resolve_now(now)
        _insert(
            db,
            "rsn_reactions",
            {
                "id": str(uuid4()),
                "post_id": post["id"],
                "user_id": ctx.user_id,
                "kind": kind,
                "created_at": now,
            },
        )
        _notify_member(
            db,
            post["author_id"],
            ctx.user_id,
            "like",
            _activity_text(db, "liked your post", post),
            post_id=post["id"],
            group_id=post.get("group_id"),
            now=now,
        )
    return _post_out(db, post, ctx)


def remove_reaction(db, user_id: UUID, post_id: UUID, kind: str) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    post = _fetch_one(db, "rsn_posts", id=str(post_id))
    if post is None or not _can_view_post(db, ctx, post):
        raise NotFoundError()
    for row in _fetch(db, "rsn_reactions", post_id=post["id"]):
        if row.get("user_id") == ctx.user_id and row.get("kind") == kind:
            _delete_by_id(db, "rsn_reactions", row["id"])
    return _post_out(db, post, ctx)


# ---------------------------------------------------------------------------
# Member notifications inbox (TW-1823).
#
# rsn_member_notifications is the member's own in-app inbox:
# activity on their posts and groups (reactions, comments,
# reposts, joins) and on their follow graph. It is NOT
# rsn_notifications: that table is the TW-1496 welfare-alert
# outbox between the escalation path and the Notify delivery
# worker, keyed by case and channel hash, and it is never read
# on a member surface. The two share a word and nothing else.
#
# Rows are written by the activity paths themselves (create_comment,
# add_reaction, join_group, repost_post, follow_member) through
# _notify_member, which enforces the inbox's invariants in one
# place: never notify a member about their own action, and never
# notify across a block in either direction. Text is generated
# server-side in the privacy-preserving shape the client contract
# carries ("A member commented on your post in <group>."): the
# actor is never named in the text, so a later block or ban cannot
# turn an old inbox row into a leak.
# ---------------------------------------------------------------------------

NOTIFICATION_KINDS = ("like", "comment", "group", "event", "safety", "repost", "follow")
NOTIFICATIONS_DEFAULT_LIMIT = 50
NOTIFICATIONS_MAX_LIMIT = 100


def _activity_text(db, verb: str, post: dict) -> str:
    """The inbox line for post activity: 'A member <verb>.' with
    the group named when the post lives in one the recipient can
    place. The actor is deliberately never named (see header)."""
    group = None
    if post.get("group_id"):
        group = _fetch_one(db, "rsn_groups", id=post["group_id"])
    if group is not None:
        return f"A member {verb} in {group['name']}."
    return f"A member {verb}."


def _notify_member(
    db,
    recipient_id,
    actor_id,
    kind: str,
    text: str,
    *,
    post_id=None,
    group_id=None,
    now=None,
) -> dict | None:
    """Write one inbox row, or return None when the inbox's rules
    suppress it: self-activity, or a block between actor and
    recipient in either direction."""
    if recipient_id is None or str(recipient_id) == str(actor_id):
        return None
    if _blocked_between(db, actor_id, recipient_id):
        return None
    return _insert(
        db,
        "rsn_member_notifications",
        {
            "id": str(uuid4()),
            "user_id": str(recipient_id),
            "actor_id": str(actor_id),
            "kind": kind,
            "text": text,
            "post_id": str(post_id) if post_id else None,
            "group_id": str(group_id) if group_id else None,
            "read_at": None,
            "created_at": _resolve_now(now),
        },
    )


def _member_notification_out(row: dict) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "text": row["text"],
        "post_id": row.get("post_id"),
        "group_id": row.get("group_id"),
        "actor_id": row.get("actor_id"),
        "created_at": _iso(row.get("created_at")),
        "read": row.get("read_at") is not None,
    }


def list_member_notifications(
    db, user_id: UUID, *, limit: int = NOTIFICATIONS_DEFAULT_LIMIT, now=None
) -> list[dict]:
    ctx = get_member_context(db, user_id)
    _require_not_banned(ctx)
    if ctx.is_skeleton:
        raise ForbiddenError("the inbox is a member surface: verification required")
    rows = _fetch(db, "rsn_member_notifications", user_id=ctx.user_id)
    rows.sort(
        key=lambda r: _parse_ts(r.get("created_at")) or _resolve_now(now),
        reverse=True,
    )
    limit = max(1, min(int(limit), NOTIFICATIONS_MAX_LIMIT))
    return [_member_notification_out(r) for r in rows[:limit]]


def mark_notification_read(
    db, user_id: UUID, notification_id: UUID, *, now=None
) -> dict:
    ctx = get_member_context(db, user_id)
    _require_not_banned(ctx)
    if ctx.is_skeleton:
        raise ForbiddenError("the inbox is a member surface: verification required")
    row = _fetch_one(db, "rsn_member_notifications", id=str(notification_id))
    # Another member's row answers exactly like a missing one: the
    # inbox is private and its ids are not a directory.
    if row is None or row.get("user_id") != ctx.user_id:
        raise NotFoundError()
    if row.get("read_at") is None:
        updated = _update_by_id(
            db,
            "rsn_member_notifications",
            row["id"],
            {"read_at": _resolve_now(now)},
        )
        row = updated or row
    return _member_notification_out(row)


def mark_all_notifications_read(db, user_id: UUID, *, now=None) -> list[dict]:
    ctx = get_member_context(db, user_id)
    _require_not_banned(ctx)
    if ctx.is_skeleton:
        raise ForbiddenError("the inbox is a member surface: verification required")
    now = _resolve_now(now)
    for row in _fetch(db, "rsn_member_notifications", user_id=ctx.user_id):
        if row.get("read_at") is None:
            _update_by_id(db, "rsn_member_notifications", row["id"], {"read_at": now})
    return list_member_notifications(db, user_id, now=now)


# ---------------------------------------------------------------------------
# The follow graph (TW-1824).
#
# rsn_follows is the member-to-member audience edge the repost
# fan-out rides: following a member means their reposts land on
# your timeline. The graph is member-safe by construction: a
# follow is refused across a block in either direction (as the
# restricted shell: the target answers like a member who is not
# there), a block landing severs both directions (block_member),
# and the follower/following reads never surface a member the
# viewer is blocked against or who is platform-banned.
# ---------------------------------------------------------------------------


def _member_exists(db, user_id) -> bool:
    return (
        _fetch_one(db, "vfy_verification_states", user_id=str(user_id)) is not None
        or _fetch_one(db, "rsn_profiles", user_id=str(user_id)) is not None
    )


def follow_member(db, user_id: UUID, payload: models.FollowCreate, *, now=None) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    target = str(payload.user_id)
    if target == ctx.user_id:
        raise ConflictError("a member cannot follow themselves")
    if not _member_exists(db, target) or _blocked_between(db, ctx.user_id, target):
        raise NotFoundError()
    target_ctx = get_member_context(db, target)
    if target_ctx.banned:
        raise NotFoundError()
    existing = _follow_row(db, ctx.user_id, target)
    if existing is not None:
        # Idempotent, like block: a second follow returns the row
        # that already carries the edge (UNIQUE on the pair).
        return {
            "follower_id": ctx.user_id,
            "followee_id": target,
            "created_at": _iso(existing.get("created_at")),
            "following": True,
        }
    now = _resolve_now(now)
    row = _insert(
        db,
        "rsn_follows",
        {
            "id": str(uuid4()),
            "follower_id": ctx.user_id,
            "followee_id": target,
            "created_at": now,
        },
    )
    _notify_member(
        db,
        target,
        ctx.user_id,
        "follow",
        "A member started following you.",
        now=now,
    )
    return {
        "follower_id": ctx.user_id,
        "followee_id": target,
        "created_at": _iso(row.get("created_at")),
        "following": True,
    }


def unfollow_member(db, user_id: UUID, followee_id: UUID) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    row = _follow_row(db, ctx.user_id, str(followee_id))
    if row is not None:
        _delete_by_id(db, "rsn_follows", row["id"])
    # Idempotent, like unblock: unfollowing a member who is not
    # followed is a no-op success.
    return {"followee_id": str(followee_id), "following": False}


def _follow_list_out(db, ctx: MemberContext, user_ids: list[str]) -> list[dict]:
    out = []
    for uid in user_ids:
        if _blocked_between(db, ctx.user_id, uid):
            continue
        other = get_member_context(db, uid)
        if other.banned:
            continue
        profile = _fetch_one(db, "rsn_profiles", user_id=uid)
        out.append(
            {
                "user_id": uid,
                "display_name": profile.get("display_name") if profile else None,
                "avatar_ref": profile.get("avatar_ref") if profile else None,
            }
        )
    return out


def list_followers(db, user_id: UUID, *, now=None) -> list[dict]:
    ctx = get_member_context(db, user_id)
    _require_not_banned(ctx)
    if ctx.is_skeleton:
        raise ForbiddenError("the follow graph is a member surface")
    rows = _fetch(db, "rsn_follows", followee_id=ctx.user_id)
    rows.sort(key=lambda r: _parse_ts(r.get("created_at")) or _resolve_now(now))
    return _follow_list_out(db, ctx, [r["follower_id"] for r in rows])


def list_following(db, user_id: UUID, *, now=None) -> list[dict]:
    ctx = get_member_context(db, user_id)
    _require_not_banned(ctx)
    if ctx.is_skeleton:
        raise ForbiddenError("the follow graph is a member surface")
    rows = _fetch(db, "rsn_follows", follower_id=ctx.user_id)
    rows.sort(key=lambda r: _parse_ts(r.get("created_at")) or _resolve_now(now))
    return _follow_list_out(db, ctx, [r["followee_id"] for r in rows])


# ---------------------------------------------------------------------------
# Public profile read (TW-1823).
#
# The feed payload carries author_id only; this read is what lets
# a card show the author's name. It serves the public field list
# and nothing else: display name, bio, avatar, home metro, plus
# the follow counts and the viewer's follow state. The member's
# settings, locale, and standing never leave through here (they
# are ProfileOut's, the member's own read). Refusals follow the
# restricted shell: a blocked pair, a banned target, or a member
# with no profile answers exactly like a member who is not there.
# ---------------------------------------------------------------------------


def _public_profile_out(db, viewer_id: str, row: dict) -> models.PublicProfileOut:
    """Project one rsn_profiles row to the public field list, with
    the follow counts and the viewer's follow state. The single
    projection behind both the profile read and the local
    directory, so the two surfaces can never drift apart."""
    target = str(row["user_id"])
    return models.PublicProfileOut(
        user_id=UUID(target),
        display_name=row["display_name"],
        bio=row.get("bio"),
        avatar_ref=row.get("avatar_ref"),
        home_metro=row.get("home_metro"),
        follower_count=len(_fetch(db, "rsn_follows", followee_id=target)),
        following_count=len(_fetch(db, "rsn_follows", follower_id=target)),
        viewer_following=_follow_row(db, viewer_id, target) is not None,
    )


def get_public_profile(
    db, viewer_user_id: UUID, target_user_id: UUID
) -> models.PublicProfileOut:
    ctx = get_member_context(db, viewer_user_id)
    _require_not_banned(ctx)
    if ctx.is_skeleton:
        raise ForbiddenError("profiles are a member surface: verification required")
    target = str(target_user_id)
    if _blocked_between(db, ctx.user_id, target):
        raise NotFoundError()
    target_ctx = get_member_context(db, target)
    if target_ctx.banned:
        raise NotFoundError()
    row = _fetch_one(db, "rsn_profiles", user_id=target)
    if row is None:
        raise NotFoundError("no profile yet")
    return _public_profile_out(db, ctx.user_id, row)


def list_local_profiles(db, viewer_user_id: UUID) -> list[models.PublicProfileOut]:
    """The local member directory (TW-1824 reconciliation): the
    members of the viewer's home metro, in the same public field
    list as the profile read and under the same restricted shell —
    a blocked pair (either direction) and a banned member are
    simply absent, exactly as the single read answers them not
    found. The viewer is never their own directory entry. A
    viewer with no profile, or no home metro on it, has no
    directory to serve and gets the honest empty list."""
    ctx = get_member_context(db, viewer_user_id)
    _require_not_banned(ctx)
    if ctx.is_skeleton:
        raise ForbiddenError("profiles are a member surface: verification required")
    viewer_row = _fetch_one(db, "rsn_profiles", user_id=ctx.user_id)
    metro = (viewer_row or {}).get("home_metro")
    if not metro:
        return []
    out = []
    for row in _fetch(db, "rsn_profiles", home_metro=metro):
        target = str(row["user_id"])
        if target == str(ctx.user_id):
            continue
        if _blocked_between(db, ctx.user_id, target):
            continue
        if get_member_context(db, target).banned:
            continue
        out.append(_public_profile_out(db, ctx.user_id, row))
    out.sort(key=lambda p: (p.display_name or "").lower())
    return out


# ---------------------------------------------------------------------------
# Member search (TW-1828): the read the top-bar search field calls.
#
# One query, three groups: People, Groups, Nights. Nothing new is
# exposed and no rule is re-implemented here: each group is a filter
# over a read that already enforces its own visibility.
#
# - People: the viewer's home-metro members in the public field list
#   only (the _public_profile_out projection). Blocked pairs in
#   either direction and banned members are absent, exactly as
#   list_local_profiles answers them. Ghost-town viewers get no
#   people: profiles are a member surface.
# - Groups: list_groups, so band, block, hidden, and group-ban
#   rules (and the ghost directory for skeleton viewers) all bind.
# - Nights: list_listings, so band gates bind and the payload stays
#   the public fact set.
#
# Matching is a case-insensitive substring over names and the
# fields a member would type (bio is deliberately not searched: a
# member's bio is shown on the card, never used to find them).
# ---------------------------------------------------------------------------

SEARCH_MIN_CHARS = 2
SEARCH_MAX_CHARS = 80
SEARCH_PER_GROUP = 8


def _matches(needle: str, *fields) -> bool:
    return any(needle in str(f).lower() for f in fields if f)


def search_social(db, viewer_user_id: UUID, q: str, *, now=None) -> dict:
    ctx = get_member_context(db, viewer_user_id)
    _require_not_banned(ctx)
    needle = (q or "").strip().lower()
    if len(needle) < SEARCH_MIN_CHARS:
        raise ValidationError(f"search needs at least {SEARCH_MIN_CHARS} characters")
    if len(needle) > SEARCH_MAX_CHARS:
        raise ValidationError(f"search is capped at {SEARCH_MAX_CHARS} characters")

    people: list[dict] = []
    if not ctx.is_skeleton:
        for profile in list_local_profiles(db, viewer_user_id):
            if _matches(needle, profile.display_name):
                people.append(profile.model_dump(mode="json"))
            if len(people) >= SEARCH_PER_GROUP:
                break

    groups = [
        g
        for g in list_groups(db, viewer_user_id, now=now)
        if _matches(needle, g.get("name"), g.get("description"), g.get("category"))
    ][:SEARCH_PER_GROUP]

    nights = [
        card
        for card in list_listings(db, viewer_user_id, now=now)
        if _matches(
            needle,
            card.get("title"),
            card.get("venue_name"),
            card.get("neighborhood"),
            card.get("city"),
        )
    ][:SEARCH_PER_GROUP]

    return {"query": q.strip(), "people": people, "groups": groups, "nights": nights}


# ---------------------------------------------------------------------------
# Reposts (TW-1824): the TikTok shape, on this codebase's rules.
#
# A repost is an rsn_posts row of post_type 'repost' whose
# repost_of_id names the ROOT original (reposting a repost
# reposts the root; chains never nest). The repost carries no
# body of its own: reads resolve to the root, credited to the
# root's author, with the reposter named as the chain link
# (see _repost_entry_out and list_feed's fan-out). The audience
# is the reposter's followers, and fan-out never widens access:
# every viewer still passes _can_view_post on the root, group
# scope and group bans bind at repost time and at read time.
# ---------------------------------------------------------------------------


def repost_post(db, user_id: UUID, post_id: UUID, *, now=None) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    target = _fetch_one(db, "rsn_posts", id=str(post_id))
    if target is None:
        raise NotFoundError()
    root = _root_post(db, target)
    if not _can_view_post(db, ctx, root):
        raise NotFoundError()
    if root.get("group_id"):
        _require_not_group_banned(ctx, root["group_id"])
    existing = [
        r
        for r in _fetch(db, "rsn_posts", repost_of_id=root["id"])
        if r.get("author_id") == ctx.user_id
    ]
    if existing:
        raise ConflictError("already reposted; undo the repost first")
    now = _resolve_now(now)
    repost = _insert(
        db,
        "rsn_posts",
        {
            "id": str(uuid4()),
            "author_id": ctx.user_id,
            "group_id": root.get("group_id"),
            "post_type": "repost",
            "body": "",
            "media_refs": [],
            "visibility": root["visibility"],
            "audience_scope": root.get("audience_scope") or "group",
            "repost_of_id": root["id"],
            "created_at": now,
        },
    )
    _notify_member(
        db,
        root["author_id"],
        ctx.user_id,
        "repost",
        _activity_text(db, "reposted your post", root),
        post_id=root["id"],
        group_id=root.get("group_id"),
        now=now,
    )
    return _repost_entry_out(db, repost, root, ctx)


def undo_repost(db, user_id: UUID, post_id: UUID, *, now=None) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    target = _fetch_one(db, "rsn_posts", id=str(post_id))
    if target is None:
        raise NotFoundError()
    root = _root_post(db, target)
    mine = [
        r
        for r in _fetch(db, "rsn_posts", repost_of_id=root["id"])
        if r.get("author_id") == ctx.user_id
    ]
    if not mine:
        raise NotFoundError()
    for row in mine:
        _delete_by_id(db, "rsn_posts", row["id"])
    return _post_out(db, root, ctx)


# ---------------------------------------------------------------------------
# Media uploads (TW-1823; video added TW-1828).
#
# TW-1828: the Video format posts a clip, so the POST /media upload
# also accepts short video (mp4, mov, webm) under its own cap, checked
# the same three ways (extension, declared type, container signature).
# Profile pictures (TW-1829) stay images only: they validate through
# _validate_social_image, never the video path. The bucket limits that
# match live in migration_social_v9.sql (UNAPPLIED; awaiting the
# founder's word).
#
# Post media arrives as media_refs on PostCreate; this is the
# endpoint that mints them. One image per call, stored through
# the Supabase storage client the repo already uses (the
# messaging vault's pattern): bytes validated by extension,
# declared type, and magic signature before anything is stored,
# exactly the messaging posture, with the social limit tighter
# (10 MB, images only). The ref handed back is the object's
# public URL, the shape the feed contract renders, and the
# upload is recorded in rsn_media_uploads so a ref always traces
# to the member who minted it.
# ---------------------------------------------------------------------------

SOCIAL_MEDIA_BUCKET = "social-media"
SOCIAL_MEDIA_MAX_BYTES = 10 * 1024 * 1024
SOCIAL_VIDEO_MAX_BYTES = 50 * 1024 * 1024
# The /media route reads at most this many bytes: one byte over the
# largest cap, so oversize is always the service's own refusal.
SOCIAL_UPLOAD_READ_CAP = max(SOCIAL_MEDIA_MAX_BYTES, SOCIAL_VIDEO_MAX_BYTES) + 1
_SOCIAL_IMAGE_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
}
_SOCIAL_VIDEO_TYPES = {
    "mp4": "video/mp4",
    "m4v": "video/mp4",
    "mov": "video/quicktime",
    "webm": "video/webm",
}


def _check_video_signature(ext: str, file_bytes: bytes) -> bool:
    if ext in ("mp4", "m4v", "mov"):
        # ISO base media: a box size, then the 'ftyp' box type.
        return file_bytes[4:8] == b"ftyp"
    if ext == "webm":
        # EBML magic.
        return file_bytes[:4] == b"\x1a\x45\xdf\xa3"
    return False


def _check_image_signature(ext: str, file_bytes: bytes) -> bool:
    header = file_bytes[:16]
    if ext == "png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in ("jpg", "jpeg"):
        return header.startswith(b"\xff\xd8\xff")
    if ext == "gif":
        return header.startswith(b"GIF87a") or header.startswith(b"GIF89a")
    if ext == "webp":
        return header.startswith(b"RIFF") and file_bytes[8:12] == b"WEBP"
    return False


def _validate_social_image(
    filename: str, file_bytes: bytes, content_type: str
) -> tuple[str, str]:
    """The media pipeline's byte posture (TW-1823), shared by the
    post-media upload and the profile-picture set (TW-1829):
    non-empty, under the social limit, extension and declared type
    in agreement, magic signature true. Returns (extension,
    content type) for the storage step. Raises ValidationError on
    any refusal; nothing is stored before this passes."""
    if not file_bytes:
        raise ValidationError("file is empty")
    if len(file_bytes) > SOCIAL_MEDIA_MAX_BYTES:
        raise ValidationError("image exceeds the 10 MB limit")
    safe_name = (filename or "image").replace("\\", "/").rsplit("/", 1)[-1]
    ext = safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
    expected_type = _SOCIAL_IMAGE_TYPES.get(ext)
    if expected_type is None:
        raise ValidationError("unsupported image type")
    declared = (content_type or "").split(";")[0].strip().lower()
    if declared != expected_type:
        raise ValidationError("file extension does not match its content type")
    if not _check_image_signature(ext, file_bytes):
        raise ValidationError("image signature is invalid")
    return ext, expected_type


def _validate_social_media(
    filename: str, file_bytes: bytes, content_type: str
) -> tuple[str, str]:
    """Post media (TW-1828): a video extension takes the video
    checks under the video cap; anything else is an image and goes
    through _validate_social_image unchanged."""
    safe_name = (filename or "image").replace("\\", "/").rsplit("/", 1)[-1]
    ext = safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
    expected_type = _SOCIAL_VIDEO_TYPES.get(ext)
    if expected_type is None:
        return _validate_social_image(filename, file_bytes, content_type)
    if not file_bytes:
        raise ValidationError("file is empty")
    if len(file_bytes) > SOCIAL_VIDEO_MAX_BYTES:
        raise ValidationError("video exceeds the 50 MB limit")
    declared = (content_type or "").split(";")[0].strip().lower()
    if declared != expected_type:
        raise ValidationError("file extension does not match its content type")
    if not _check_video_signature(ext, file_bytes):
        raise ValidationError("video signature is invalid")
    return ext, expected_type


def _store_social_image(
    db,
    ctx: MemberContext,
    *,
    ext: str,
    expected_type: str,
    file_bytes: bytes,
    public_base_url: str,
    now=None,
) -> dict:
    """Store one already-validated image and record the upload.
    The record carries the content hash (TW-1829) so the avatar
    flow can tell "the same picture again" from a change without
    re-reading stored bytes. Returns the upload row's public shape
    plus the storage path."""
    storage_path = f"{ctx.user_id}/{uuid4().hex}.{ext}"
    try:
        db.storage.from_(SOCIAL_MEDIA_BUCKET).upload(
            path=storage_path,
            file=file_bytes,
            file_options={"content-type": expected_type, "upsert": "false"},
        )
    except Exception:
        # A storage outage is a server fault, not bad bytes: this
        # raises the unmapped SocialError base, which the router
        # lets surface as a 500 rather than dressing it as a 400
        # the client would read as "your file is invalid".
        raise SocialError("file storage failed") from None
    try:
        row = _insert(
            db,
            "rsn_media_uploads",
            {
                "id": str(uuid4()),
                "user_id": ctx.user_id,
                "storage_path": storage_path,
                "content_type": expected_type,
                "file_size": len(file_bytes),
                "content_sha256": hashlib.sha256(file_bytes).hexdigest(),
                "created_at": _resolve_now(now),
            },
        )
    except Exception:
        # The object landed but its record did not: remove the
        # object best-effort so the bucket does not accumulate
        # orphans no row traces to.
        try:
            db.storage.from_(SOCIAL_MEDIA_BUCKET).remove([storage_path])
        except Exception:
            pass
        raise
    media_ref = (
        f"{public_base_url.rstrip('/')}/storage/v1/object/public/"
        f"{SOCIAL_MEDIA_BUCKET}/{storage_path}"
    )
    return {
        "id": row["id"],
        # TW-1824 reconciliation: the feed client reads the ref
        # under the key "ref"; media_ref stays the canonical name
        # and url the plain alias. All three carry the same value.
        "ref": media_ref,
        "media_ref": media_ref,
        "url": media_ref,
        "content_type": expected_type,
        "file_size": len(file_bytes),
        "storage_path": storage_path,
    }


def upload_social_media(
    db,
    user_id: UUID,
    *,
    filename: str,
    file_bytes: bytes,
    content_type: str,
    public_base_url: str,
    now=None,
) -> dict:
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    ext, expected_type = _validate_social_media(filename, file_bytes, content_type)
    stored = _store_social_image(
        db,
        ctx,
        ext=ext,
        expected_type=expected_type,
        file_bytes=file_bytes,
        public_base_url=public_base_url,
        now=now,
    )
    return {
        key: stored[key]
        for key in ("id", "ref", "media_ref", "url", "content_type", "file_size")
    }


# ---------------------------------------------------------------------------
# Profile pictures (TW-1829). The founder's shape, Twitter's:
# setting a new profile picture is a post. One endpoint takes the
# image bytes through the same validation family as the post
# media upload, stores them through the same pipeline, points
# the profile's avatar_ref at the new ref, and — when the picture
# actually changed — writes the announcement as a feed post of
# post_type 'profile_picture' carrying the picture, so it reacts,
# comments, and repost-fans-out exactly like any other post.
# "Changed" is judged by content: the upload records carry the
# bytes' sha256, and re-setting the identical picture is a no-op
# that stores nothing and posts nothing. An avatar_ref that did
# not come through the pipeline (set directly on the profile, or
# minted before hashes were recorded) has no hash to compare, so
# setting a picture over it always counts as a change. Clearing
# the picture is supported and never posts.
# ---------------------------------------------------------------------------


def _avatar_upload_row(db, user_id: str, avatar_ref: str) -> dict | None:
    """The rsn_media_uploads row behind a member's current
    avatar_ref, when the ref came through the upload pipeline.
    Refs are public URLs ending in the storage path, so the row
    matches on that suffix, and only among the member's own
    uploads: another member's identical picture is not this
    member's picture."""
    for row in _fetch(db, "rsn_media_uploads", user_id=user_id):
        if avatar_ref.endswith("/" + row["storage_path"]):
            return row
    return None


def _create_profile_picture_post(
    db, ctx: MemberContext, avatar_ref: str, *, now=None
) -> dict:
    """The announcement post for a picture change. System path,
    like create_celebration_post: there is no member route that
    mints this type, it is a fact (the member changed their
    picture) before it is a post. A metro post in the member's
    own name carrying the new picture as its media."""
    now = _resolve_now(now)
    post = _insert(
        db,
        "rsn_posts",
        {
            "id": str(uuid4()),
            "author_id": ctx.user_id,
            "group_id": None,
            "post_type": "profile_picture",
            "body": "New profile picture",
            "media_refs": [avatar_ref],
            "visibility": "metro",
            "audience_scope": "group",
            "created_at": now,
        },
    )
    return _post_out(db, post, ctx)


def set_profile_avatar(
    db,
    user_id: UUID,
    *,
    filename: str,
    file_bytes: bytes,
    content_type: str,
    public_base_url: str,
    now=None,
) -> dict:
    """Upload a new profile picture and set it, in one call.
    Returns the member's profile, whether the picture changed,
    and the announcement post when one was written (None when
    the same picture was set again)."""
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    profile = _fetch_one(db, "rsn_profiles", user_id=ctx.user_id)
    if profile is None:
        raise NotFoundError("no profile yet")
    ext, expected_type = _validate_social_image(filename, file_bytes, content_type)
    now = _resolve_now(now)
    current_ref = profile.get("avatar_ref")
    if current_ref:
        current_row = _avatar_upload_row(db, ctx.user_id, current_ref)
        if (
            current_row is not None
            and current_row.get("content_sha256")
            == hashlib.sha256(file_bytes).hexdigest()
        ):
            # The same picture again: not a change, so no new
            # stored object, no profile write, no second post.
            return {
                "profile": _profile_out(profile),
                "avatar_changed": False,
                "announcement_post": None,
            }
    stored = _store_social_image(
        db,
        ctx,
        ext=ext,
        expected_type=expected_type,
        file_bytes=file_bytes,
        public_base_url=public_base_url,
        now=now,
    )
    # rsn_profiles is keyed by user_id, the upsert's own shape.
    db.table("rsn_profiles").update(
        {"avatar_ref": stored["media_ref"], "updated_at": now}
    ).eq("user_id", ctx.user_id).execute()
    updated = _fetch_one(db, "rsn_profiles", user_id=ctx.user_id)
    post = _create_profile_picture_post(db, ctx, stored["media_ref"], now=now)
    return {
        "profile": _profile_out(updated),
        "avatar_changed": True,
        "announcement_post": post,
    }


def clear_profile_avatar(db, user_id: UUID, *, now=None) -> dict:
    """Remove the profile picture without posting. Returns the
    member's profile and whether a picture was actually set."""
    ctx = get_member_context(db, user_id)
    _require_voice(ctx)
    profile = _fetch_one(db, "rsn_profiles", user_id=ctx.user_id)
    if profile is None:
        raise NotFoundError("no profile yet")
    had_picture = profile.get("avatar_ref") is not None
    if had_picture:
        db.table("rsn_profiles").update(
            {"avatar_ref": None, "updated_at": _resolve_now(now)}
        ).eq("user_id", ctx.user_id).execute()
        profile = _fetch_one(db, "rsn_profiles", user_id=ctx.user_id)
    return {
        "profile": _profile_out(profile),
        "avatar_changed": had_picture,
        "announcement_post": None,
    }


# ---------------------------------------------------------------------------
# Rewards loop (TW-941): the member's own standing detail with
# tier + progress toward the next rung, for the profile display.
# The projection is _project_member_stats (the recompute's own
# I/O) and the ladder math is rewards.progress over trust.py's
# thresholds: this read adds no numbers of its own.
# ---------------------------------------------------------------------------


AGE_BAND_DISPLAY = {
    "age_21_plus": "21+",
    "age_18_20": "18-20",
    "age_16_17": "teen",
}

# The display contract's progress vocabulary (Sofia's TW-941
# display half, frontend/src/lib/socialStanding.js): requirement
# keys translated 1:1 from the canonical rewards keys, with
# `target` naming what rewards calls `required`.
_PROGRESS_KEY_DISPLAY = {
    "completed_nights": "nights",
    "show_rate": "showRate",
    "would_meet_again_rate": "wmaRate",
    "reviews_received": "wmaReviews",
    "hosted_clean": "hostedClean",
    "best_series_streak": "streak",
    "tenure_days": "tenureDays",
}


def _display_progress(next_requirements: list[dict]) -> list[dict]:
    """Translate next-rung requirements into the display contract's
    progress list. The Fixture either/or pair collapses into one
    `corroboration` entry carrying both paths as parts."""
    out: list[dict] = []
    corroboration_parts = []
    corroboration_met = False
    for req in next_requirements:
        if req.get("any_of") == "corroboration":
            part_key = "streak" if req["key"] == "best_series_streak" else "vouches"
            corroboration_parts.append(
                {"key": part_key, "current": req["current"], "target": req["required"]}
            )
            corroboration_met = corroboration_met or req["met"]
            continue
        out.append(
            {
                "key": _PROGRESS_KEY_DISPLAY[req["key"]],
                "current": req["current"],
                "target": req["required"],
                "met": req["met"],
            }
        )
    if corroboration_parts:
        out.append(
            {
                "key": "corroboration",
                "met": corroboration_met,
                "parts": corroboration_parts,
            }
        )
    return out


def get_my_rewards(db, user_id: UUID, *, now=None) -> dict:
    """The standing read. One payload serves two documented shapes:
    the canonical rewards shape (tier / earned_tier / counts /
    next_requirements / ladder) and the TW-941 display contract
    Sofia's profile display consumes (standing_tier / age_band /
    stats / progress / last_movement, in
    frontend/src/lib/socialStanding.js). Field meanings are
    identical; `tier` is the display tier (null while suspended)
    and `standing_tier` is the member's tier as the display
    normalizer expects it (the earned tier, with `suspended`
    carrying the masking)."""
    from . import trust

    ctx = get_member_context(db, user_id)
    _require_not_banned(ctx)
    now = _resolve_now(now)
    stats, dormant_days, _ledger = _project_member_stats(db, ctx.user_id, now)
    out = rewards.progress(stats, dormant_days=dormant_days)
    # Rosa's TW-941 gate semantics on the display fields:
    # standing_tier is the member's tier with the teen cap applied
    # (catalog Section 7: Keyholder does not exist in the teen
    # tier, the top is Pillar); next_tier is always the immediate
    # successor of that tier, and null at the top tier or while
    # suspended. The canonical earned_tier keeps the raw record.
    display_tier = out["earned_tier"]
    if (
        ctx.band == "age_16_17"
        and STANDING_RANK[display_tier] > STANDING_RANK["pillar"]
    ):
        display_tier = "pillar"
    if out["suspended"] or display_tier == "keyholder":
        display_next = None
    elif ctx.band == "age_16_17" and display_tier == "pillar":
        display_next = None
    else:
        display_next = trust.TIER_ORDER[STANDING_RANK[display_tier] + 1]
    display_requirements = (
        rewards.rung_requirements(stats)[display_next] if display_next else []
    )
    decided = stats.completed_nights + stats.no_shows
    # Which force last moved the standing (Section 7.5's owed
    # explanation): conduct when the band suspends the tier,
    # dormancy when decay stepped it below the record's raw tier.
    if out["suspended"]:
        last_movement = "conduct"
    elif trust.earned_tier(stats) != out["earned_tier"]:
        last_movement = "dormancy"
    else:
        last_movement = None
    return {
        "user_id": ctx.user_id,
        "tier": None if out["suspended"] else display_tier,
        "standing_tier": display_tier,
        "earned_tier": out["earned_tier"],
        "band": out["band"],
        "suspended": out["suspended"],
        "age_band": AGE_BAND_DISPLAY.get(ctx.band or ""),
        "show_rate": out["show_rate"],
        # Catalog Section 5 honesty rule: the rate displays only
        # after 5 or more decided RSVPs; below that it is a lie of
        # small numbers and the profile reads "still building".
        "show_rate_display": decided >= 5,
        "would_meet_again_rate": out["would_meet_again_rate"],
        "stats": {
            "completed_nights": stats.completed_nights,
            "decided_rsvps": decided,
            "show_rate": out["show_rate"],
            "reviews_received": stats.reviews_received,
            "would_meet_again_rate": out["would_meet_again_rate"],
            "hosted_clean": stats.hosted_clean,
            "best_series_streak": stats.best_series_streak,
            "distinct_vouches": stats.distinct_vouches,
            "tenure_days": stats.tenure_days,
        },
        "counts": {
            "completed_nights": stats.completed_nights,
            "no_shows": stats.no_shows,
            "rsvps_decided": decided,
            "reviews_received": stats.reviews_received,
            "would_meet_again_positive": stats.would_meet_again_positive,
            "hosted_clean": stats.hosted_clean,
            "best_series_streak": stats.best_series_streak,
            "distinct_vouches": stats.distinct_vouches,
            "tenure_days": stats.tenure_days,
            "dormant_days": dormant_days,
        },
        "next_tier": display_next,
        "progress": (
            None if out["suspended"] else _display_progress(display_requirements)
        ),
        "last_movement": last_movement,
        "next_requirements": display_requirements,
        "ladder": out["ladder"],
    }


# ---------------------------------------------------------------------------
# Reports (TW-941 intake): a filed report is a row in rsn_reports
# with status "open": that table is the safety queue the Phase 6
# Safety Desk (TW-940) triages. Intake rules here: the reporter
# needs voice (the ghost town files nothing, Section 5.11); the
# target must exist and, for feed items, be visible to the
# reporter (an invisible target answers exactly like a nonexistent
# one); the subject of a post or comment report is resolved from
# the item itself, never trusted from the request body; serious
# categories bypass ambassadors to staff at intake (safety.py).
# ---------------------------------------------------------------------------


_DESK_STAFF = "staff"
_DESK_LEAD = "lead"
_DESK_AMBASSADOR = "ambassador"
REPORT_SUBSTANTIATED_WEIGHT = -5
REPORT_UNFOUNDED_WEIGHT = 1


def _audit(db, actor_id, action: str, target: str, detail: str, *, now) -> None:
    _insert(
        db,
        "rsn_audit_log",
        {
            "id": str(uuid4()),
            "actor": str(actor_id),
            "action": action,
            "target": target,
            "detail_hash": hashlib.sha256(detail.encode("utf-8")).hexdigest(),
            "created_at": now,
        },
    )


def _desk_role(db, user_id) -> tuple[str, dict | None]:
    """Resolve the caller's desk role fail-closed. Staff outranks
    ambassador when both rows exist (staff scope is wider)."""
    staff = _fetch_one(db, "rsn_safety_staff", user_id=str(user_id))
    if staff is not None and staff.get("status") == "active":
        return (
            _DESK_LEAD if staff.get("role") == "safety_lead" else _DESK_STAFF,
            staff,
        )
    ambassador = _fetch_one(db, "rsn_ambassadors", user_id=str(user_id))
    if ambassador is not None and ambassador.get("status") == "active":
        return (_DESK_AMBASSADOR, ambassador)
    return ("none", None)


def _require_desk(
    db, actor_id, *, lead: bool = False, allow_ambassador: bool = False
) -> tuple[MemberContext, str, dict]:
    """The one gate for desk authorization (TW-940 fix round 1:
    triage used to hand-roll its own role check and never tested
    suspension). Every desk actor needs a live desk row and must
    not themselves be banned or suspended; ambassadors (only where
    the caller allows them) additionally need voice, because they
    are members first. Age-band attestation is NOT required: the
    desk is staff machinery, not a member surface, and no
    age-rated content moves through it."""
    ctx = get_member_context(db, actor_id)
    _require_not_banned(ctx)
    if ctx.suspended:
        raise ForbiddenError("account suspended by the safety desk")
    role, row = _desk_role(db, actor_id)
    if lead:
        if role != _DESK_LEAD:
            raise ForbiddenError("safety_lead role required for this action")
    elif role == _DESK_AMBASSADOR and allow_ambassador:
        _require_voice(ctx)
    elif role not in (_DESK_STAFF, _DESK_LEAD):
        raise ForbiddenError("safety staff role required for this action")
    return ctx, role, row


def _ambassador_may_see(role_row: dict, report: dict) -> bool:
    """Ambassador case visibility: eligible category AND the case
    metro is the ambassador's metro. No metro, no case."""
    if not safety.ambassador_may_triage(report.get("category") or ""):
        return False
    metro = report.get("metro")
    return metro is not None and metro == role_row.get("metro")


def _report_out(row: dict) -> dict:
    return {
        "id": row["id"],
        "reporter_id": row["reporter_id"],
        "subject_user_id": row.get("subject_user_id"),
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "category": row["category"],
        "description": row["description"],
        "status": row["status"],
        "assigned_to": row.get("assigned_to"),
        "metro": row.get("metro"),
        # Intake routing (TW-648): serious categories land on staff,
        # everything else may be worked by ambassadors first-line.
        "queue": (
            "ambassador" if safety.ambassador_may_triage(row["category"]) else "staff"
        ),
        # TW-941 intake contract: the same routing under the name
        # the member-facing create_report response shipped with.
        # Alias, not a second computation: the two keys never
        # disagree because both read this one expression.
        "triage_queue": (
            "ambassador_triage"
            if safety.ambassador_may_triage(row["category"])
            else "staff"
        ),
        "resolution_note": row.get("resolution_note"),
        "created_at": _iso(row.get("created_at")),
        "resolved_at": _iso(row.get("resolved_at")),
    }


def _report_or_404(db, report_id) -> dict:
    report = _fetch_one(db, "rsn_reports", id=str(report_id))
    if report is None:
        raise NotFoundError()
    return report


def _report_metro(db, payload: models.ReportCreate) -> str | None:
    """Resolve a report's metro for ambassador scoping. Only group
    and event targets resolve; anything else is None and therefore
    staff-only (fail closed)."""
    if payload.target_type == "group":
        group = _fetch_one(db, "rsn_groups", id=str(payload.target_id))
        return group.get("metro") if group else None
    if payload.target_type == "event":
        event = _fetch_one(db, "rsn_events", id=str(payload.target_id))
        if event is None:
            return None
        group = _fetch_one(db, "rsn_groups", id=event["group_id"])
        return group.get("metro") if group else None
    return None


def create_report(
    db, reporter_id: UUID, payload: models.ReportCreate, *, now=None
) -> dict:
    ctx = get_member_context(db, reporter_id)
    _require_voice(ctx)
    # TW-941: the subject is resolved from the target, never trusted
    # from the body: a reported post or comment binds its author, an
    # event/group target must exist, and a user target must be a
    # known member.
    subject_user_id = str(payload.subject_user_id) if payload.subject_user_id else None
    if payload.target_type == "post":
        post = _fetch_one(db, "rsn_posts", id=str(payload.target_id))
        if post is None or not _can_view_post(db, ctx, post):
            raise NotFoundError()
        subject_user_id = post["author_id"]
    elif payload.target_type == "comment":
        comment = _fetch_one(db, "rsn_comments", id=str(payload.target_id))
        if comment is None:
            raise NotFoundError()
        post = _fetch_one(db, "rsn_posts", id=comment["post_id"])
        if post is None or not _can_view_post(db, ctx, post):
            raise NotFoundError()
        subject_user_id = comment["author_id"]
    elif payload.target_type == "event":
        if _fetch_one(db, "rsn_events", id=str(payload.target_id)) is None:
            raise NotFoundError()
    elif payload.target_type == "group":
        if _fetch_one(db, "rsn_groups", id=str(payload.target_id)) is None:
            raise NotFoundError()
    elif payload.target_type == "user":
        known = (
            _fetch_one(db, "vfy_verification_states", user_id=str(payload.target_id))
            or _fetch_one(db, "rsn_trust_scores", user_id=str(payload.target_id))
            or _fetch_one(db, "rsn_profiles", user_id=str(payload.target_id))
        )
        if known is None:
            raise NotFoundError()
        subject_user_id = str(payload.target_id)
    now = _resolve_now(now)
    row = _insert(
        db,
        "rsn_reports",
        {
            "id": str(uuid4()),
            "reporter_id": ctx.user_id,
            "subject_user_id": subject_user_id,
            "target_type": payload.target_type,
            "target_id": str(payload.target_id),
            "category": payload.category,
            "description": payload.description,
            "status": "open",
            "assigned_to": None,
            # TW-940: metro is stamped at intake for ambassador
            # scoping (group/event targets only; fail closed).
            "metro": _report_metro(db, payload),
            "resolution_note": None,
            "created_at": now,
            "resolved_at": None,
        },
    )
    _audit(
        db,
        ctx.user_id,
        "report.filed",
        f"report:{row['id']}",
        payload.category,
        now=now,
    )
    return _report_out(row)


def list_report_queue(
    db, actor_id: UUID, *, status: str | None = None, now=None
) -> list[dict]:
    ctx, role, role_row = _require_desk(db, actor_id, allow_ambassador=True)
    reports = _fetch(db, "rsn_reports")
    if status is not None:
        reports = [r for r in reports if r.get("status") == status]
    if role == _DESK_AMBASSADOR:
        reports = [
            r
            for r in reports
            if r.get("status") in ("open", "triaged")
            and (r.get("assigned_to") is None or r.get("assigned_to") == ctx.user_id)
            and _ambassador_may_see(role_row, r)
        ]
    reports.sort(key=lambda r: str(r.get("created_at") or ""))
    now = _resolve_now(now)
    _audit(
        db,
        ctx.user_id,
        "report.queue_listed",
        "reports:queue",
        f"role={role}",
        now=now,
    )
    return [_report_out(r) for r in reports]


def claim_report(db, actor_id: UUID, report_id: UUID, *, now=None) -> dict:
    ctx, role, role_row = _require_desk(db, actor_id, allow_ambassador=True)
    report = _report_or_404(db, report_id)
    if report["reporter_id"] == ctx.user_id:
        raise ForbiddenError("the reporter cannot triage their own report")
    if report.get("subject_user_id") and report["subject_user_id"] == ctx.user_id:
        # TW-940 fix round 1 (Rosa blocker): the subject of a case
        # never works it, whatever desk role they hold.
        raise ForbiddenError("the subject cannot triage their own case")
    if report.get("status") != "open":
        raise ConflictError(f"report is {report.get('status')}, not open")
    if role == _DESK_AMBASSADOR and not _ambassador_may_see(role_row, report):
        raise ForbiddenError("this category is staff-only at intake")
    now = _resolve_now(now)
    updated = _update_by_id(
        db,
        "rsn_reports",
        report["id"],
        {"status": "triaged", "assigned_to": ctx.user_id},
    )
    _audit(db, ctx.user_id, "report.claimed", f"report:{report['id']}", role, now=now)
    return _report_out(
        updated or {**report, "status": "triaged", "assigned_to": ctx.user_id}
    )


def _linked_sanctions(db, report_id) -> list[dict]:
    return _fetch(db, "rsn_sanctions", source_ref=f"report:{report_id}")


def _linked_bans(db, report_id) -> list[dict]:
    return _fetch(db, "rsn_bans", source_report_id=str(report_id))


def _require_assignee(report: dict, actor_id: str) -> None:
    assigned = report.get("assigned_to")
    if assigned is None:
        raise ConflictError("claim the report before acting on it")
    if assigned != actor_id:
        raise ForbiddenError("report is assigned to another reviewer")


def resolve_report(
    db, actor_id: UUID, report_id: UUID, payload: models.ReportResolve, *, now=None
) -> dict:
    ctx, role, role_row = _require_desk(db, actor_id, allow_ambassador=True)
    report = _report_or_404(db, report_id)
    if report.get("subject_user_id") and report["subject_user_id"] == ctx.user_id:
        # Defense in depth with claim_report: even a subject who
        # somehow holds the claim never resolves their own case
        # (and never collects the report_unfounded trust event).
        raise ForbiddenError("the subject cannot resolve their own case")
    if role == _DESK_AMBASSADOR and not _ambassador_may_see(role_row, report):
        raise ForbiddenError("this category is staff-only at intake")
    if report.get("status") not in ("open", "triaged"):
        raise ConflictError(f"report is already {report.get('status')}")
    _require_assignee(report, ctx.user_id)
    if role == _DESK_AMBASSADOR and payload.outcome not in ("unfounded", "escalated"):
        # TW-648 bounded decisions: ambassadors clear or escalate;
        # 'actioned' is a staff decision backed by a staff sanction.
        raise ForbiddenError("ambassadors may only close as unfounded or escalate")
    now = _resolve_now(now)
    if payload.outcome == "escalated":
        updated = _update_by_id(
            db,
            "rsn_reports",
            report["id"],
            {"status": "open", "assigned_to": None, "resolution_note": payload.note},
        )
        _audit(
            db,
            ctx.user_id,
            "report.escalated",
            f"report:{report['id']}",
            payload.note,
            now=now,
        )
        return _report_out(updated or {**report, "status": "open", "assigned_to": None})
    if payload.outcome == "actioned":
        if not _linked_sanctions(db, report["id"]) and not _linked_bans(
            db, report["id"]
        ):
            raise ConflictError(
                "an actioned resolution requires a sanction or ban issued on this case first"
            )
    updated = _update_by_id(
        db,
        "rsn_reports",
        report["id"],
        {
            "status": payload.outcome,
            "resolved_at": now,
            "resolution_note": payload.note,
        },
    )
    subject_id = report.get("subject_user_id")
    if subject_id:
        if payload.outcome == "actioned":
            _append_trust_event(
                db,
                subject_id,
                "report_substantiated",
                REPORT_SUBSTANTIATED_WEIGHT,
                ref_type="report",
                ref_id=report["id"],
                now=now,
            )
        elif payload.outcome == "unfounded":
            _append_trust_event(
                db,
                subject_id,
                "report_unfounded",
                REPORT_UNFOUNDED_WEIGHT,
                ref_type="report",
                ref_id=report["id"],
                now=now,
            )
    _audit(
        db,
        ctx.user_id,
        "report.resolved",
        f"report:{report['id']}",
        f"outcome={payload.outcome}",
        now=now,
    )
    return _report_out(updated or {**report, "status": payload.outcome})


def get_welfare_case(db, actor_id: UUID, report_id: UUID, *, now=None) -> dict:
    """The Safety Desk working view of one welfare case (TW-1499,
    founder ruling Dec 1 2026): the case plus the subject's
    trusted contacts, the two things a desk worker needs to work
    it. Until now the contacts were reachable only by the member
    themselves, so the desk could see a welfare case in the queue
    but had no lawful path to who to reach for the member.

    Authorization is the desk gate and nothing else: an active
    rsn_safety_staff row (staff or safety_lead), not banned, not
    suspended. Voice standing is NOT required: the desk is staff
    machinery, not a member surface, and a staffer whose own
    verification lapsed keeps the access their role grants
    (_require_desk already encodes this; ambassadors are refused,
    as welfare cases are staff-queue only by design).

    Scope is the case, exactly: the report must be a welfare case
    (the TW-1496 marker), it must sit in the desk queue or be
    assigned to the caller, and the subject never works their own
    case (the TW-940 fix-round-1 rule). Contacts returned are the
    case subject's only, in the member-facing projection: name and
    relationship, never the channel or its hash. Every successful
    open writes an rsn_audit_log row; a refused open writes none.
    """
    ctx, role, role_row = _require_desk(db, actor_id)
    report = _report_or_404(db, report_id)
    if not str(report.get("description") or "").startswith(_WELFARE_CASE_MARKER):
        raise ForbiddenError("not a welfare case")
    if report.get("subject_user_id") and report["subject_user_id"] == ctx.user_id:
        raise ForbiddenError("the subject cannot work their own case")
    assigned = report.get("assigned_to")
    if assigned is not None and assigned != ctx.user_id:
        raise ForbiddenError("case is assigned to another reviewer")
    now = _resolve_now(now)
    contacts: list[dict] = []
    subject_id = report.get("subject_user_id")
    if subject_id:
        rows = _fetch(db, "rsn_trusted_contacts", user_id=subject_id)
        rows.sort(key=lambda r: str(r.get("created_at") or ""))
        contacts = [_trusted_contact_out(r) for r in rows]
    _audit(
        db,
        ctx.user_id,
        "welfare_case.opened",
        f"report:{report['id']}",
        f"role={role}",
        now=now,
    )
    return {"case": _report_out(report), "trusted_contacts": contacts}


_SANCTION_LEVELS = {
    "strike": "strike",
    "suspend": "suspension",
    "restrict": "restriction",
}


def _sanction_out(row: dict) -> dict:
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "identity_anchor_hash": row.get("identity_anchor_hash"),
        "level": row["level"],
        "reason_category": row["reason_category"],
        "source_ref": row.get("source_ref"),
        "scope": row.get("scope"),
        "group_id": row.get("group_id"),
        "issued_by": row["issued_by"],
        "expires_at": _iso(row.get("expires_at")),
        "status": row["status"],
        "note": row.get("note"),
        "created_at": _iso(row.get("created_at")),
    }


def _case_subject(db, report: dict) -> tuple[str, MemberContext]:
    subject_id = report.get("subject_user_id")
    if not subject_id:
        raise ConflictError("report has no subject user to act on")
    subject_ctx = get_member_context(db, subject_id)
    if not subject_ctx.anchor_hash:
        raise ConflictError(
            "subject has no identity anchor; an unanchored sanction cannot be enforced"
        )
    return subject_id, subject_ctx


def _release_rsvps_on_restriction(
    db, *, subject_id, sanction_id, actor_id, now
) -> None:
    """TW-1498 Q4 (founder ruling, 2026-12-01): a restriction
    taking effect releases the subject's RSVPs to events that
    have not yet occurred, and each affected host is notified
    once per event.

    'Not yet occurred' is the service's own boundary (the
    request_rsvp "event has already started" check): an event
    whose starts_at is at or before now is past, and its records
    stand untouched. Cancelled events are skipped the same way.
    Release writes the terminal status 'released' (migration
    social_v5 extends the rsn_rsvps status CHECK): like
    'declined', the row is final, so lifting or overturning the
    restriction later does NOT resurrect the RSVP. A freed
    'going' seat promotes the waitlist, mirroring withdraw_rsvp.

    Host notification rides the TW-1496 outbox seam
    (rsn_notifications, kind 'host_rsvp_released', case_ref =
    the sanction): this layer only enqueues; the Notify
    delivery worker (TW-1515) sends. A host is never notified
    about their own restriction. The pass is idempotent: a
    second restriction finds no live RSVPs left, releases
    nothing, and notifies nobody. Only 'restriction' triggers
    it: a strike changes no attendance, and a suspension is
    time-boxed, so RSVPs past its window stay the member's.
    """
    affected: dict[str, dict] = {}
    for rsvp_row in _fetch(db, "rsn_rsvps", user_id=str(subject_id)):
        if rsvp_row.get("status") not in ("going", "waitlist", "requested"):
            continue
        event = _fetch_one(db, "rsn_events", id=rsvp_row["event_id"])
        if event is None or event.get("status") == "cancelled":
            continue
        starts = _parse_ts(event.get("starts_at"))
        if starts is not None and starts <= now:
            continue
        was_going = rsvp_row.get("status") == "going"
        _update_by_id(db, "rsn_rsvps", rsvp_row["id"], {"status": "released"})
        _audit(
            db,
            actor_id,
            "rsvp.released",
            f"rsvp:{rsvp_row['id']}",
            f"sanction:{sanction_id} event:{event['id']} "
            f"from_status:{rsvp_row.get('status')}",
            now=now,
        )
        entry = affected.setdefault(
            event["id"], {"event": event, "count": 0, "promote": False}
        )
        entry["count"] += 1
        entry["promote"] = entry["promote"] or was_going
    for entry in affected.values():
        event = entry["event"]
        host_id = event.get("host_user_id")
        if host_id and str(host_id) != str(subject_id):
            note = enqueue_notification(
                db,
                user_id=str(host_id),
                kind="host_rsvp_released",
                contact_row=None,
                event_id=event["id"],
                case_ref=sanction_id,
                now=now,
            )
            _audit(
                db,
                actor_id,
                "host.notify_enqueued",
                f"event:{event['id']}",
                f"sanction:{sanction_id} host:{host_id} "
                f"released_rsvps:{entry['count']} notification:{note['id']}",
                now=now,
            )
        if entry["promote"]:
            _promote_waitlist(db, event, now)


def issue_sanction(
    db, actor_id: UUID, report_id: UUID, payload: models.SanctionCreate, *, now=None
) -> dict:
    ctx, _role, _row = _require_desk(db, actor_id)
    report = _report_or_404(db, report_id)
    if report.get("status") != "triaged":
        raise ConflictError("sanctions issue from a claimed (triaged) case")
    _require_assignee(report, ctx.user_id)
    subject_id, subject_ctx = _case_subject(db, report)
    if subject_id == ctx.user_id:
        raise ForbiddenError("a reviewer cannot sanction themselves")
    level = _SANCTION_LEVELS[payload.action]
    now = _resolve_now(now)
    if level == "suspension" and not safety.suspension_within_cap(
        payload.expires_at, now
    ):
        raise ConflictError(
            "a suspension requires an expiry within 72 hours (Section 6.2 cap)"
        )
    if level == "strike" and payload.expires_at is not None:
        raise ConflictError("a strike does not carry an expiry")
    for existing in _linked_sanctions(db, report["id"]):
        if existing.get("status") == "active" and existing.get("level") == level:
            raise ConflictError(
                f"an active {level} sanction already exists on this case"
            )
    row = _insert(
        db,
        "rsn_sanctions",
        {
            "id": str(uuid4()),
            "identity_anchor_hash": subject_ctx.anchor_hash,
            "user_id": subject_id,
            "level": level,
            "reason_category": payload.reason_category,
            "source_ref": f"report:{report['id']}",
            "scope": "platform",
            "group_id": None,
            "issued_by": ctx.user_id,
            "expires_at": payload.expires_at,
            "status": "active",
            "note": payload.note,
            "created_at": now,
        },
    )
    if level == "strike":
        _append_trust_event(
            db,
            subject_id,
            "identity_strike",
            IDENTITY_STRIKE_WEIGHT,
            ref_type="sanction",
            ref_id=row["id"],
            now=now,
        )
    _audit(
        db,
        ctx.user_id,
        "sanction.issued",
        f"sanction:{row['id']}",
        f"level={level}",
        now=now,
    )
    if level == "restriction":
        # TW-1498 Q4: the restriction taking effect also releases
        # the subject's future RSVPs and notifies affected hosts.
        _release_rsvps_on_restriction(
            db,
            subject_id=subject_id,
            sanction_id=row["id"],
            actor_id=ctx.user_id,
            now=now,
        )
    return _sanction_out(row)


def _ban_out(row: dict) -> dict:
    return {
        "id": row["id"],
        "identity_anchor_hash": row.get("identity_anchor_hash"),
        "scope": row["scope"],
        "group_id": row.get("group_id"),
        "reason_category": row["reason_category"],
        "evidence_packet_ref": row.get("evidence_packet_ref"),
        "issued_by": row["issued_by"],
        "issued_at": _iso(row.get("issued_at")),
        "appeal_status": row.get("appeal_status"),
        "lifted_at": _iso(row.get("lifted_at")),
        "source_report_id": row.get("source_report_id"),
        "note": row.get("note"),
    }


def issue_ban(
    db, actor_id: UUID, report_id: UUID, payload: models.BanCreate, *, now=None
) -> dict:
    ctx, _role, _row = _require_desk(db, actor_id, lead=True)
    report = _report_or_404(db, report_id)
    if report.get("status") != "triaged":
        raise ConflictError("bans issue from a claimed (triaged) case")
    _require_assignee(report, ctx.user_id)
    subject_id, subject_ctx = _case_subject(db, report)
    if subject_id == ctx.user_id:
        raise ForbiddenError("a reviewer cannot ban themselves")
    group_id = str(payload.group_id) if payload.group_id else None
    for existing in _fetch(
        db, "rsn_bans", identity_anchor_hash=subject_ctx.anchor_hash
    ):
        if existing.get("lifted_at") is not None:
            continue
        if existing.get("scope") == "platform":
            raise ConflictError(
                "an active platform ban already exists for this identity"
            )
        if (
            payload.scope == "group"
            and existing.get("scope") == "group"
            and existing.get("group_id") == group_id
        ):
            raise ConflictError(
                "an active group ban already exists for this identity in this group"
            )
    now = _resolve_now(now)
    row = _insert(
        db,
        "rsn_bans",
        {
            "id": str(uuid4()),
            "identity_anchor_hash": subject_ctx.anchor_hash,
            "scope": payload.scope,
            "group_id": str(payload.group_id) if payload.group_id else None,
            "reason_category": payload.reason_category,
            "evidence_packet_ref": payload.evidence_packet_ref,
            "issued_by": ctx.user_id,
            "issued_at": now,
            "appeal_status": "none",
            "lifted_at": None,
            "source_report_id": report["id"],
            "note": payload.note,
        },
    )
    _audit(
        db,
        ctx.user_id,
        "ban.issued",
        f"ban:{row['id']}",
        f"scope={payload.scope}",
        now=now,
    )
    return _ban_out(row)


# ---------------------------------------------------------------------------
# Appeals (Section 6.6: ack within 24h, decision within 7 days, by a
# fresh reviewer). Intake is open to the sanctioned / banned member
# themselves even while banned or suspended: see the section header.
# ---------------------------------------------------------------------------


def _appeal_out(row: dict) -> dict:
    created = _parse_ts(row.get("created_at"))
    ack_due = created + safety.APPEAL_ACK_SLA if created else None
    return {
        "id": row["id"],
        "identity_anchor_hash": row.get("identity_anchor_hash"),
        "appellant_user_id": row["appellant_user_id"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "statement": row["statement"],
        "status": row["status"],
        "assigned_to": row.get("assigned_to"),
        "sla_due_at": _iso(row.get("sla_due_at")),
        "ack_due_at": ack_due.isoformat() if ack_due else None,
        "ack_at": _iso(row.get("ack_at")),
        "decided_at": _iso(row.get("decided_at")),
        "decided_by": row.get("decided_by"),
        "outcome_note": row.get("outcome_note"),
        "created_at": _iso(row.get("created_at")),
    }


def _appeal_or_404(db, appeal_id) -> dict:
    appeal = _fetch_one(db, "rsn_appeals", id=str(appeal_id))
    if appeal is None:
        raise NotFoundError()
    return appeal


def _appeal_position(existing_appeals: list[dict], now: datetime) -> dict:
    """Where a target stands for a new appeal (TW-945 item 2): one
    pending appeal blocks another; a decided appeal may be re-filed
    at most once (APPEAL_MAX_PER_TARGET in total) and only after
    APPEAL_REFILE_COOLDOWN from the most recent decision. States:
    pending, limit_reached, cooldown (with next_eligible_at), eligible.
    Whether the target itself is still appealable (active sanction,
    unlifted ban) is the caller's check."""
    decided = [
        a for a in existing_appeals if a.get("status") in safety.DECIDED_APPEAL_STATUSES
    ]
    base = {
        "appeals_decided": len(decided),
        "appeals_max": safety.APPEAL_MAX_PER_TARGET,
        "decided_at": None,
        "next_eligible_at": None,
    }
    if any(a.get("status") in ("submitted", "under_review") for a in existing_appeals):
        return {**base, "state": "pending"}
    if len(decided) >= safety.APPEAL_MAX_PER_TARGET:
        return {**base, "state": "limit_reached"}
    if decided:
        decided_times = [
            ts
            for a in decided
            if (ts := _parse_ts(a.get("decided_at")) or _parse_ts(a.get("created_at")))
            is not None
        ]
        decided_at = max(decided_times, default=None)
        if decided_at is not None:
            refiling_at = decided_at + safety.APPEAL_REFILE_COOLDOWN
            if now < refiling_at:
                return {
                    **base,
                    "state": "cooldown",
                    "decided_at": decided_at,
                    "next_eligible_at": refiling_at,
                }
    return {**base, "state": "eligible"}


def create_appeal(
    db, appellant_id: UUID, payload: models.AppealCreate, *, now=None
) -> dict:
    # Deliberately NOT _require_voice / _require_not_banned: a banned
    # or suspended member must still be able to appeal. This creates
    # no voice, no read access, and nothing public.
    appellant = get_member_context(db, appellant_id)
    anchor = None
    if payload.target_type == "sanction":
        target = _fetch_one(db, "rsn_sanctions", id=str(payload.target_id))
        if target is None:
            raise NotFoundError()
        if target["user_id"] != appellant.user_id:
            raise ForbiddenError("only the sanctioned member may appeal a sanction")
        if target.get("status") != "active":
            raise ConflictError(f"sanction is {target.get('status')}, not active")
        anchor = target.get("identity_anchor_hash")
    else:
        target = _fetch_one(db, "rsn_bans", id=str(payload.target_id))
        if target is None:
            raise NotFoundError()
        if (
            not appellant.anchor_hash
            or target.get("identity_anchor_hash") != appellant.anchor_hash
        ):
            raise ForbiddenError("only the banned member may appeal a ban")
        if target.get("lifted_at") is not None:
            raise ConflictError("ban is already lifted")
        anchor = target.get("identity_anchor_hash")
    now = _resolve_now(now)
    existing_appeals = _fetch(db, "rsn_appeals", target_id=str(payload.target_id))
    # TW-945 item 2 (re-file limit + cooldown), enforced through the
    # same helper the member's own moderation read uses (TW-1828
    # finish), so the appeal screen and this refusal cannot disagree.
    position = _appeal_position(existing_appeals, now)
    if position["state"] == "pending":
        raise ConflictError("an appeal is already pending for this target")
    if position["state"] == "limit_reached":
        raise ConflictError(
            "appeal limit reached for this target: a target may be "
            f"appealed at most {safety.APPEAL_MAX_PER_TARGET} times"
        )
    if position["state"] == "cooldown":
        decided_at = position["decided_at"]
        refiling_at = position["next_eligible_at"]
        raise ConflictError(
            "appeal re-file cooldown: this target was decided on "
            f"{decided_at.date().isoformat()} and may be appealed "
            f"again on or after {refiling_at.date().isoformat()}"
        )
    sla = safety.appeal_sla(now)
    row = _insert(
        db,
        "rsn_appeals",
        {
            "id": str(uuid4()),
            "identity_anchor_hash": anchor,
            "appellant_user_id": appellant.user_id,
            "target_type": payload.target_type,
            "target_id": str(payload.target_id),
            "statement": payload.statement,
            "status": "submitted",
            "assigned_to": None,
            "sla_due_at": sla.decision_due_at,
            "decided_at": None,
            "outcome_note": None,
            "created_at": now,
            "ack_at": None,
            "decided_by": None,
        },
    )
    if payload.target_type == "ban":
        _update_by_id(db, "rsn_bans", target["id"], {"appeal_status": "pending"})
    _audit(
        db,
        appellant.user_id,
        "appeal.filed",
        f"appeal:{row['id']}",
        payload.target_type,
        now=now,
    )
    return _appeal_out(row)


# ---------------------------------------------------------------------------
# The member's own moderation read (TW-1828 finish): the appeal screen.
#
# A member sees the moderation actions that bind them (their own
# sanctions; bans on their identity anchor) in the SUBJECT-SAFE
# projections only (_sanction_out_subject / _ban_out_subject: never
# the staff note, never issued_by, never the anchor), each with its
# appeal position from _appeal_position (the rule create_appeal
# enforces) and the member's own appeals on it in a member-safe shape
# (status and dates; never the assignee, the decider, or the staff
# outcome note). Never the reporter, never the report text.
#
# Like create_appeal, this read deliberately does NOT require voice
# or refuse banned members: the people who most need to appeal are
# exactly the ones a sanction or ban has silenced. Each read is
# audited, as the disclosure read is.
# ---------------------------------------------------------------------------


def _appeal_out_member(row: dict) -> dict:
    return {
        "id": row["id"],
        "status": row["status"],
        "statement": row["statement"],
        "created_at": _iso(row.get("created_at")),
        "ack_at": _iso(row.get("ack_at")),
        "sla_due_at": _iso(row.get("sla_due_at")),
        "decided_at": _iso(row.get("decided_at")),
    }


def _position_out(position: dict, appealable: bool) -> dict:
    state = position["state"] if appealable else "not_appealable"
    return {
        "state": state,
        "can_file": state == "eligible",
        "appeals_decided": position["appeals_decided"],
        "appeals_max": position["appeals_max"],
        "next_eligible_at": (
            position["next_eligible_at"].isoformat()
            if state == "cooldown" and position["next_eligible_at"]
            else None
        ),
    }


def my_moderation(db, user_id: UUID, *, now=None) -> dict:
    ctx = get_member_context(db, user_id, now=now)
    now = _resolve_now(now)
    groups = {g["id"]: g for g in _fetch(db, "rsn_groups")}
    actions: list[dict] = []

    def _with_appeals(kind: str, row: dict, projection: dict, appealable: bool):
        appeals = _fetch(db, "rsn_appeals", target_id=str(row["id"]))
        mine = [a for a in appeals if a.get("appellant_user_id") == ctx.user_id]
        mine.sort(key=lambda a: str(a.get("created_at") or ""))
        group = groups.get(str(row.get("group_id"))) if row.get("group_id") else None
        actions.append(
            {
                "target_type": kind,
                **projection,
                "group_name": group["name"] if group else None,
                "appeal": _position_out(_appeal_position(appeals, now), appealable),
                "my_appeals": [_appeal_out_member(a) for a in mine],
            }
        )

    for row in _fetch(db, "rsn_sanctions", user_id=ctx.user_id):
        expires = _parse_ts(row.get("expires_at"))
        live = row.get("status") == "active" and (expires is None or expires > now)
        _with_appeals("sanction", row, _sanction_out_subject(row), live)
    if ctx.anchor_hash:
        for row in _fetch(db, "rsn_bans", identity_anchor_hash=ctx.anchor_hash):
            _with_appeals(
                "ban", row, _ban_out_subject(row), row.get("lifted_at") is None
            )
    actions.sort(
        key=lambda a: str(a.get("created_at") or a.get("issued_at") or ""),
        reverse=True,
    )
    _audit(
        db, ctx.user_id, "moderation.self_viewed", f"member:{ctx.user_id}", "", now=now
    )
    return {"actions": actions}


def list_appeals(
    db, actor_id: UUID, *, status: str | None = None, now=None
) -> list[dict]:
    ctx, role, _row = _require_desk(db, actor_id)
    appeals = _fetch(db, "rsn_appeals")
    if status is not None:
        appeals = [a for a in appeals if a.get("status") == status]
    appeals.sort(key=lambda a: str(a.get("created_at") or ""))
    _audit(
        db,
        ctx.user_id,
        "appeal.listed",
        "appeals",
        f"role={role}",
        now=_resolve_now(now),
    )
    return [_appeal_out(a) for a in appeals]


def acknowledge_appeal(db, actor_id: UUID, appeal_id: UUID, *, now=None) -> dict:
    ctx, _role, _row = _require_desk(db, actor_id)
    appeal = _appeal_or_404(db, appeal_id)
    if appeal.get("status") != "submitted":
        raise ConflictError(f"appeal is {appeal.get('status')}, not submitted")
    if appeal["appellant_user_id"] == ctx.user_id:
        raise ForbiddenError("the appellant cannot acknowledge their own appeal")
    table = "rsn_sanctions" if appeal["target_type"] == "sanction" else "rsn_bans"
    target = _fetch_one(db, table, id=appeal["target_id"])
    if target is None:
        raise NotFoundError()
    if target.get("issued_by") == ctx.user_id:
        # Acknowledge assigns the case to the acknowledger, so the
        # issuer acknowledging here would self-assign the appeal of
        # their own action (same conflict family as decide_appeal).
        raise ForbiddenError(
            "the issuer cannot acknowledge this appeal (fresh reviewer required)"
        )
    now = _resolve_now(now)
    updated = _update_by_id(
        db,
        "rsn_appeals",
        appeal["id"],
        {"status": "under_review", "assigned_to": ctx.user_id, "ack_at": now},
    )
    _audit(
        db, ctx.user_id, "appeal.acknowledged", f"appeal:{appeal['id']}", "", now=now
    )
    return _appeal_out(updated or appeal)


def decide_appeal(
    db, actor_id: UUID, appeal_id: UUID, payload: models.AppealDecision, *, now=None
) -> dict:
    # safety_lead only (TW-940 fix round 1): issuing a ban takes a
    # lead, so overturning one cannot take less. The section header,
    # the v3 migration header, and the test docstring all stated
    # this from the start; the gate now matches them.
    ctx, role, _row = _require_desk(db, actor_id, lead=True)
    appeal = _appeal_or_404(db, appeal_id)
    if appeal.get("status") not in ("submitted", "under_review"):
        raise ConflictError(f"appeal is already {appeal.get('status')}")
    if appeal["appellant_user_id"] == ctx.user_id:
        raise ForbiddenError("the appellant cannot decide their own appeal")
    assigned = appeal.get("assigned_to")
    if assigned is not None and assigned != ctx.user_id and role != _DESK_LEAD:
        raise ForbiddenError("appeal is assigned to another reviewer")
    table = "rsn_sanctions" if appeal["target_type"] == "sanction" else "rsn_bans"
    target = _fetch_one(db, table, id=appeal["target_id"])
    if target is None:
        raise NotFoundError()
    if target.get("issued_by") == ctx.user_id:
        # Fresh reviewer (Section 6.6): the issuer never decides
        # the appeal of their own sanction or ban.
        raise ForbiddenError(
            "the issuer cannot decide this appeal (fresh reviewer required)"
        )
    now = _resolve_now(now)
    if payload.decision == "overturned":
        if appeal["target_type"] == "sanction":
            _update_by_id(db, "rsn_sanctions", target["id"], {"status": "overturned"})
        else:
            _update_by_id(
                db,
                "rsn_bans",
                target["id"],
                {"lifted_at": now, "appeal_status": "overturned"},
            )
    elif payload.decision == "upheld":
        if appeal["target_type"] == "ban":
            _update_by_id(db, "rsn_bans", target["id"], {"appeal_status": "upheld"})
    else:  # modified
        if appeal["target_type"] != "sanction":
            raise ConflictError(
                "a ban cannot be modified on appeal; uphold or overturn it"
            )
        if payload.modified_level is None:
            raise ConflictError("a modified decision requires modified_level")
        patch = {"level": payload.modified_level}
        if payload.modified_level != "suspension":
            patch["expires_at"] = None
        elif not safety.suspension_within_cap(_parse_ts(target.get("expires_at")), now):
            # The modified outcome keeps the target's existing
            # expiry, so re-validate it against the Section 6.2
            # 72h cap at decision time: present, future, in cap.
            raise ConflictError(
                "modifying to a suspension requires an existing expiry "
                "within 72 hours (Section 6.2 cap)"
            )
        _update_by_id(db, "rsn_sanctions", target["id"], patch)
    updated = _update_by_id(
        db,
        "rsn_appeals",
        appeal["id"],
        {
            "status": payload.decision,
            "decided_at": now,
            "decided_by": ctx.user_id,
            "outcome_note": payload.outcome_note,
            "assigned_to": assigned or ctx.user_id,
        },
    )
    _audit(
        db,
        ctx.user_id,
        "appeal.decided",
        f"appeal:{appeal['id']}",
        f"decision={payload.decision}",
        now=now,
    )
    return _appeal_out(updated or appeal)


# ---------------------------------------------------------------------------
# Evidence packets (hash-chained manifests, spec Section 4) and the
# disclosure workflows. External disclosures are records only: no
# endpoint in this section sends anything anywhere.
# ---------------------------------------------------------------------------


def _packet_out(row: dict) -> dict:
    return {
        "id": row["id"],
        "case_type": row["case_type"],
        "case_ref": row["case_ref"],
        "snapshot_manifest": row.get("snapshot_manifest"),
        "created_by": row["created_by"],
        "created_at": _iso(row.get("created_at")),
        "legal_hold": bool(row.get("legal_hold")),
        "retention_until": _iso(row.get("retention_until")),
    }


def _packet_or_404(db, packet_id) -> dict:
    packet = _fetch_one(db, "rsn_evidence_packets", id=str(packet_id))
    if packet is None:
        raise NotFoundError()
    return packet


def create_evidence_packet(
    db, actor_id: UUID, payload: models.EvidencePacketCreate, *, now=None
) -> dict:
    ctx, _role, _row = _require_desk(db, actor_id)
    case_table = "rsn_reports" if payload.case_type == "report" else "rsn_bans"
    if _fetch_one(db, case_table, id=payload.case_ref) is None:
        raise NotFoundError()
    now = _resolve_now(now)
    row = _insert(
        db,
        "rsn_evidence_packets",
        {
            "id": str(uuid4()),
            "case_type": payload.case_type,
            "case_ref": payload.case_ref,
            "snapshot_manifest": {"items": [], "chain_head": None},
            "created_by": ctx.user_id,
            "created_at": now,
            "legal_hold": False,
            "retention_until": now + timedelta(days=payload.retention_days),
        },
    )
    _audit(
        db,
        ctx.user_id,
        "evidence.created",
        f"packet:{row['id']}",
        payload.case_type,
        now=now,
    )
    return _packet_out(row)


def get_evidence_packet(db, actor_id: UUID, packet_id: UUID, *, now=None) -> dict:
    ctx, role, _row = _require_desk(db, actor_id)
    packet = _packet_or_404(db, packet_id)
    _audit(
        db,
        ctx.user_id,
        "evidence.viewed",
        f"packet:{packet['id']}",
        f"role={role}",
        now=_resolve_now(now),
    )
    return _packet_out(packet)


def attach_evidence(
    db, actor_id: UUID, packet_id: UUID, payload: models.EvidenceItemIn, *, now=None
) -> dict:
    ctx, _role, _row = _require_desk(db, actor_id)
    packet = _packet_or_404(db, packet_id)
    if packet.get("legal_hold"):
        raise ConflictError("packet is on legal hold; its manifest is frozen")
    now = _resolve_now(now)
    manifest = dict(packet.get("snapshot_manifest") or {})
    items = list(manifest.get("items") or [])
    prev_hash = items[-1]["item_hash"] if items else None
    added_at = now.isoformat()
    item_hash = safety.evidence_item_hash(
        prev_hash,
        kind=payload.kind,
        ref=payload.ref,
        content_sha256=payload.content_sha256,
        actor=ctx.user_id,
        added_at=added_at,
    )
    items.append(
        {
            "kind": payload.kind,
            "ref": payload.ref,
            "content_sha256": payload.content_sha256,
            "note": payload.note,
            "added_by": ctx.user_id,
            "added_at": added_at,
            "item_hash": item_hash,
            "prev_hash": prev_hash,
        }
    )
    manifest = {"items": items, "chain_head": item_hash}
    updated = _update_by_id(
        db, "rsn_evidence_packets", packet["id"], {"snapshot_manifest": manifest}
    )
    _audit(
        db,
        ctx.user_id,
        "evidence.attached",
        f"packet:{packet['id']}",
        item_hash,
        now=now,
    )
    return _packet_out(updated or {**packet, "snapshot_manifest": manifest})


def set_evidence_legal_hold(
    db, actor_id: UUID, packet_id: UUID, payload: models.LegalHoldIn, *, now=None
) -> dict:
    ctx, _role, _row = _require_desk(db, actor_id, lead=True)
    packet = _packet_or_404(db, packet_id)
    now = _resolve_now(now)
    updated = _update_by_id(
        db, "rsn_evidence_packets", packet["id"], {"legal_hold": payload.legal_hold}
    )
    _audit(
        db,
        ctx.user_id,
        "evidence.legal_hold",
        f"packet:{packet['id']}",
        f"legal_hold={payload.legal_hold}",
        now=now,
    )
    return _packet_out(updated or {**packet, "legal_hold": payload.legal_hold})


def _sanction_out_subject(row: dict) -> dict:
    """Subject-safe sanction projection: what binds the member and
    when it ends. Never the staff-side note, never issued_by, never
    the identity anchor (staff internals; see the section header)."""
    return {
        "id": row["id"],
        "level": row["level"],
        "reason_category": row["reason_category"],
        "scope": row.get("scope"),
        "group_id": row.get("group_id"),
        "expires_at": _iso(row.get("expires_at")),
        "status": row["status"],
        "created_at": _iso(row.get("created_at")),
    }


def _ban_out_subject(row: dict) -> dict:
    """Subject-safe ban projection, same discipline as
    _sanction_out_subject."""
    return {
        "id": row["id"],
        "scope": row["scope"],
        "group_id": row.get("group_id"),
        "reason_category": row["reason_category"],
        "issued_at": _iso(row.get("issued_at")),
        "appeal_status": row.get("appeal_status"),
        "lifted_at": _iso(row.get("lifted_at")),
    }


def get_report_disclosure(db, viewer_id: UUID, report_id: UUID, *, now=None) -> dict:
    """What each audience may learn about a case, as data. Nothing
    is sent anywhere; the surfaces that render this decide how.

    Audience precedence (TW-940 fix round 1): the case SUBJECT is
    resolved first, so a staff member who is the subject of the
    case gets the subject view, never the staff view (the staff
    view carries the reporter's identity and the report text:
    reporter safety). The staff view itself is gated on a live,
    non-banned, non-suspended desk status; a banned or suspended
    staff member falls through to the party views below and, if
    they are not a party, to the restricted shell.

    - staff / lead (active, not banned, not suspended, and not the
      case subject): the full case (report, sanctions, bans,
      appeals);
    - reporter: outcome only (status, category, sanction levels,
      resolution note, dates). Never evidence, never staff internals;
    - subject: that a case exists against them, its category, the
      sanctions / bans that bind them (subject-safe projections:
      no staff-side note, no issued_by), and their appeal position.
      Never the reporter's identity or the report's description
      (reporter safety);
    - anyone else: the Section 5.9 restricted shell (NotFound).

    Every successful view writes an audit row (TW-801 lens): a
    disclosure read is exactly what the append-only log exists
    for."""
    now = _resolve_now(now)
    viewer = get_member_context(db, viewer_id, now=now)
    report = _report_or_404(db, report_id)
    sanctions = _linked_sanctions(db, report["id"])
    bans = _linked_bans(db, report["id"])
    is_subject = (
        report.get("subject_user_id") is not None
        and report["subject_user_id"] == viewer.user_id
    )
    role, _row = _desk_role(db, viewer_id)
    staff_view = (
        role in (_DESK_STAFF, _DESK_LEAD)
        and not is_subject
        and not viewer.banned
        and not viewer.suspended
    )
    if staff_view:
        target_ids = {s["id"] for s in sanctions} | {b["id"] for b in bans}
        appeals = [
            _appeal_out(a)
            for a in _fetch(db, "rsn_appeals")
            if a.get("target_id") in target_ids
        ]
        _audit(
            db,
            viewer.user_id,
            "report.disclosure_viewed",
            f"report:{report['id']}",
            "audience=staff",
            now=now,
        )
        return {
            "audience": "staff",
            "report": _report_out(report),
            "sanctions": [_sanction_out(s) for s in sanctions],
            "bans": [_ban_out(b) for b in bans],
            "appeals": appeals,
        }
    if is_subject:
        _audit(
            db,
            viewer.user_id,
            "report.disclosure_viewed",
            f"report:{report['id']}",
            "audience=subject",
            now=now,
        )
        return {
            "audience": "subject",
            "report_id": report["id"],
            "status": report["status"],
            "category": report["category"],
            "target_type": report["target_type"],
            "sanctions": [_sanction_out_subject(s) for s in sanctions],
            "bans": [_ban_out_subject(b) for b in bans],
            "can_appeal": any(s.get("status") == "active" for s in sanctions)
            or any(b.get("lifted_at") is None for b in bans),
            "created_at": _iso(report.get("created_at")),
            "resolved_at": _iso(report.get("resolved_at")),
        }
    if report["reporter_id"] == viewer.user_id:
        _audit(
            db,
            viewer.user_id,
            "report.disclosure_viewed",
            f"report:{report['id']}",
            "audience=reporter",
            now=now,
        )
        return {
            "audience": "reporter",
            "report_id": report["id"],
            "status": report["status"],
            "category": report["category"],
            "sanction_levels": [s["level"] for s in sanctions],
            "ban_scopes": [b["scope"] for b in bans if b.get("lifted_at") is None],
            "resolution_note": report.get("resolution_note"),
            "created_at": _iso(report.get("created_at")),
            "resolved_at": _iso(report.get("resolved_at")),
        }
    raise NotFoundError()


def _disclosure_out(row: dict) -> dict:
    return {
        "id": row["id"],
        "packet_id": row["packet_id"],
        "request_type": row["request_type"],
        "requesting_agency": row["requesting_agency"],
        "legal_review_by": row.get("legal_review_by"),
        "disclosed_at": _iso(row.get("disclosed_at")),
        "scope_note": row.get("scope_note"),
        "status": row.get("status"),
        "created_at": _iso(row.get("created_at")),
    }


def create_disclosure(
    db, actor_id: UUID, payload: models.DisclosureCreate, *, now=None
) -> dict:
    ctx, _role, _row = _require_desk(db, actor_id)
    _packet_or_404(db, payload.packet_id)
    now = _resolve_now(now)
    row = _insert(
        db,
        "rsn_disclosures",
        {
            "id": str(uuid4()),
            "packet_id": str(payload.packet_id),
            "request_type": payload.request_type,
            "requesting_agency": payload.requesting_agency,
            "legal_review_by": None,
            "disclosed_at": None,
            "scope_note": payload.scope_note,
            "status": "pending_review",
            "created_at": now,
        },
    )
    _audit(
        db,
        ctx.user_id,
        "disclosure.created",
        f"disclosure:{row['id']}",
        payload.request_type,
        now=now,
    )
    return _disclosure_out(row)


def decide_disclosure(
    db,
    actor_id: UUID,
    disclosure_id: UUID,
    payload: models.DisclosureDecision,
    *,
    now=None,
) -> dict:
    ctx, _role, _row = _require_desk(db, actor_id, lead=True)
    row = _fetch_one(db, "rsn_disclosures", id=str(disclosure_id))
    if row is None:
        raise NotFoundError()
    if row.get("status") != "pending_review":
        raise ConflictError(f"disclosure is already {row.get('status')}")
    now = _resolve_now(now)
    if payload.decision == "disclose":
        patch = {
            "status": "disclosed",
            "disclosed_at": now,
            "legal_review_by": ctx.user_id,
            "scope_note": payload.scope_note or row.get("scope_note"),
        }
    else:
        patch = {
            "status": "denied",
            "legal_review_by": ctx.user_id,
            "scope_note": payload.scope_note or row.get("scope_note"),
        }
    updated = _update_by_id(db, "rsn_disclosures", row["id"], patch)
    _audit(
        db,
        ctx.user_id,
        "disclosure.decided",
        f"disclosure:{row['id']}",
        f"decision={payload.decision}",
        now=now,
    )
    return _disclosure_out(updated or {**row, **patch})
