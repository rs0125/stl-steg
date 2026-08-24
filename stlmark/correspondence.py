"""Facet correspondence between a reference mesh and a suspect mesh.

A leaked STL that has been through repair/processing tools generally does not
preserve file-level facet order, so extraction first re-aligns the suspect's
facets to the reference.  Each facet gets a geometric signature that is
invariant to both facet order and cyclic vertex rotation (the watermark!):
the three vertex coordinate triples rounded to a tolerance and sorted
lexicographically.  Signatures hash into a table; duplicate geometry is
handled by consuming matches (each reference facet is claimed once).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np


@dataclass
class MatchResult:
    # aligned[i] = suspect facet index matched to reference facet i, or -1
    aligned: np.ndarray
    matched: int
    unmatched_reference: int
    unmatched_suspect: int
    ambiguous_groups: int  # signature buckets holding >1 reference facet


def _signatures(vertices: np.ndarray, decimals: int) -> list[bytes]:
    rounded = np.round(vertices.astype(np.float64), decimals=decimals)
    rounded += 0.0  # normalize -0.0 to +0.0 so hashes agree
    count = len(rounded)
    # Sort the 3 vertex rows lexicographically -> rotation-invariant.
    flat = rounded.reshape(count, 3, 3)
    sigs = []
    for i in range(count):
        rows = sorted(map(tuple, flat[i]))
        sigs.append(repr(rows).encode())
    return sigs


def carrier_mask(vertices: np.ndarray, decimals: int = 5) -> np.ndarray:
    """Facets that can safely carry payload.

    Excluded: (a) facets whose geometric signature is not unique in the mesh
    (a processing tool may swap two identical facets, and the matcher cannot
    tell them apart, so their rotations could be read crosswise), and
    (b) fully-degenerate facets (all three vertices identical) whose rotation
    is unreadable.  Both the embedder and the tracer derive this mask from the
    shared reference mesh, so they always agree on carrier positions.
    """
    sigs = _signatures(vertices, decimals)
    counts = Counter(sigs)
    mask = np.fromiter(
        (counts[s] == 1 for s in sigs), dtype=bool, count=len(sigs)
    )
    all_equal = np.all(vertices[:, 0] == vertices[:, 1], axis=1) & np.all(
        vertices[:, 1] == vertices[:, 2], axis=1
    )
    return mask & ~all_equal


def match_facets(
    reference_vertices: np.ndarray,
    suspect_vertices: np.ndarray,
    decimals: int = 5,
) -> MatchResult:
    """Match suspect facets to reference facets by geometric signature."""
    ref_sigs = _signatures(reference_vertices, decimals)
    sus_sigs = _signatures(suspect_vertices, decimals)

    table: dict[bytes, list[int]] = defaultdict(list)
    for idx, sig in enumerate(ref_sigs):
        table[sig].append(idx)
    ambiguous = sum(1 for v in table.values() if len(v) > 1)

    aligned = np.full(len(reference_vertices), -1, dtype=np.int64)
    unmatched_suspect = 0
    for s_idx, sig in enumerate(sus_sigs):
        bucket = table.get(sig)
        if bucket:
            aligned[bucket.pop()] = s_idx
        else:
            unmatched_suspect += 1
    matched = int((aligned >= 0).sum())
    return MatchResult(
        aligned=aligned,
        matched=matched,
        unmatched_reference=len(reference_vertices) - matched,
        unmatched_suspect=unmatched_suspect,
        ambiguous_groups=ambiguous,
    )


def align_suspect(
    reference_vertices: np.ndarray,
    suspect_vertices: np.ndarray,
    decimals: int = 5,
) -> tuple[np.ndarray, MatchResult]:
    """Return suspect vertices reordered to reference facet indexing.

    Reference facets with no suspect match are filled with NaN, which
    read_rotations() then reports as rotation -1 (erasure).
    """
    result = match_facets(reference_vertices, suspect_vertices, decimals)
    out = np.full_like(reference_vertices, np.nan)
    have = result.aligned >= 0
    out[have] = suspect_vertices[result.aligned[have]]
    return out, result
