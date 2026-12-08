"""Twistor Trades map overlay (TW-1778, build half part 1).

OSIRIS-style multi-feed fusion for the Trades BIG MAP, pattern-mined
clean-room from the TW-1737 OSIRIS workup (simplifaisoul/osiris, MIT,
57/100 PATTERN-MINE). No OSIRIS code is used, vendored, or run; the
PATTERN is what lands here:

    public feeds -> adapters -> normalized geo-event store -> map reads

The UI never talks to a raw feed. Every layer is a named record in the
feed registry (source, refresh cadence, license/terms verified
first-hand), every event lands in the store with its source, its layer
attribution, and the time it was fetched, and staleness is computed
from those stored timestamps so a dead feed reads as stale, never live.

Hard fences carried from TW-1737:
- No phone-home geocoder: this package never geocodes. Feeds must
  carry their own geometry; events that arrive without geometry are
  stored as unlocated and counted honestly, never placed by guessing.
- No camera surfaces, no wallet surfaces.
- No paid API and no API key in the default path. FOSS-first, $0.
- Staleness is first-class in the data model (fetched_at everywhere).

Prepared by Twistor Holdings LLC
"""
