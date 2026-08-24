"""Distortion-free embedding channel: cyclic vertex rotation per facet.

An STL facet lists its three vertices in one of three cyclic orders
(V0,V1,V2), (V1,V2,V0), (V2,V0,V1).  All three describe the identical
triangle with identical winding (hence identical outward normal), so the
choice of rotation is a free ternary symbol per facet: log2(3) ~ 1.585 bits.

Bit-to-trit packing: blocks of 19 bits are written as 12 trits
(2^19 = 524288 <= 3^12 = 531441), i.e. 1.583 bits/facet effective -- within
0.1% of channel capacity while keeping a single corrupted facet's damage
confined to one 19-bit block (matters for Reed-Solomon).  A 'direct' mode
writes 1 bit/facet (trit = bit) for streams that must be scored bitwise
per-facet, like the Tardos codeword.

Facet positions are assigned by a keyed pseudorandom permutation
(HMAC-SHA256-seeded), so payload bits are spread over the whole mesh.
"""

from __future__ import annotations

import hashlib
import hmac
import math

import numpy as np

LOG2_3 = math.log2(3.0)
PACK_BITS = 19  # bits per packed block
PACK_TRITS = 12  # trits per packed block; 3**12 >= 2**19


def capacity_bits(facet_count: int) -> int:
    """Theoretical channel capacity of the mesh in bits."""
    return math.floor(facet_count * LOG2_3)


def packed_capacity_bits(facet_count: int) -> int:
    """Capacity actually achievable with the 19-bit/12-trit block packing."""
    return (facet_count // PACK_TRITS) * PACK_BITS


def keyed_bit_order(facet_count: int, secret_key: bytes) -> np.ndarray:
    """Pseudorandom permutation of facet indices, derived from the key."""
    digest = hmac.new(secret_key, b"stlmark/facet-order", hashlib.sha256).digest()
    rng = np.random.default_rng(np.frombuffer(digest, dtype=np.uint64))
    return rng.permutation(facet_count)


def bits_to_trits_packed(bits: np.ndarray) -> np.ndarray:
    """Pack a bit array into trits, PACK_BITS bits -> PACK_TRITS trits."""
    bits = np.asarray(bits, dtype=np.int64)
    pad = (-len(bits)) % PACK_BITS
    if pad:
        bits = np.concatenate([bits, np.zeros(pad, dtype=np.int64)])
    blocks = bits.reshape(-1, PACK_BITS)
    weights = 1 << np.arange(PACK_BITS - 1, -1, -1, dtype=np.int64)
    values = (blocks * weights).sum(axis=1)
    trits = np.empty((len(values), PACK_TRITS), dtype=np.int8)
    for t in range(PACK_TRITS - 1, -1, -1):
        trits[:, t] = values % 3
        values //= 3
    return trits.reshape(-1)


def trits_to_bits_packed(trits: np.ndarray, n_bits: int) -> np.ndarray:
    """Inverse of bits_to_trits_packed; returns the first n_bits bits."""
    trits = np.asarray(trits, dtype=np.int64).reshape(-1, PACK_TRITS)
    weights = 3 ** np.arange(PACK_TRITS - 1, -1, -1, dtype=np.int64)
    values = (trits * weights).sum(axis=1)
    bits = np.empty((len(values), PACK_BITS), dtype=np.int8)
    for b in range(PACK_BITS - 1, -1, -1):
        bits[:, b] = values & 1
        values >>= 1
    return bits.reshape(-1)[:n_bits]


def n_trits_for_bits(n_bits: int) -> int:
    return math.ceil(n_bits / PACK_BITS) * PACK_TRITS


def apply_rotations(vertices: np.ndarray, rotations: np.ndarray) -> np.ndarray:
    """Cyclically rotate each facet's vertex triple by its rotation value.

    rotation r maps (V0,V1,V2) -> (Vr, V(r+1)%3, V(r+2)%3): pure reindexing,
    no coordinate is ever modified, so geometry is bit-exact.
    """
    count = len(vertices)
    idx = (np.arange(3)[None, :] + rotations[:, None]) % 3
    return vertices[np.arange(count)[:, None], idx]


def read_rotations(
    reference_vertices: np.ndarray, suspect_vertices: np.ndarray
) -> np.ndarray:
    """Recover per-facet rotation of suspect relative to reference.

    Both arrays must be aligned facet-for-facet (see correspondence.py).
    Returns -1 for facets whose vertices match no cyclic rotation of the
    reference (damaged or mismatched facet).
    """
    count = len(reference_vertices)
    rotations = np.full(count, -1, dtype=np.int8)
    for r in range(3):
        rolled = apply_rotations(reference_vertices, np.full(count, r))
        match = np.all(rolled == suspect_vertices, axis=(1, 2))
        rotations[match & (rotations == -1)] = r
    return rotations


def embed(
    vertices: np.ndarray,
    payload_bits: np.ndarray,
    secret_key: bytes,
    mode: str = "packed",
) -> tuple[np.ndarray, np.ndarray]:
    """Embed payload bits into a fresh copy of `vertices` (reference order).

    Returns (new_vertices, rotations).  In 'direct' mode each payload bit
    occupies one facet (trit = bit).  In 'packed' mode bits are block-packed
    to ~1.583 bits/facet.  Facet assignment follows keyed_bit_order.
    """
    trits = _payload_trits(payload_bits, mode)
    count = len(vertices)
    if len(trits) > count:
        raise ValueError(f"payload needs {len(trits)} facets, mesh has {count}")
    order = keyed_bit_order(count, secret_key)
    rotations = np.zeros(count, dtype=np.int8)
    rotations[order[: len(trits)]] = trits
    return apply_rotations(vertices, rotations), rotations


def extract(
    reference_vertices: np.ndarray,
    suspect_vertices: np.ndarray,
    secret_key: bytes,
    n_bits: int,
    mode: str = "packed",
) -> np.ndarray:
    """Read back n_bits payload bits; unreadable positions come back as -1
    in direct mode (packed mode substitutes trit 0 and relies on ECC)."""
    rotations = read_rotations(reference_vertices, suspect_vertices)
    order = keyed_bit_order(len(reference_vertices), secret_key)
    if mode == "direct":
        trits = rotations[order[:n_bits]]
        bits = trits.astype(np.int8)
        bits[(trits < 0) | (trits > 1)] = -1  # erasure / out-of-alphabet
        return bits
    n_trits = n_trits_for_bits(n_bits)
    trits = rotations[order[:n_trits]].astype(np.int64)
    trits[trits < 0] = 0
    return trits_to_bits_packed(trits, n_bits)


def _payload_trits(payload_bits: np.ndarray, mode: str) -> np.ndarray:
    bits = np.asarray(payload_bits, dtype=np.int8)
    if mode == "direct":
        if np.any((bits < 0) | (bits > 1)):
            raise ValueError("direct mode expects bits in {0,1}")
        return bits
    if mode == "packed":
        return bits_to_trits_packed(bits)
    raise ValueError(f"unknown mode {mode!r}")


def bytes_to_bits(data: bytes) -> np.ndarray:
    return np.unpackbits(np.frombuffer(data, dtype=np.uint8)).astype(np.int8)


def bits_to_bytes(bits: np.ndarray) -> bytes:
    bits = np.asarray(bits, dtype=np.uint8)
    return np.packbits(bits).tobytes()
