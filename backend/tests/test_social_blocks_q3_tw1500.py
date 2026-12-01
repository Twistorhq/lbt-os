"""TW-1500 Q3 (founder ruling, Dec 1, 2026): attendee blocks extend
beyond the social layer. When member A blocks member B, the block
also applies between the two of them on three event surfaces:

(a) RSVPs: neither can newly RSVP in a way that surfaces them to
    each other. The host direction already follows from event
    invisibility (_can_view_event refuses a viewer blocked with
    the host). The two writes that surface a pair are the plus-one
    anchor (an RSVP linked to the other member's RSVP row) and the
    couple RSVP (a paired write that creates a row FOR the other
    member); both are refused across a block. A plain RSVP to a
    third party's event the other merely attends surfaces nothing
    (no attendee list exists anywhere in the payloads), so it
    stands, per the ruling's own qualifier.
(b) Check-ins: neither party's check-in is visible to the other.
    The only attendee-to-attendee read of a check-in is the
    encounter confirm, which already refuses across a block; this
    file pins that refusal, including the no-show probe (a
    "did not meet them" confirm against a member who never
    checked in must write nothing across a block).
(c) Location reveals: a reveal between the two is refused in both
    directions (each revealing an event the other hosts), with the
    surface's generic NotFound refusal and no evidence row.

Semantics pinned here (stated on the ticket):
- Existing RSVPs STAND when a block lands: rows, statuses, and
  plus-one anchors are untouched. A block never cancels; cancelling
  on a pair is the Safety Desk restriction path (TW-1498), not the
  block path.
- Neither party is notified and no refusal names the block: every
  surface answers with its own generic refusal, and the block
  itself writes no notification, trust event, or audit row (the
  writer has no audit pattern to extend; reveals and confirms are
  their own evidence rows, and a refused attempt writes none).
- Unblocking restores the surfaces going forward. Nothing was
  removed by the block, so nothing needs resurrecting.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

import pytest
from test_social_core_loop import (
    NOW,
    FakeDb,
    add_member,
    join,
    make_event,
    make_group,
    rsvp,
    set_location,
)

from app.social import models, service

START = NOW + timedelta(hours=1)


@pytest.fixture()
def db():
    return FakeDb()


@pytest.fixture()
def host(db):
    return add_member(db, standing="regular")


@pytest.fixture()
def group(db, host):
    return make_group(db, host)


def _member(db, group, **kw):
    uid = add_member(db, **kw)
    join(db, group, uid)
    return uid


def _block(db, blocker, blocked):
    return service.block_member(
        db, UUID(blocker), models.BlockCreate(user_id=UUID(blocked))
    )


def _unblock(db, blocker, blocked):
    return service.unblock_member(db, UUID(blocker), UUID(blocked))


def _link(db, a, b):
    low, high = sorted([a, b])
    return db.seed(
        "rsn_couple_links",
        {
            "user_low_id": low,
            "user_high_id": high,
            "status": "active",
            "initiated_by": a,
        },
    )


def _checkin(db, uid, event, *, at=None):
    moment = at or (START + timedelta(minutes=5))
    return service.create_checkin(
        db,
        uid,
        models.CheckinCreate(
            event_id=event["id"],
            proof_type="geo_soft",
            within_geofence=True,
            accuracy_bucket="fine",
            observed_at=moment,
        ),
        now=moment,
    )


def _confirm(db, confirmer, event, subject, *, met=True, matched=True):
    return service.record_encounter_confirm(
        db,
        confirmer,
        models.EncounterConfirmCreate(
            event_id=event["id"],
            subject_id=subject,
            met_them=met,
            identity_matched=matched,
        ),
        now=START + timedelta(minutes=20),
    )


# ---------------------------------------------------------------------------
# (a) RSVPs
# ---------------------------------------------------------------------------


class TestRsvpSurfacing:
    def test_rsvp_to_blocked_pairs_own_event_refused_both_directions(
        self, db, group
    ):
        ana = _member(db, group, standing="regular")
        beto = _member(db, group, standing="regular")
        ana_event = make_event(db, ana, group, title="Ana's hike")
        beto_event = make_event(db, beto, group, title="Beto's hike")
        _block(db, ana, beto)
        # Hosting direction, both ways: a member blocked with the
        # host cannot newly RSVP to that host's event.
        with pytest.raises(service.NotFoundError):
            rsvp(db, ana, beto_event)
        with pytest.raises(service.NotFoundError):
            rsvp(db, beto, ana_event)
        assert db.rows("rsn_rsvps") == []
        # Unblock restores the surface going forward.
        _unblock(db, ana, beto)
        assert rsvp(db, ana, beto_event)["status"] == "going"
        assert rsvp(db, beto, ana_event)["status"] == "going"

    def test_plus_one_anchor_across_block_refused(self, db, host, group):
        event = make_event(db, host, group)
        ana = _member(db, group)
        beto = _member(db, group)
        beto_rsvp = rsvp(db, beto, event)
        _block(db, ana, beto)
        # Ana anchoring her RSVP to Beto's row surfaces the pair;
        # refused with the surface's generic anchor error, so the
        # refusal itself does not reveal that a block caused it.
        with pytest.raises(service.ConflictError):
            rsvp(db, ana, event, plus_one_of_rsvp_id=beto_rsvp["id"])
        assert [r for r in db.rows("rsn_rsvps") if r["user_id"] == ana] == []
        # The other direction: Beto cannot anchor to Ana's row either.
        other_event = make_event(db, host, group, title="Second hike")
        ana_rsvp = rsvp(db, ana, other_event)
        with pytest.raises(service.ConflictError):
            rsvp(db, beto, other_event, plus_one_of_rsvp_id=ana_rsvp["id"])
        assert [
            r for r in db.rows("rsn_rsvps") if r["user_id"] == beto
            and r["event_id"] == other_event["id"]
        ] == []
        # Unblock restores anchoring going forward.
        _unblock(db, ana, beto)
        anchored = rsvp(db, ana, event, plus_one_of_rsvp_id=beto_rsvp["id"])
        assert anchored["plus_one_of_rsvp_id"] == beto_rsvp["id"]

    def test_plain_rsvp_to_shared_event_still_allowed(self, db, host, group):
        # The ruling's qualifier: a new RSVP is refused only where it
        # surfaces the pair to each other. No payload lists attendees,
        # so a plain RSVP to a third party's event the blocked member
        # attends surfaces nothing and stands.
        event = make_event(db, host, group)
        ana = _member(db, group)
        beto = _member(db, group)
        rsvp(db, beto, event)
        _block(db, ana, beto)
        out = rsvp(db, ana, event)
        assert out["status"] == "going"
        assert out["plus_one_of_rsvp_id"] is None

    def test_couple_rsvp_across_block_refused_atomically(self, db, host, group):
        event = make_event(db, host, group)
        ana = _member(db, group)
        beto = _member(db, group)
        link = _link(db, ana, beto)
        _block(db, ana, beto)
        # A couple RSVP writes a row FOR the partner and links the
        # pair: the most explicit two-member surface there is. It
        # cannot cross a block between the partners themselves, and
        # the refusal is atomic (zero rows) like every couple gate.
        with pytest.raises(service.ForbiddenError):
            rsvp(db, ana, event, couple_link_id=link["id"])
        assert db.rows("rsn_rsvps") == []
        _unblock(db, ana, beto)
        out = rsvp(db, ana, event, couple_link_id=link["id"])
        assert out["user_id"] == ana
        rows = [r for r in db.rows("rsn_rsvps") if r["event_id"] == event["id"]]
        assert {r["user_id"] for r in rows} == {ana, beto}

    def test_existing_rsvps_stand_when_block_lands(self, db, host, group):
        event = make_event(db, host, group)
        ana = _member(db, group)
        beto = _member(db, group)
        beto_rsvp = rsvp(db, beto, event)
        ana_rsvp = rsvp(db, ana, event, plus_one_of_rsvp_id=beto_rsvp["id"])
        _block(db, ana, beto)
        # Nothing is cancelled or rewritten: cancelling a pair is the
        # restriction path (TW-1498), never the block path.
        rows = {r["user_id"]: r for r in db.rows("rsn_rsvps")}
        assert rows[ana]["status"] == "going"
        assert rows[beto]["status"] == "going"
        assert rows[ana]["plus_one_of_rsvp_id"] == beto_rsvp["id"]
        assert rows[ana]["id"] == ana_rsvp["id"]
        out = service.get_event(db, ana, event["id"])
        assert out["going_count"] == 2


# ---------------------------------------------------------------------------
# (b) Check-ins: visibility between the pair runs through encounter
# confirms, the only attendee-to-attendee read of a check-in.
# ---------------------------------------------------------------------------


class TestCheckinInvisibility:
    def _pair_at_event(self, db, group, event):
        ana = _member(db, group)
        beto = _member(db, group)
        rsvp(db, ana, event)
        rsvp(db, beto, event)
        return ana, beto

    def test_encounter_confirm_refused_both_directions(self, db, host, group):
        event = make_event(db, host, group, starts_at=START)
        ana, beto = self._pair_at_event(db, group, event)
        _checkin(db, ana, event)
        _checkin(db, beto, event)
        _block(db, ana, beto)
        with pytest.raises(service.NotFoundError):
            _confirm(db, ana, event, beto)
        with pytest.raises(service.NotFoundError):
            _confirm(db, beto, event, ana)
        assert db.rows("rsn_encounter_confirms") == []
        # Unblock restores the surface going forward.
        _unblock(db, ana, beto)
        out = _confirm(db, ana, event, beto)
        assert out["subject_id"] == beto

    def test_no_show_probe_across_block_writes_nothing(self, db, host, group):
        event = make_event(db, host, group, starts_at=START)
        ana, beto = self._pair_at_event(db, group, event)
        _checkin(db, ana, event)
        # Beto holds a going RSVP but never checked in: without the
        # block, Ana's "did not meet them" would write a no-show
        # trust event against Beto. Across a block his check-in
        # state (here, its absence) is invisible to her, so the
        # probe is refused and nothing is written against him.
        _block(db, ana, beto)
        with pytest.raises(service.NotFoundError):
            _confirm(db, ana, event, beto, met=False, matched=None)
        assert db.rows("rsn_encounter_confirms") == []
        assert [
            r
            for r in db.rows("rsn_trust_events")
            if r["user_id"] == beto and r["event_type"] == "no_show"
        ] == []


# ---------------------------------------------------------------------------
# (c) Location reveals
# ---------------------------------------------------------------------------


class TestRevealRefusal:
    def test_reveal_refused_both_directions_no_evidence_row(self, db, group):
        ana = _member(db, group, standing="regular")
        beto = _member(db, group, standing="regular")
        starts = NOW + timedelta(days=2)
        ana_event = make_event(db, ana, group, starts_at=starts, title="Ana's")
        beto_event = make_event(db, beto, group, starts_at=starts, title="Beto's")
        set_location(db, ana, ana_event)
        set_location(db, beto, beto_event)
        db.seed("rsn_profiles", {"user_id": ana, "display_name": "Ana A"})
        db.seed("rsn_profiles", {"user_id": beto, "display_name": "Beto B"})
        rsvp(db, beto, ana_event)
        rsvp(db, ana, beto_event)
        at = NOW + timedelta(hours=1)
        # Control: unblocked, Beto's reveal of Ana's event succeeds
        # and writes its evidence row.
        out = service.reveal_event_location(db, beto, ana_event["id"], now=at)
        assert out["street_address"] == "1234 Trailhead Rd, Denver, CO"
        assert len(db.rows("rsn_location_reveals")) == 1
        _block(db, ana, beto)
        # Both directions refused with the generic reveal refusal,
        # and a refused reveal writes no evidence row.
        with pytest.raises(service.NotFoundError):
            service.reveal_event_location(db, beto, ana_event["id"], now=at)
        with pytest.raises(service.NotFoundError):
            service.reveal_event_location(db, ana, beto_event["id"], now=at)
        assert len(db.rows("rsn_location_reveals")) == 1
        # Unblock restores the surface going forward.
        _unblock(db, ana, beto)
        out = service.reveal_event_location(db, ana, beto_event["id"], now=at)
        assert out["street_address"] == "1234 Trailhead Rd, Denver, CO"
        assert len(db.rows("rsn_location_reveals")) == 2


# ---------------------------------------------------------------------------
# Third parties and the no-notification guarantee
# ---------------------------------------------------------------------------


class TestThirdPartiesAndPrivacy:
    def test_third_party_surfaces_unaffected_by_pair_block(
        self, db, host, group
    ):
        event = make_event(db, host, group)
        set_location(db, host, event)
        ana = _member(db, group)
        beto = _member(db, group)
        caro = _member(db, group)
        beto_rsvp = rsvp(db, beto, event)
        _block(db, ana, beto)
        # Caro is not a party to the block: anchoring to Beto's RSVP
        # and revealing the host's event both work exactly as before.
        anchored = rsvp(db, caro, event, plus_one_of_rsvp_id=beto_rsvp["id"])
        assert anchored["plus_one_of_rsvp_id"] == beto_rsvp["id"]
        db.seed("rsn_profiles", {"user_id": caro, "display_name": "Caro C"})
        out = service.reveal_event_location(
            db, caro, event["id"], now=NOW + timedelta(days=6)
        )
        assert out["street_address"] == "1234 Trailhead Rd, Denver, CO"

    def test_block_and_refusals_write_no_notification(self, db, host, group):
        event = make_event(db, host, group)
        ana = _member(db, group)
        beto = _member(db, group)
        beto_rsvp = rsvp(db, beto, event)
        _block(db, ana, beto)
        with pytest.raises(service.ConflictError):
            rsvp(db, ana, event, plus_one_of_rsvp_id=beto_rsvp["id"])
        # Standard block privacy: neither party is told anything.
        # The block and every block-caused refusal write no
        # notification row and no trust event for either member.
        assert db.rows("rsn_notifications") == []
        assert [
            r
            for r in db.rows("rsn_trust_events")
            if r["user_id"] in (ana, beto)
        ] == []
