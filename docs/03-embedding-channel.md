# 03. The embedding channel

Implemented in `stlmark/embed.py`, with carrier selection in
`stlmark/correspondence.py`.

## 3.1 Cyclic vertex rotation

Each binary STL facet stores three vertices as nine consecutive float32 values,
in an order the file itself defines. Call them V0, V1, V2.

Three orderings describe the identical triangle traversed in the identical
direction:

```
rotation 0:   V0  V1  V2
rotation 1:   V1  V2  V0
rotation 2:   V2  V0  V1
```

By the right-hand rule, all three produce the same outward normal, so a slicer,
a mesh viewer, a printer and a dimensional inspection all see exactly the same
solid. The choice among them is free, and therefore usable as a payload symbol
with three states.

The reversed orderings, `(V0,V2,V1)` and friends, are *not* usable. They contain
the same three points but traverse them the other way, which reverses the winding
and flips which side of the surface is outside. A slicer would treat that facet
as facing inward, and mesh repair tools would either flip it back or report the
mesh as non-manifold. So the usable alphabet is three symbols, not six.

The implementation is a pure index operation:

```python
def apply_rotations(vertices, rotations):
    count = len(vertices)
    idx = (np.arange(3)[None, :] + rotations[:, None]) % 3
    return vertices[np.arange(count)[:, None], idx]
```

No arithmetic touches any coordinate. The float32 bit patterns in the output are
a permutation of those in the input, which is why the distortion is not merely
small but exactly zero. That claim is verified empirically by comparing raw
uint32 views of the coordinate arrays; see [09-results.md](09-results.md) section
on geometric invariance.

The normal vector and the 2-byte attribute field are copied unchanged. File
length is unchanged, since it is always `84 + 50 * F`.

## 3.2 Reading rotations back

Reading requires the reference mesh. Rotation is a relative quantity: a facet
storing `(A,B,C)` tells you nothing on its own, only `(A,B,C)` compared against
what the original stored.

```python
def read_rotations(reference_vertices, suspect_vertices):
    rotations = np.full(count, -1, dtype=np.int8)
    for r in range(3):
        rolled = apply_rotations(reference_vertices, np.full(count, r))
        match = np.all(rolled == suspect_vertices, axis=(1, 2))
        rotations[match & (rotations == -1)] = r
    return rotations
```

Three candidate rotations are applied to the reference and compared against the
suspect. A facet that matches none of them gets `-1`, meaning unreadable. That
happens when the facet's coordinates were altered, when it has no counterpart in
the reference at all, or when correspondence failed to match it and the row was
filled with NaN.

The comparison is exact float equality, deliberately. Any tolerance would risk
matching the wrong rotation on near-degenerate facets. The consequence is that
coordinate requantisation, for instance a repair tool rounding to four decimals,
breaks reading entirely. This is a real limitation, discussed in
[10-threat-model.md](10-threat-model.md).

## 3.3 Capacity

Three states per facet is log2(3) = 1.5849625 bits.

```python
def capacity_bits(facet_count):
    return math.floor(facet_count * LOG2_3)
```

For context, at 1.585 bits per facet:

| Facets | Raw capacity |
|---|---|
| 1,000 | 1,584 bits (198 bytes) |
| 10,000 | 15,849 bits (1.9 KB) |
| 50,000 | 79,248 bits (9.7 KB) |
| 500,000 | 792,481 bits (96.8 KB) |

That is a low bit rate compared to what a geometry-modifying watermark could
achieve, and it is the fundamental cost of insisting on zero distortion. It is
also why signature size, which would be a rounding error in most systems, becomes
the dominant term in the facet budget here.

## 3.4 Bit-to-trit packing

Payload is bits; the channel is trits. Two modes handle the two payload layers.

**Direct mode** writes one bit per facet, using only rotations 0 and 1 and never
2. It wastes 37% of the channel. It is used for the Tardos codeword, and the
waste is deliberate: the Tardos score treats each position independently, with
that position's secret bias, so one facet must correspond to exactly one codeword
bit. If bits were packed across facets, one damaged facet would corrupt a whole
group of codeword bits in a correlated way, which is worse for the statistics
than losing a single bit. Direct mode also means a damaged facet produces a clean
erasure (`-1`) rather than a possibly-wrong bit, and erasures cost zero score
rather than negative score.

**Packed mode** encodes groups of 19 bits as 12 trits. The bound is
`2^19 = 524,288 <= 3^12 = 531,441`, so every 19-bit value has a distinct 12-trit
representation. Effective rate is 19/12 = 1.5833 bits per facet, which is 99.9%
of channel capacity.

```python
PACK_BITS = 19
PACK_TRITS = 12
```

Why 19 and 12 rather than a larger block that would squeeze out the last 0.1%?
Because block size sets the blast radius of a single damaged facet. In a 19-bit
block, one wrong trit can change the decoded value arbitrarily, corrupting up to
19 bits, which is 2 or 3 Reed-Solomon symbols. A larger block would spread that
damage further with almost no capacity gain. 19/12 sits at a good point: near
capacity, and small enough that the Reed-Solomon layer can absorb a handful of
damaged facets.

This packing is also the reason the identity layer's corruption tolerance is as
low as it is. Corrupting 1% of facets sounds mild, but at 12 trits per block it
means roughly 12% of blocks contain a damaged facet, each of which burns 2 to 3
parity symbols. The parity budget is exhausted quickly. The numbers are in
[09-results.md](09-results.md).

## 3.5 Keyed spreading

Payload does not go into facets 0, 1, 2, ... in file order. That would put the
whole fingerprint in a contiguous prefix, which an attacker could locate by
diffing two copies and then damage selectively. Instead, facet assignment follows
a pseudorandom permutation derived from the master key:

```python
def keyed_bit_order(facet_count, secret_key):
    digest = hmac.new(secret_key, b"stlmark/facet-order", hashlib.sha256).digest()
    rng = np.random.default_rng(np.frombuffer(digest, dtype=np.uint64))
    return rng.permutation(facet_count)
```

The label `b"stlmark/facet-order"` domain-separates this from the other values
derived from the same master key (bias vector seed, per-recipient codeword
seeds), so no two derived secrets are related.

The effect is that payload positions are spread uniformly across the mesh, and
which facet holds which part of the payload is unknown without the key. An
attacker who diffs two copies learns which facets differ, but cannot tell whether
a given differing facet holds a Tardos bit or a signature bit, and cannot tell
which of the untouched facets are payload positions that happened to agree.

One caveat worth being honest about: this permutation is generated by numpy's
default RNG seeded from an HMAC digest. It is fine for a prototype and gives the
intended spreading and reproducibility, but it is not a cryptographically
analysed pseudorandom permutation. A production version should use a proper
keyed PRP construction.

## 3.6 Carrier facets

Not every facet is safe to write to. `carrier_mask()` in
`correspondence.py` excludes two categories.

**Facets whose geometry is duplicated elsewhere in the mesh.** Correspondence
matching identifies facets by their geometry. If two facets in the mesh have
identical geometry, the matcher cannot tell them apart, so a processing tool that
swaps their positions in the file would cause their rotations to be read
crosswise. Both members of every duplicate group are excluded.

**Fully degenerate facets**, where all three vertices are the same point. Their
three cyclic rotations are indistinguishable, so they carry no readable symbol at
all.

```python
def carrier_mask(vertices, decimals=5):
    sigs = _signatures(vertices, decimals)
    counts = Counter(sigs)
    mask = np.fromiter((counts[s] == 1 for s in sigs), dtype=bool, count=len(sigs))
    all_equal = (np.all(vertices[:, 0] == vertices[:, 1], axis=1)
                 & np.all(vertices[:, 1] == vertices[:, 2], axis=1))
    return mask & ~all_equal
```

The key property is that both the embedder and the tracer compute this mask from
the same reference mesh, deterministically, so they always agree on the carrier
set without any of it being transmitted. `carrier_positions()` composes the two:
take the keyed permutation, then keep only positions that pass the mask.

```python
def carrier_positions(db, reference_vertices):
    order = keyed_bit_order(len(reference_vertices), db.master_key)
    mask = carrier_mask(reference_vertices)
    return order[mask[order]]
```

This is a structural fix rather than a mitigation. The alternative would have
been to write to duplicate facets anyway and hope Reed-Solomon absorbs the
occasional crosswise read, which wastes parity budget on a problem that can be
eliminated outright. Experiment 4b confirms it works: a reference mesh
deliberately polluted with 50 duplicated and 20 degenerate facets excludes
exactly 120 facets (both members of each duplicate pair, plus the degenerates)
and still traces exactly.

## 3.7 Capacity budget in practice

Putting it together, the facets a deployment needs:

```
facets_required = m + T
```

where *m* is the Tardos code length in bits (one facet each) and *T* is the trit
count for the Reed-Solomon-coded identity record. At 50 recipients and epsilon of
1e-3, with a 666-byte Falcon signature and 20% parity:

| Collusion bound c | Tardos bits m | Identity trits T | Facets required |
|---|---|---|---|
| 2 | 428 | 4,416 | 4,844 |
| 4 | 1,709 | 4,416 | 6,125 |
| 8 | 6,835 | 4,416 | 11,251 |

Note that at low collusion bounds the identity record dominates completely: at
c=2 the signature accounts for 91% of the budget. Only past c=6 or so does the
Tardos code become the larger term. That is worth knowing, because it means the
cheapest way to shrink the minimum mesh size is to drop the embedded signature
and keep it in a distributor-side database instead, not to reduce the collusion
bound.

The requirement is against *carrier* facet count, not total facet count. On a
clean mesh those are the same; on a mesh with many duplicate facets, the usable
count is lower and `recipient_rotations()` raises a `ValueError` naming both
numbers.
