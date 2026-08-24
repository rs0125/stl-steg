# 06. Facet correspondence

Implemented in `stlmark/correspondence.py`.

## 6.1 The problem

Reading a rotation requires comparing a facet against what the reference mesh
stored for *that same facet*. So extraction needs to know, for each facet in the
suspect file, which reference facet it corresponds to.

In a perfect world that would be trivial: facet *i* in the suspect is facet *i* in
the reference. But STL has no facet identifiers, no topology, and no requirement
that facet order be preserved. A file that has been through a mesh repair tool, a
slicer round-trip, a format conversion, or a re-export from CAD may well have its
facets in a completely different order. The geometry is unchanged, the printed
part is identical, and yet naive index-based reading returns noise.

So correspondence has to be re-established from the geometry itself.

## 6.2 Geometric signatures

Each facet is reduced to a signature that identifies it by shape and position,
and that signature must be invariant to the two things that can legitimately
change: facet order in the file, and the facet's own cyclic vertex rotation.

```python
def _signatures(vertices, decimals):
    rounded = np.round(vertices.astype(np.float64), decimals=decimals)
    rounded += 0.0                       # normalise -0.0 to +0.0
    sigs = []
    for i in range(len(rounded)):
        rows = sorted(map(tuple, rounded[i]))
        sigs.append(repr(rows).encode())
    return sigs
```

Two details carry weight.

**Sorting the three vertex rows lexicographically** is what makes the signature
rotation-invariant. All three cyclic rotations of a facet contain the same three
coordinate triples, so sorting them produces the same result regardless of which
rotation is currently stored. This has to be true, or the signature would leak the
watermark symbol and matching would fail on exactly the facets carrying payload.

**Normalising negative zero.** IEEE 754 has distinct bit patterns for `+0.0` and
`-0.0`, which compare equal numerically but produce different string
representations, and therefore different signatures. Adding `0.0` collapses
`-0.0` to `+0.0`. This is the kind of detail that produces a confusing partial
failure if missed, since it would only affect facets touching a coordinate axis.

Rounding to 5 decimals before hashing gives a small tolerance against
insignificant float noise. Note this only helps signature *matching*. The rotation
read itself in `read_rotations()` is exact float comparison, so a tool that
genuinely requantises coordinates would produce facets that match by signature but
then fail to yield a rotation. The tolerance handles reordering, not
requantisation.

## 6.3 Matching

Reference signatures go into a hash table mapping signature to a list of
reference facet indices. Each suspect facet looks up its signature and claims one
entry:

```python
for s_idx, sig in enumerate(sus_sigs):
    bucket = table.get(sig)
    if bucket:
        aligned[bucket.pop()] = s_idx
    else:
        unmatched_suspect += 1
```

The `pop()` consumes the match, so each reference facet is claimed at most once
and duplicate-geometry facets get paired up arbitrarily rather than all mapping to
the same target.

`align_suspect()` then produces a suspect vertex array reindexed to reference
facet order, filling unmatched reference facets with NaN. Since NaN never compares
equal to anything, `read_rotations()` naturally reports those positions as `-1`,
which the Tardos scoring treats as erasures. Missing facets degrade the score
rather than corrupting it.

`MatchResult` reports the diagnostics worth looking at:

| Field | Meaning |
|---|---|
| `matched` | Reference facets that found a suspect counterpart |
| `unmatched_reference` | Reference facets with no counterpart, so erasures |
| `unmatched_suspect` | Suspect facets not in the reference, so added geometry |
| `ambiguous_groups` | Signature buckets holding more than one reference facet |

On the meshes tested, matching recovered 100% of facets with zero ambiguous
buckets, and a randomly permuted facet order produced results identical to the
unpermuted case, including identical Tardos scores.

## 6.4 The duplicate facet hazard

`ambiguous_groups` counts a genuine correctness problem, not just a curiosity.

If two facets in the mesh have identical geometry, their signatures are identical.
The matcher cannot tell which suspect facet corresponds to which reference facet,
so it pairs them in whatever order it encounters them. If a processing tool
swapped their file positions, the pairing is wrong, and the two facets' rotations
are read crosswise. Each contributes a wrong symbol rather than an erasure, which
is worse: wrong symbols cost negative Tardos score and burn Reed-Solomon parity,
while erasures cost nothing.

Duplicate facets are not exotic. They appear from boolean operations that leave
coincident faces, from mirrored or arrayed features, from stitched shells, and from
tools that duplicate geometry rather than sharing it.

Fully degenerate facets, where all three vertices are the same point, have a
related problem: their three rotations are literally the same nine floats, so they
carry no readable symbol at all. Some repair tools emit these.

## 6.5 Carrier filtering as the fix

The chosen fix is structural: never write payload to a facet that could be read
ambiguously.

```python
def carrier_mask(vertices, decimals=5):
    sigs = _signatures(vertices, decimals)
    counts = Counter(sigs)
    mask = np.fromiter((counts[s] == 1 for s in sigs), dtype=bool, count=len(sigs))
    all_equal = (np.all(vertices[:, 0] == vertices[:, 1], axis=1)
                 & np.all(vertices[:, 1] == vertices[:, 2], axis=1))
    return mask & ~all_equal
```

Excluded: any facet whose signature appears more than once (all members of the
group, not just the extras), and any fully degenerate facet.

The property that makes this work without any extra bookkeeping is that both the
embedder and the tracer compute the mask from the same reference mesh, by the same
deterministic procedure. They agree on the carrier set without communicating it,
so nothing about it needs to be stored alongside the master key.

The alternative approach would have been to write to duplicate facets anyway and
rely on Reed-Solomon to absorb the occasional crosswise read. That spends parity
budget on a problem that can be eliminated outright, and it does nothing for the
Tardos layer, which has no error correction. Filtering is strictly better.

The cost is capacity. Excluding facets reduces the carrier count below the total
facet count, so a mesh with heavy duplication may fail the capacity check even
though its raw facet count looks sufficient. `recipient_rotations()` raises a
`ValueError` naming both numbers when that happens:

```
mesh has 8214 carrier facets; scheme needs 11251
(Tardos m=6835 + identity 4416 trits)
```

Experiment 4b verifies the fix on a deliberately polluted mesh: an icosphere with
50 facets duplicated and 20 replaced by degenerate facets, watermarked and then
facet-shuffled, still traces to the exact recipient with a valid signature, a
singleton accusation, and zero Reed-Solomon corrections. Exactly 120 facets were
excluded from carrying payload: both members of each of the 50 duplicate pairs,
plus the 20 degenerate facets.

## 6.6 Complexity and limits

Matching is O(F) hash operations, but the signature construction has a Python loop
over facets with a per-facet sort and `repr()`, which dominates. Measured trace
times, including reading the STL, signature construction for both meshes,
matching, extraction, Reed-Solomon decoding, Falcon verification, and scoring 50
recipients: about 0.5 seconds for 13,904 facets and about 0.7 seconds for 20,480.
Fine at prototype scale. A million-facet mesh would want the signature
construction vectorised.

Two limits are worth stating plainly.

**Requantisation is not handled.** Signatures tolerate rounding at the fifth
decimal, but `read_rotations()` uses exact float comparison. A tool that rewrites
coordinates at reduced precision produces facets that match by signature and then
yield no rotation, turning the whole payload into erasures. Making the rotation
read tolerance-based is possible but risks mismatching on nearly-degenerate
facets, where two vertices are close enough that the wrong rotation matches
within tolerance.

**Highly symmetric meshes lose capacity.** A part with many identical repeated
features may have a large fraction of its facets in duplicate-geometry groups. The
scheme stays correct, since those facets are excluded, but the usable capacity
falls and the minimum mesh size effectively rises. Since signatures include
absolute coordinates, a repeated feature at a different position produces a
different signature, so only genuinely coincident geometry is affected. Still,
this has not been stress-tested on real symmetric parts, and it is on the open
list in [10-threat-model.md](10-threat-model.md).
