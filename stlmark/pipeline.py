"""End-to-end pipeline: personalize copies per recipient, trace leaks.

Payload layout, along the keyed pseudorandom facet order:

  positions [0, m)              Tardos codeword bits, 1 bit/facet ('direct'),
                                scored bitwise -- survives collusion.
  positions [m, m + T)          identity record, block-packed trits + RS ECC:
                                magic | recipient_id | Falcon signature over
                                (magic || id || SHA256(codeword))
                                -- exact non-repudiable ID for single leaks,
                                destroyed by collusion (by design; Tardos
                                layer takes over there).
  remaining positions           rotation 0 (untouched).
"""

from __future__ import annotations

import hashlib
import hmac
import struct
from dataclasses import dataclass, field

import numpy as np

from . import ecc, pqc
from .correspondence import MatchResult, align_suspect, carrier_mask
from .embed import (
    bits_to_bytes,
    bits_to_trits_packed,
    bytes_to_bits,
    keyed_bit_order,
    n_trits_for_bits,
    apply_rotations,
    read_rotations,
    trits_to_bits_packed,
)
from .stl_io import Mesh
from .tardos import (
    TardosParams,
    accusation_scores_matrix,
    accusation_threshold,
    generate_bias_vector,
    generate_codeword,
)

MAGIC = b"SM"
ID_STRUCT = struct.Struct("<2sI")  # magic + recipient_id


@dataclass
class RecipientDB:
    """Distributor-side secrets: master key, Tardos state, signing keypair."""

    master_key: bytes
    params: TardosParams
    ecc_redundancy: float = 0.2
    bias_vector: np.ndarray = field(init=False)
    sign_pk: bytes = field(init=False)
    sign_sk: bytes = field(init=False)

    def __post_init__(self):
        self._codeword_cache: dict[int, np.ndarray] = {}
        self._record_cache: dict[int, bytes] = {}
        self.bias_vector = generate_bias_vector(
            self.params.m,
            hmac.new(self.master_key, b"bias", hashlib.sha256).digest(),
            self.params.max_colluders,
        )
        self.sign_pk, self.sign_sk = pqc.generate_keypair()

    def codeword(self, recipient_id: int) -> np.ndarray:
        cached = self._codeword_cache.get(recipient_id)
        if cached is None:
            seed = hmac.new(
                self.master_key, b"codeword|%d" % recipient_id, hashlib.sha256
            ).digest()
            cached = generate_codeword(self.bias_vector, seed)
            self._codeword_cache[recipient_id] = cached
        return cached

    def signed_message(self, recipient_id: int) -> bytes:
        cw_hash = hashlib.sha256(self.codeword(recipient_id).tobytes()).digest()
        return MAGIC + struct.pack("<I", recipient_id) + cw_hash

    def identity_record(self, recipient_id: int) -> bytes:
        # Falcon signing is randomized; cache the record so every call for a
        # recipient yields the same bytes (personalization is deterministic).
        cached = self._record_cache.get(recipient_id)
        if cached is None:
            sig = pqc.sign(self.sign_sk, self.signed_message(recipient_id))
            sig = sig.ljust(pqc.SIGNATURE_SIZE, b"\0")  # fixed size for layout
            cached = ID_STRUCT.pack(MAGIC, recipient_id) + sig
            self._record_cache[recipient_id] = cached
        return cached

    @property
    def identity_record_len(self) -> int:
        return ID_STRUCT.size + pqc.SIGNATURE_SIZE

    @property
    def identity_coded_len(self) -> int:
        return ecc.encoded_length(self.identity_record_len, self.ecc_redundancy)

    @property
    def identity_trits(self) -> int:
        return n_trits_for_bits(self.identity_coded_len * 8)

    def facets_required(self) -> int:
        return self.params.m + self.identity_trits


def carrier_positions(db: RecipientDB, reference_vertices: np.ndarray) -> np.ndarray:
    """Payload facet positions: keyed pseudorandom order, restricted to
    carrier facets (geometry-unique, non-degenerate -- see carrier_mask)."""
    order = keyed_bit_order(len(reference_vertices), db.master_key)
    mask = carrier_mask(reference_vertices)
    return order[mask[order]]


def recipient_rotations(
    db: RecipientDB,
    recipient_id: int,
    reference_vertices: np.ndarray,
    positions: np.ndarray | None = None,
) -> np.ndarray:
    """The full per-facet rotation vector this recipient's copy carries.

    `positions` may be passed to reuse a precomputed carrier_positions()
    result (it is derived deterministically from db + reference otherwise).
    """
    if positions is None:
        positions = carrier_positions(db, reference_vertices)
    if len(positions) < db.facets_required():
        raise ValueError(
            f"mesh has {len(positions)} carrier facets; scheme needs "
            f"{db.facets_required()} (Tardos m={db.params.m} + identity "
            f"{db.identity_trits} trits)"
        )
    rotations = np.zeros(len(reference_vertices), dtype=np.int8)
    rotations[positions[: db.params.m]] = db.codeword(recipient_id)
    coded = ecc.encode(db.identity_record(recipient_id), db.ecc_redundancy)
    id_trits = bits_to_trits_packed(bytes_to_bits(coded))
    rotations[positions[db.params.m : db.params.m + len(id_trits)]] = id_trits
    return rotations


def personalize(reference: Mesh, recipient_id: int, db: RecipientDB) -> Mesh:
    """Produce recipient i's watermarked STL (geometry bit-identical)."""
    rotations = recipient_rotations(db, recipient_id, reference.vertices)
    out = reference.copy()
    out.vertices = apply_rotations(reference.vertices, rotations)
    return out


@dataclass
class TraceResult:
    exact_id: int | None  # from identity record, None if unrecoverable
    signature_valid: bool
    accused: list[int]  # Tardos accusations above threshold
    scores: dict[int, float]
    threshold: float
    readable_tardos_bits: int
    ecc_corrections: int | None  # None if RS decode failed outright
    match: MatchResult | None


def rotations_from_suspect(
    reference: Mesh, suspect: Mesh, assume_aligned: bool = False
) -> tuple[np.ndarray, MatchResult | None]:
    if assume_aligned and suspect.facet_count == reference.facet_count:
        return read_rotations(reference.vertices, suspect.vertices), None
    aligned, match = align_suspect(reference.vertices, suspect.vertices)
    return read_rotations(reference.vertices, aligned), match


def trace_rotations(
    rotations: np.ndarray,
    db: RecipientDB,
    recipient_ids: list[int],
    positions: np.ndarray,
    match: MatchResult | None = None,
) -> TraceResult:
    """Core tracer, operating on a recovered per-facet rotation vector.

    `positions` must be the carrier_positions() of the reference mesh the
    rotations were read against (trace() handles this)."""
    m = db.params.m

    # --- identity layer -------------------------------------------------
    exact_id, sig_ok, corrections = None, False, None
    id_trits = rotations[positions[m : m + db.identity_trits]].astype(np.int64)
    id_trits[id_trits < 0] = 0  # unreadable facet -> arbitrary trit, RS fixes
    coded = bits_to_bytes(
        trits_to_bits_packed(id_trits, db.identity_coded_len * 8)
    )
    try:
        record, corrections = ecc.decode(coded, db.ecc_redundancy)
        magic, rid = ID_STRUCT.unpack(record[: ID_STRUCT.size])
        if magic == MAGIC:
            sig = record[ID_STRUCT.size :].rstrip(b"\0")
            for candidate in (sig, record[ID_STRUCT.size :]):
                if pqc.verify(db.sign_pk, db.signed_message(rid), candidate):
                    exact_id, sig_ok = rid, True
                    break
    except (ecc.EccError, struct.error):
        pass

    # --- Tardos layer ----------------------------------------------------
    tardos = rotations[positions[:m]].astype(np.int8)
    tardos[(tardos < 0) | (tardos > 1)] = -1  # erasures score zero
    readable = int((tardos >= 0).sum())
    codewords = np.stack([db.codeword(r) for r in recipient_ids])
    score_vec = accusation_scores_matrix(tardos, codewords, db.bias_vector)
    threshold = accusation_threshold(
        readable, db.params.n_recipients, db.params.false_accusation_eps
    )
    scores = dict(zip(recipient_ids, score_vec.tolist()))
    accused = [r for r, s in scores.items() if s > threshold]

    return TraceResult(
        exact_id=exact_id,
        signature_valid=sig_ok,
        accused=accused,
        scores=scores,
        threshold=threshold,
        readable_tardos_bits=readable,
        ecc_corrections=corrections,
        match=match,
    )


def trace(
    suspect: Mesh,
    reference: Mesh,
    db: RecipientDB,
    recipient_ids: list[int],
    assume_aligned: bool = False,
) -> TraceResult:
    rotations, match = rotations_from_suspect(reference, suspect, assume_aligned)
    positions = carrier_positions(db, reference.vertices)
    return trace_rotations(rotations, db, recipient_ids, positions, match)
