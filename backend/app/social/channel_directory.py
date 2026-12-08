"""TW-1750 Twistor Social — the Notify-side channel directory.

TW-1496 set the channel truth: the Social schema stores ONLY
the sha256 of a trusted contact's channel; the raw channel
exists nowhere in the rsn_ tables. TW-1515 built the delivery
worker that resolves hash -> channel through a directory the
Notify layer owns — and stopped at the honest gap that the
directory had no writer anywhere, so every notice resolved
nothing and stayed queued/channel_unresolved.

This module is that writer, and the one implementation of the
directory both sides share:

- record_channel(channel_hash, channel) is called from
  service.add_trusted_contact — the only moment the plaintext
  channel exists — so the directory is populated as a side
  effect of the member adding a contact. No backfill job, no
  second source of truth, no plaintext ever enters the Social
  schema.
- load_directory() is what the delivery worker's resolver
  reads (notify_worker.directory_resolver). Resolution happens
  only inside the delivery path; no read API, list, or detail
  payload anywhere exposes a directory entry.

Privacy bar (the safety core's, applied to this store):

- channel values are never logged — warnings carry the failure
  reason only, never a channel and never directory contents;
- the file is owner-only (0600) and replaced atomically, so a
  crash mid-write never leaves a torn directory;
- a corrupt directory fails closed: reads resolve nothing and
  a provision write refuses to clobber what it cannot parse.

Provisioning is best-effort by design: record_channel never
raises. An unconfigured or unwritable directory returns False
and the member's contact add still succeeds — the delivery
consequence is the honest channel_unresolved state TW-1515
already records, never a false send and never a broken add.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from pathlib import Path

log = logging.getLogger(__name__)

DIRECTORY_ENV = "SOCIAL_NOTIFY_CHANNEL_DIRECTORY"

_LOCK = threading.Lock()


def directory_path() -> Path | None:
    """The configured directory path, or None when this
    deployment has not provisioned one (the pre-TW-1750
    default: resolution and provisioning both no-op)."""
    raw = os.environ.get(DIRECTORY_ENV)
    if not raw:
        return None
    return Path(raw)


def _read_mapping(path: Path) -> dict:
    """Parse the directory file. Missing file reads as empty;
    anything unparsable raises, and callers fail closed."""
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    mapping = json.loads(raw)
    if not isinstance(mapping, dict):
        raise ValueError("channel directory is not a JSON object")
    for key, value in mapping.items():
        if not isinstance(key, str) or not isinstance(value, str):
            # Fail closed structurally: a hand-edited null must
            # never resolve to the literal string "None".
            raise ValueError("channel directory holds a non-string entry")
    return dict(mapping)


def load_directory() -> dict:
    """The full hash -> channel mapping for the delivery
    resolver. Unset, missing, or unreadable all read as empty:
    fail closed to honest 'queued', never guess a channel."""
    path = directory_path()
    if path is None:
        return {}
    try:
        return _read_mapping(path)
    except Exception as exc:
        log.warning("channel directory unusable: %s", exc)
        return {}


def _write_mapping(path: Path, mapping: dict) -> None:
    """Atomically replace the directory file, owner-only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(mapping, fh, sort_keys=True)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def record_channel(channel_hash: str, channel: str) -> bool:
    """Provision one hash -> channel entry. Called at trusted-
    contact add time with the normalized channel (the exact
    string _channel_hash hashed, so resolution is consistent
    by construction). Returns True when the entry is on disk;
    False — never an exception — when the directory is
    unconfigured or the write failed."""
    path = directory_path()
    if path is None:
        return False
    try:
        with _LOCK:
            mapping = _read_mapping(path)
            if mapping.get(channel_hash) == channel:
                return True
            mapping[channel_hash] = channel
            _write_mapping(path, mapping)
        return True
    except Exception as exc:
        log.warning("channel directory provision failed: %s", exc)
        return False


def forget_channel(channel_hash: str) -> bool:
    """Drop one entry (a contact removed at the source). The
    worker's contact_removed terminal state stays the
    authority — this keeps the directory from outliving the
    contact it serves. Same never-raises contract as
    record_channel."""
    path = directory_path()
    if path is None:
        return False
    try:
        with _LOCK:
            mapping = _read_mapping(path)
            if channel_hash not in mapping:
                return True
            del mapping[channel_hash]
            _write_mapping(path, mapping)
        return True
    except Exception as exc:
        log.warning("channel directory forget failed: %s", exc)
        return False
