"""Reed-Solomon ECC wrapper around ``reedsolo``.

Parameterized by redundancy rate: nsym parity bytes per 255-byte RS block are
chosen so that parity/(data+parity) ~= redundancy.  reedsolo chunks long
messages internally, so encode/decode work on arbitrary-length payloads.
"""

from __future__ import annotations

import math

from reedsolo import RSCodec, ReedSolomonError


class EccError(Exception):
    pass


def nsym_for_rate(redundancy: float) -> int:
    """Parity symbols per 255-byte block for a target redundancy fraction."""
    nsym = math.ceil(255 * redundancy)
    return max(2, min(nsym, 254) & ~1)  # even, at least 2, leaves >=1 data byte


def encode(data: bytes, redundancy: float = 0.2) -> bytes:
    return bytes(RSCodec(nsym_for_rate(redundancy)).encode(bytearray(data)))


def decode(coded: bytes, redundancy: float = 0.2) -> tuple[bytes, int]:
    """Return (decoded payload, number of corrected symbols).

    Raises EccError when the corruption exceeds the code's capability.
    """
    try:
        decoded, _full, errata = RSCodec(nsym_for_rate(redundancy)).decode(
            bytearray(coded)
        )
    except ReedSolomonError as exc:
        raise EccError(str(exc)) from exc
    return bytes(decoded), len(errata)


def encoded_length(payload_len: int, redundancy: float = 0.2) -> int:
    nsym = nsym_for_rate(redundancy)
    chunk = 255 - nsym
    blocks = math.ceil(payload_len / chunk)
    return payload_len + blocks * nsym
