"""TW-593 Track 2 · Shared API-key auth for the science data layer.

Prepared by Twistor Holdings LLC.

Trust rule (TW-1950, Rex TW-1937 finding 2): every MUTATING endpoint
(ingest, corrections, benchmark submissions) requires a valid API key from
sci_api_keys with write scope; lab-bound keys can only write for their own
lab. Every PAYWALLED read (carbon / subseasonal / crop_climate) requires a
valid API key BOUND to an organization (sci_api_keys.org_id): the org that
is subscription-gated and toll-metered is resolved from the credential,
never from the unauthenticated X-Org-Id header (which is advisory only and
must match the binding when present). Every authenticated call is
rate-limited per key (rate_limit_per_min on the key row, 429 on excess).

Design note: this is a plain function, not a FastAPI Depends sub-dependency,
so lane tests can drive it through their existing fake-DB dependency_overrides
without any override surgery. Endpoints read the X-API-Key header themselves
and call require_science_key().
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import deque
from typing import Any

from fastapi import HTTPException

log = logging.getLogger(__name__)

_KEYS_TABLE = "sci_api_keys"
_DEFAULT_RATE_LIMIT_PER_MIN = 60


class _KeyRateLimiter:
    """Per-process in-memory sliding-window limiter, keyed on API key id.

    Mirrors backend/app/limiter.py semantics (per-process, same as slowapi's
    default storage). A multi-worker deployment should move to shared storage.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str, max_calls: int, window_seconds: int = 60) -> bool:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= max_calls:
                return False
            hits.append(now)
            return True

    def reset(self) -> None:
        """Clear all buckets (tests)."""
        with self._lock:
            self._hits.clear()


_key_limiter = _KeyRateLimiter()


def check_key_rate_limit(key: dict[str, Any]) -> None:
    """Enforce the key's rate_limit_per_min. Raises 429 on excess."""
    limit = key.get("rate_limit_per_min") or _DEFAULT_RATE_LIMIT_PER_MIN
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = _DEFAULT_RATE_LIMIT_PER_MIN
    if limit <= 0:
        return  # non-positive = unlimited (explicit operator choice)
    if not _key_limiter.allow(str(key.get("id")), limit):
        raise HTTPException(
            status_code=429,
            detail=f"API key rate limit exceeded ({limit}/min)",
        )


def hash_key(raw: str) -> str:
    """sha256 of the raw key. The raw key is shown once at creation and never stored."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _lookup_key(x_api_key: str | None, db: Any) -> dict[str, Any]:
    """Resolve a raw API key to its sci_api_keys row. Raises 401 otherwise.

    `db` is the lane's database handle (real Supabase client or test fake) —
    looked up via the same .table().select().eq().execute() contract.
    """
    if not x_api_key:
        raise HTTPException(status_code=401, detail="X-API-Key required")
    res = (
        db.table(_KEYS_TABLE).select("*").eq("key_hash", hash_key(x_api_key)).execute()
    )
    rows = getattr(res, "data", []) or []
    if not rows:
        raise HTTPException(status_code=401, detail="unknown API key")
    key = rows[0]
    if not key.get("is_active", True):
        raise HTTPException(status_code=401, detail="API key revoked")
    return key


def require_science_key(x_api_key: str | None, db: Any, lane: str) -> dict[str, Any]:
    """Enforce a valid API key with write scope for `lane`.

    Required scope: f"science:{lane}:write" or the wildcard "science:*:write".
    Also enforces the key's per-minute rate limit (429 on excess).
    Returns the key record (id, lab_id, org_id, scopes). Raises 401/403.
    """
    key = _lookup_key(x_api_key, db)
    scopes = set(key.get("scopes") or [])
    if f"science:{lane}:write" not in scopes and "science:*:write" not in scopes:
        raise HTTPException(
            status_code=403, detail=f"key lacks scope science:{lane}:write"
        )
    check_key_rate_limit(key)
    return key


def require_science_read_key(
    x_api_key: str | None,
    db: Any,
    lane: str,
    x_org_id: str | None = None,
) -> tuple[dict[str, Any], str]:
    """Enforce a valid, org-bound API key for a paywalled read (TW-1950).

    Accepted scopes: science:{lane}:read, science:{lane}:write (write
    implies read), and the science:*:read / science:*:write wildcards.
    The returned org_id comes from the key row (sci_api_keys.org_id) and is
    the ONLY org the caller may subscription-gate or toll-meter. A key with
    no org binding fails closed (403) — it never serves as "unscoped".
    X-Org-Id is advisory: when present it must equal the bound org, else
    403 (a mismatch is either a client bug or a spoof attempt; both stop).
    Also enforces the key's per-minute rate limit (429 on excess).
    """
    key = _lookup_key(x_api_key, db)
    scopes = set(key.get("scopes") or [])
    accepted = {
        f"science:{lane}:read",
        f"science:{lane}:write",
        "science:*:read",
        "science:*:write",
    }
    if not scopes & accepted:
        raise HTTPException(
            status_code=403, detail=f"key lacks scope science:{lane}:read"
        )
    org_id = key.get("org_id")
    if not org_id:
        raise HTTPException(
            status_code=403,
            detail="API key is not bound to an organization; "
            "paywalled reads require an org-bound key",
        )
    org_id = str(org_id)
    if x_org_id and str(x_org_id) != org_id:
        raise HTTPException(
            status_code=403,
            detail="X-Org-Id does not match the organization bound to this API key",
        )
    check_key_rate_limit(key)
    return key, org_id


def org_id_for_key(
    key: dict[str, Any],
    x_org_id: str | None = None,
    fallback: str = "unscoped",
) -> str:
    """Toll org for a mutation: the key's org binding, never the header.

    Lab-ingest keys may legitimately carry no org binding; those meter to
    `fallback` (never to a header-supplied org). A bound key presented with
    a mismatched X-Org-Id is refused (403), same rule as reads.
    """
    bound = key.get("org_id")
    if not bound:
        return fallback
    bound = str(bound)
    if x_org_id and str(x_org_id) != bound:
        raise HTTPException(
            status_code=403,
            detail="X-Org-Id does not match the organization bound to this API key",
        )
    return bound


def enforce_lab_binding(key: dict[str, Any], lab_ids: list[str]) -> None:
    """A lab-bound key may only write records for its own lab."""
    bound = key.get("lab_id")
    if bound and any(str(lid) != str(bound) for lid in lab_ids):
        raise HTTPException(status_code=403, detail="key is bound to a different lab")
