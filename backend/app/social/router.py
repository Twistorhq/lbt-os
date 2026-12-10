"""TW-650/TW-660 Twistor Social: HTTP API.

Routes are live and authenticated. TW-660 implemented the core loop
(groups, events, series, RSVPs, location reveal, gold listings);
TW-673 added the check-in loop routes (arrival, host confirm,
encounter confirms, welfare, completion, reviews, review summary).
TW-940 implemented reports and the Safety Desk Minimum (triage,
sanctions, bans, appeals, evidence, disclosures) under /safety.
Profiles are implemented in the service layer (TW-1501): the
member's own rsn_profiles row, read and upserted under the verified
token subject.
TW-941 adds the feed routes (posts, comments, reactions), the
standing/rewards read, and report intake: a filed report lands in
rsn_reports, the safety queue the TW-940 Safety Desk triages.
TW-1496 adds the trusted-contact routes; the welfare escalation
behind the welfare route now executes (case, frozen evidence,
enqueued Notify) instead of only recording a claim shape.
TW-1500 adds the block routes (POST / DELETE under /blocks): the
writer for the rsn_blocks rows the read paths already enforce.
TW-1823 adds the member notifications inbox (GET /notifications,
read / read-all), the public profile read (GET /profiles/{id}),
and the media upload that mints post media_refs (POST /media).
TW-1824 adds the follow graph (POST / DELETE / GET under
/follows) and the repost routes (POST / DELETE under
/posts/{id}/repost) whose fan-out the feed read performs.
The TW-1824 reconciliation adds the local member directory
(GET /profiles/local, registered before /profiles/{user_id})
and the media upload's "ref" response alias.
TW-1829 adds the profile-picture flow (POST / DELETE under
/profiles/me/avatar): an upload through the media pipeline's
validation that sets the member's avatar and, on an actual
change, writes the announcement post.

Auth: Twistor Identity JWT (RS256), verified through the identity
service exactly as Telemetry does. The member's user_id is the token
subject; it is never taken from a request body. Ghost-town scopes
(no passed T2 verdict, no voice; spec Section 5.11) are enforced in
the service layer, which re-reads verification state per request;
token minting keeps its own scope discipline Identity-side.

Rate limits (spec Section 3): buckets on every endpoint, strictest
on location reveal and report filing.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from supabase import Client

from ..config import settings
from ..database import get_db
from ..limiter import limiter
from . import models, service

log = logging.getLogger(__name__)

router = APIRouter(prefix="/social", tags=["social"])
_bearer_scheme = HTTPBearer(auto_error=False)


def _verified_claims(
    creds: HTTPAuthorizationCredentials = Depends(_bearer_scheme),
) -> dict:
    if not creds:
        raise HTTPException(status_code=401, detail="missing credentials")
    # Local import: identity is the auth authority; social must not
    # import it at module load (keeps the package importable in tests),
    # and an unauthenticated request never pays for the import.
    from ..identity import service as idn_service
    from ..identity import tokens as idn_tokens

    try:
        claims = idn_tokens.verify_access_token(
            idn_service.get_verification_keypairs(), creds.credentials
        )
    except idn_tokens.TokenError:
        raise HTTPException(status_code=401, detail="invalid token") from None
    if not claims.get("sub"):
        raise HTTPException(status_code=401, detail="token has no subject")
    return claims


def _call(fn, *args, **kwargs) -> Any:
    """Run a service call, converting service refusals into HTTP:
    NotImplementedError is the honest 501 (a phase that has not
    landed), NotFoundError is the Section 5.9 restricted shell (an
    invisible target answers exactly like a nonexistent one),
    ForbiddenError an entitlement refusal, ConflictError a state
    conflict. SQLAlchemy/Postgres errors are never mapped here."""
    try:
        return fn(*args, **kwargs)
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from None
    except service.NotFoundError:
        raise HTTPException(status_code=404, detail="not found") from None
    except service.ForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from None
    except service.ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except service.ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.get("/profiles/me")
@limiter.limit("300/minute")
def get_my_profile(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.get_my_profile, db, UUID(claims["sub"]))


@router.put("/profiles/me")
@limiter.limit("60/minute")
def upsert_my_profile(
    request: Request,
    payload: models.ProfileIn,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.upsert_my_profile, db, UUID(claims["sub"]), payload)


@router.post("/profiles/me/avatar")
@limiter.limit("60/minute")
async def set_my_avatar(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
    file: UploadFile = File(...),
):
    # TW-1829: upload a new profile picture and set it in one
    # call. Bytes are read with the same one byte of headroom as
    # /media so an oversize image is refused by the service's own
    # check. Registered with the other /profiles/me routes, before
    # /profiles/{user_id} can parse "me" as an id.
    file_bytes = await file.read(service.SOCIAL_MEDIA_MAX_BYTES + 1)
    return _call(
        service.set_profile_avatar,
        db,
        UUID(claims["sub"]),
        filename=file.filename or "image",
        file_bytes=file_bytes,
        content_type=file.content_type or "",
        public_base_url=settings.supabase_url,
    )


@router.delete("/profiles/me/avatar")
@limiter.limit("60/minute")
def clear_my_avatar(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    # TW-1829: clearing the picture never posts.
    return _call(service.clear_profile_avatar, db, UUID(claims["sub"]))


@router.get("/profiles/local")
@limiter.limit("300/minute")
def list_local_profiles(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    # TW-1824 reconciliation: the metro directory the feed's
    # members rail reads. Registered BEFORE /profiles/{user_id}
    # on purpose: the literal "local" segment must never fall
    # into the UUID path parameter, where it failed validation
    # with a 422 the client could not type as not-live.
    return _call(service.list_local_profiles, db, UUID(claims["sub"]))


@router.get("/search")
@limiter.limit("120/minute")
def search(
    request: Request,
    q: str = "",
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    # TW-1828: the top-bar member search. People / Groups / Nights,
    # each a filter over a read that already enforces its own
    # visibility (blocks, bans, bands, hidden groups).
    return _call(service.search_social, db, UUID(claims["sub"]), q)


@router.get("/profiles/{user_id}")
@limiter.limit("300/minute")
def get_public_profile(
    request: Request,
    user_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    # TW-1823: the member-safe public read (display name and the
    # public field list only; blocks and bans answer as the
    # restricted shell). Registered after the /profiles/me routes
    # so "me" never parses as a user id.
    return _call(service.get_public_profile, db, UUID(claims["sub"]), user_id)


@router.post("/blocks", status_code=201)
@limiter.limit("60/minute")
def block_member(
    request: Request,
    payload: models.BlockCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.block_member, db, UUID(claims["sub"]), payload)


@router.delete("/blocks/{blocked_id}")
@limiter.limit("60/minute")
def unblock_member(
    request: Request,
    blocked_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.unblock_member, db, UUID(claims["sub"]), blocked_id)


@router.post("/follows", status_code=201)
@limiter.limit("60/minute")
def follow_member(
    request: Request,
    payload: models.FollowCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    # TW-1824: the follow graph the repost fan-out rides.
    return _call(service.follow_member, db, UUID(claims["sub"]), payload)


@router.delete("/follows/{followee_id}")
@limiter.limit("60/minute")
def unfollow_member(
    request: Request,
    followee_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.unfollow_member, db, UUID(claims["sub"]), followee_id)


@router.get("/follows/followers")
@limiter.limit("300/minute")
def list_followers(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.list_followers, db, UUID(claims["sub"]))


@router.get("/follows/following")
@limiter.limit("300/minute")
def list_following(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.list_following, db, UUID(claims["sub"]))


@router.post("/groups", status_code=201)
@limiter.limit("60/minute")
def create_group(
    request: Request,
    payload: models.GroupCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.create_group, db, UUID(claims["sub"]), payload)


@router.get("/groups")
@limiter.limit("300/minute")
def list_groups(
    request: Request,
    metro: str | None = None,
    category: str | None = None,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(
        service.list_groups, db, UUID(claims["sub"]), metro=metro, category=category
    )


@router.get("/groups/{group_id}")
@limiter.limit("300/minute")
def get_group(
    request: Request,
    group_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.get_group, db, UUID(claims["sub"]), group_id)


@router.post("/groups/{group_id}/join", status_code=201)
@limiter.limit("60/minute")
def join_group(
    request: Request,
    group_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.join_group, db, UUID(claims["sub"]), group_id)


@router.post("/groups/{group_id}/memberships/{user_id}/decision")
@limiter.limit("60/minute")
def decide_membership(
    request: Request,
    group_id: UUID,
    user_id: UUID,
    payload: models.MembershipDecision,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(
        service.decide_membership,
        db,
        UUID(claims["sub"]),
        group_id,
        user_id,
        payload,
    )


@router.post("/groups/{group_id}/memberships/{user_id}/role")
@limiter.limit("60/minute")
def set_member_role(
    request: Request,
    group_id: UUID,
    user_id: UUID,
    payload: models.MemberRoleUpdate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(
        service.set_member_role,
        db,
        UUID(claims["sub"]),
        group_id,
        user_id,
        payload,
    )


@router.post("/events", status_code=201)
@limiter.limit("60/minute")
def create_event(
    request: Request,
    payload: models.EventCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.create_event, db, UUID(claims["sub"]), payload)


@router.get("/nights")
@limiter.limit("300/minute")
def list_nights(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    # TW-1828 finish: the composite nights read (TW-1830 settlement).
    # Member events and listings stay sibling kinds; each card names
    # its kind and details through its own canonical route.
    return _call(service.list_nights, db, UUID(claims["sub"]))


@router.get("/events/{event_id}")
@limiter.limit("300/minute")
def get_event(
    request: Request,
    event_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.get_event, db, UUID(claims["sub"]), event_id)


@router.post("/events/{event_id}/rsvps", status_code=201)
@limiter.limit("60/minute")
def request_rsvp(
    request: Request,
    event_id: UUID,
    payload: models.RsvpCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    if payload.event_id != event_id:
        raise HTTPException(
            status_code=422, detail="event_id in body must match the path"
        )
    return _call(service.request_rsvp, db, UUID(claims["sub"]), payload)


@router.post("/rsvps/{rsvp_id}/decision")
@limiter.limit("60/minute")
def decide_rsvp(
    request: Request,
    rsvp_id: UUID,
    payload: models.RsvpDecision,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.decide_rsvp, db, UUID(claims["sub"]), rsvp_id, payload)


@router.post("/events/{event_id}/reveal")
@limiter.limit("5/minute")
def reveal_event_location(
    request: Request,
    event_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    # The service re-evaluates the full Section 8 condition set at
    # request time and logs every successful reveal; the 5/minute
    # bucket is the strictest on the router by design (Section 3).
    return _call(service.reveal_event_location, db, UUID(claims["sub"]), event_id)


@router.post("/events/{event_id}/location")
@limiter.limit("60/minute")
def set_event_location(
    request: Request,
    event_id: UUID,
    payload: models.EventLocationIn,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.set_event_location, db, UUID(claims["sub"]), event_id, payload)


@router.post("/rsvps/{rsvp_id}/withdraw")
@limiter.limit("60/minute")
def withdraw_rsvp(
    request: Request,
    rsvp_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.withdraw_rsvp, db, UUID(claims["sub"]), rsvp_id)


@router.post("/series", status_code=201)
@limiter.limit("60/minute")
def create_series(
    request: Request,
    payload: models.SeriesCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.create_series, db, UUID(claims["sub"]), payload)


@router.get("/series/{series_id}")
@limiter.limit("300/minute")
def get_series(
    request: Request,
    series_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.get_series, db, UUID(claims["sub"]), series_id)


@router.post("/series/{series_id}/location")
@limiter.limit("60/minute")
def set_series_location(
    request: Request,
    series_id: UUID,
    payload: models.EventLocationIn,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(
        service.set_series_location, db, UUID(claims["sub"]), series_id, payload
    )


@router.get("/listings")
@limiter.limit("300/minute")
def list_listings(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.list_listings, db, UUID(claims["sub"]))


@router.get("/listings/{listing_id}")
@limiter.limit("300/minute")
def get_listing(
    request: Request,
    listing_id: str,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.get_listing, db, UUID(claims["sub"]), listing_id)


@router.post("/events/{event_id}/checkins", status_code=201)
@limiter.limit("60/minute")
def create_checkin(
    request: Request,
    event_id: UUID,
    payload: models.CheckinCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    if payload.event_id != event_id:
        raise HTTPException(
            status_code=422, detail="event_id in body must match the path"
        )
    return _call(service.create_checkin, db, UUID(claims["sub"]), payload)


@router.post("/events/{event_id}/attendees/{user_id}/host-confirm", status_code=201)
@limiter.limit("60/minute")
def host_confirm_checkin(
    request: Request,
    event_id: UUID,
    user_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    # The door path (TW-673): the host named in the token stamps the
    # attendee named in the path. The service refuses anyone who is
    # not the event's host.
    return _call(
        service.host_confirm_checkin, db, UUID(claims["sub"]), event_id, user_id
    )


@router.post("/events/{event_id}/encounter-confirms", status_code=201)
@limiter.limit("60/minute")
def record_encounter_confirm(
    request: Request,
    event_id: UUID,
    payload: models.EncounterConfirmCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    if payload.event_id != event_id:
        raise HTTPException(
            status_code=422, detail="event_id in body must match the path"
        )
    return _call(service.record_encounter_confirm, db, UUID(claims["sub"]), payload)


@router.post("/events/{event_id}/welfare", status_code=201)
@limiter.limit("60/minute")
def respond_welfare_check(
    request: Request,
    event_id: UUID,
    payload: models.WelfareResponseIn,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    if payload.event_id != event_id:
        raise HTTPException(
            status_code=422, detail="event_id in body must match the path"
        )
    return _call(service.respond_welfare_check, db, UUID(claims["sub"]), payload)


@router.post("/me/trusted-contacts", status_code=201)
@limiter.limit("60/minute")
def add_trusted_contact(
    request: Request,
    payload: models.TrustedContactCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.add_trusted_contact, db, UUID(claims["sub"]), payload)


@router.get("/me/trusted-contacts")
@limiter.limit("300/minute")
def list_trusted_contacts(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.list_trusted_contacts, db, UUID(claims["sub"]))


@router.post("/events/{event_id}/complete")
@limiter.limit("60/minute")
def complete_event(
    request: Request,
    event_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.complete_event, db, UUID(claims["sub"]), event_id)


@router.post("/events/{event_id}/reviews", status_code=201)
@limiter.limit("60/minute")
def create_review(
    request: Request,
    event_id: UUID,
    payload: models.ReviewCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    if payload.event_id != event_id:
        raise HTTPException(
            status_code=422, detail="event_id in body must match the path"
        )
    return _call(service.create_review, db, UUID(claims["sub"]), payload)


@router.get("/profiles/me/review-summary")
@limiter.limit("300/minute")
def get_my_review_summary(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.my_review_summary, db, UUID(claims["sub"]))


@router.get("/me/standing")
@limiter.limit("300/minute")
def get_my_standing(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    # TW-941 rewards loop: tier + progress toward the next rung.
    # This is the canonical path Sofia's display client calls
    # (frontend/src/lib/socialStandingClient.js, STANDING_PATH
    # "/social/me/standing"); /profiles/me/standing below is the
    # same payload under the profiles namespace.
    return _call(service.get_my_rewards, db, UUID(claims["sub"]))


@router.get("/profiles/me/standing")
@limiter.limit("300/minute")
def get_my_standing_in_profiles(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.get_my_rewards, db, UUID(claims["sub"]))


@router.post("/posts", status_code=201)
@limiter.limit("60/minute")
def create_post(
    request: Request,
    payload: models.PostCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.create_post, db, UUID(claims["sub"]), payload)


@router.get("/feed")
@limiter.limit("300/minute")
def list_feed(
    request: Request,
    group_id: UUID | None = None,
    limit: int = 50,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(
        service.list_feed, db, UUID(claims["sub"]), group_id=group_id, limit=limit
    )


@router.get("/posts/{post_id}")
@limiter.limit("300/minute")
def get_post(
    request: Request,
    post_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.get_post, db, UUID(claims["sub"]), post_id)


@router.post("/posts/{post_id}/comments", status_code=201)
@limiter.limit("60/minute")
def create_comment(
    request: Request,
    post_id: UUID,
    payload: models.CommentCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.create_comment, db, UUID(claims["sub"]), post_id, payload)


@router.get("/posts/{post_id}/comments")
@limiter.limit("300/minute")
def list_comments(
    request: Request,
    post_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.list_comments, db, UUID(claims["sub"]), post_id)


@router.post("/posts/{post_id}/reactions", status_code=201)
@limiter.limit("60/minute")
def add_reaction(
    request: Request,
    post_id: UUID,
    payload: models.ReactionCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.add_reaction, db, UUID(claims["sub"]), post_id, payload.kind)


@router.delete("/posts/{post_id}/reactions/{kind}")
@limiter.limit("60/minute")
def remove_reaction(
    request: Request,
    post_id: UUID,
    kind: str,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.remove_reaction, db, UUID(claims["sub"]), post_id, kind)


@router.post("/posts/{post_id}/repost", status_code=201)
@limiter.limit("60/minute")
def repost_post(
    request: Request,
    post_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    # TW-1824: the TikTok-shape repost. The share row fans out to
    # the reposter's followers at feed read time; the service
    # enforces view access, group scope, and group bans.
    return _call(service.repost_post, db, UUID(claims["sub"]), post_id)


@router.delete("/posts/{post_id}/repost")
@limiter.limit("60/minute")
def undo_repost(
    request: Request,
    post_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.undo_repost, db, UUID(claims["sub"]), post_id)


@router.get("/notifications")
@limiter.limit("300/minute")
def list_notifications(
    request: Request,
    limit: int = 50,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    # TW-1823: the member's own inbox (rsn_member_notifications).
    # This is not the TW-1496 welfare outbox; see the service
    # section header.
    return _call(
        service.list_member_notifications, db, UUID(claims["sub"]), limit=limit
    )


@router.post("/notifications/read-all")
@limiter.limit("60/minute")
def mark_all_notifications_read(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.mark_all_notifications_read, db, UUID(claims["sub"]))


@router.post("/notifications/{notification_id}/read")
@limiter.limit("60/minute")
def mark_notification_read(
    request: Request,
    notification_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(
        service.mark_notification_read, db, UUID(claims["sub"]), notification_id
    )


@router.post("/media", status_code=201)
@limiter.limit("60/minute")
async def upload_media(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
    file: UploadFile = File(...),
):
    # TW-1823: mint a media_ref for a post (images; short video
    # since TW-1828). Bytes are read with one byte of headroom over
    # the largest service limit so an oversize
    # upload is refused by the service's own check, never by a
    # silent truncation.
    file_bytes = await file.read(service.SOCIAL_UPLOAD_READ_CAP)
    return _call(
        service.upload_social_media,
        db,
        UUID(claims["sub"]),
        filename=file.filename or "image",
        file_bytes=file_bytes,
        content_type=file.content_type or "",
        public_base_url=settings.supabase_url,
    )


@router.post("/reports", status_code=201)
@limiter.limit("10/hour")
def create_report(
    request: Request,
    payload: models.ReportCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.create_report, db, UUID(claims["sub"]), payload)


# ---------------------------------------------------------------------------
# TW-940 Safety Desk Minimum. Authorization lives in the service
# layer (rsn_safety_staff / rsn_ambassadors role rows, fail closed);
# see service.py's Safety Desk section header for who may do what
# and the per-action rsn_audit_log trail. Disclosure endpoints are
# data only: nothing here sends anything externally.
# ---------------------------------------------------------------------------


@router.get("/safety/reports")
@limiter.limit("300/minute")
def list_report_queue(
    request: Request,
    status: str | None = None,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.list_report_queue, db, UUID(claims["sub"]), status=status)


@router.post("/safety/reports/{report_id}/claim")
@limiter.limit("60/minute")
def claim_report(
    request: Request,
    report_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.claim_report, db, UUID(claims["sub"]), report_id)


@router.post("/safety/reports/{report_id}/resolve")
@limiter.limit("60/minute")
def resolve_report(
    request: Request,
    report_id: UUID,
    payload: models.ReportResolve,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.resolve_report, db, UUID(claims["sub"]), report_id, payload)


@router.post("/safety/reports/{report_id}/sanctions", status_code=201)
@limiter.limit("60/minute")
def issue_sanction(
    request: Request,
    report_id: UUID,
    payload: models.SanctionCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.issue_sanction, db, UUID(claims["sub"]), report_id, payload)


@router.post("/safety/reports/{report_id}/ban", status_code=201)
@limiter.limit("60/minute")
def issue_ban(
    request: Request,
    report_id: UUID,
    payload: models.BanCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.issue_ban, db, UUID(claims["sub"]), report_id, payload)


@router.get("/safety/reports/{report_id}/disclosure")
@limiter.limit("300/minute")
def get_report_disclosure(
    request: Request,
    report_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.get_report_disclosure, db, UUID(claims["sub"]), report_id)


@router.get("/safety/reports/{report_id}/welfare-case")
@limiter.limit("300/minute")
def get_welfare_case(
    request: Request,
    report_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.get_welfare_case, db, UUID(claims["sub"]), report_id)


@router.post("/safety/appeals", status_code=201)
@limiter.limit("60/minute")
def create_appeal(
    request: Request,
    payload: models.AppealCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.create_appeal, db, UUID(claims["sub"]), payload)


@router.get("/me/moderation")
@limiter.limit("120/minute")
def get_my_moderation(
    request: Request,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    # TW-1828 finish: the member's own appeal screen read. Subject-safe
    # projections and appeal positions only; never staff internals.
    return _call(service.my_moderation, db, UUID(claims["sub"]))


@router.get("/safety/appeals")
@limiter.limit("300/minute")
def list_appeals(
    request: Request,
    status: str | None = None,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.list_appeals, db, UUID(claims["sub"]), status=status)


@router.post("/safety/appeals/{appeal_id}/acknowledge")
@limiter.limit("60/minute")
def acknowledge_appeal(
    request: Request,
    appeal_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.acknowledge_appeal, db, UUID(claims["sub"]), appeal_id)


@router.post("/safety/appeals/{appeal_id}/decision")
@limiter.limit("60/minute")
def decide_appeal(
    request: Request,
    appeal_id: UUID,
    payload: models.AppealDecision,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.decide_appeal, db, UUID(claims["sub"]), appeal_id, payload)


@router.post("/safety/evidence", status_code=201)
@limiter.limit("60/minute")
def create_evidence_packet(
    request: Request,
    payload: models.EvidencePacketCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.create_evidence_packet, db, UUID(claims["sub"]), payload)


@router.get("/safety/evidence/{packet_id}")
@limiter.limit("300/minute")
def get_evidence_packet(
    request: Request,
    packet_id: UUID,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.get_evidence_packet, db, UUID(claims["sub"]), packet_id)


@router.post("/safety/evidence/{packet_id}/items", status_code=201)
@limiter.limit("60/minute")
def attach_evidence(
    request: Request,
    packet_id: UUID,
    payload: models.EvidenceItemIn,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.attach_evidence, db, UUID(claims["sub"]), packet_id, payload)


@router.post("/safety/evidence/{packet_id}/legal-hold")
@limiter.limit("60/minute")
def set_evidence_legal_hold(
    request: Request,
    packet_id: UUID,
    payload: models.LegalHoldIn,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(
        service.set_evidence_legal_hold, db, UUID(claims["sub"]), packet_id, payload
    )


@router.post("/safety/disclosures", status_code=201)
@limiter.limit("60/minute")
def create_disclosure(
    request: Request,
    payload: models.DisclosureCreate,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(service.create_disclosure, db, UUID(claims["sub"]), payload)


@router.post("/safety/disclosures/{disclosure_id}/decision")
@limiter.limit("60/minute")
def decide_disclosure(
    request: Request,
    disclosure_id: UUID,
    payload: models.DisclosureDecision,
    claims: dict = Depends(_verified_claims),
    db: Client = Depends(get_db),
):
    return _call(
        service.decide_disclosure, db, UUID(claims["sub"]), disclosure_id, payload
    )
