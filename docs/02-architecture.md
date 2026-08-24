# 02. Architecture

How the pieces fit together, what goes where inside a mesh, and which module is
responsible for what.

## 2.1 Design principle

Three requirements pull in different directions: survive collusion, survive
forgery attempts, and change nothing about the geometry. Rather than trying to
find one embedding trick that satisfies all three, the design assigns each
requirement to a separate component and lets each be simple.

| Requirement | Component | Why it is the right tool |
|---|---|---|
| Survive collusion | Tardos fingerprint code | Provable bound on false accusation against any marking-assumption-compliant coalition |
| Survive forgery and repudiation | Falcon-512 signature | Publicly verifiable, unforgeable, no known quantum attack |
| Change no geometry | Cyclic vertex rotation channel | Reorders vertex references only; no coordinate is ever written |

The components are largely independent. You could swap Falcon for another
signature scheme by editing one module, or replace the Tardos code with a
different fingerprint code, without touching the channel. The one real coupling
is capacity: the channel's low bit rate is what makes the signature's size a
design constraint rather than an afterthought.

## 2.2 The two payload layers

The scheme writes two separate things into every copy, with deliberately
complementary failure modes.

**The Tardos layer** occupies the first *m* payload positions, one codeword bit
per facet. It is statistical: no individual bit matters, and the accusation comes
from a sum over all of them. It degrades smoothly. Corrupt 30% of it and the
score drops but still clears the threshold. This is the layer that survives
collusion, because that is exactly what Tardos codes are built for.

**The identity layer** occupies the next block of positions and holds an exact
byte string: a magic marker, the recipient ID, and a Falcon-512 signature over
those plus a hash of the recipient's codeword, all wrapped in Reed-Solomon
parity. It is exact: either it decodes and the signature verifies, in which case
you have a named recipient and cryptographic proof, or it does not and you get
nothing from it. It fails hard, and it fails at low corruption levels, and
collusion destroys it completely.

That is not a flaw, it is the point. The identity layer handles the common,
easy case (one recipient leaked their file more or less intact) and gives the
strongest possible answer there. The Tardos layer handles the hard cases
(collusion, heavy processing damage) and gives a weaker but far more durable
answer. Tracing always runs both and reports both.

A useful consequence: losing the embedded signature does not lose
non-repudiation. The tracer still identifies the recipient via Tardos scores, and
the distributor can then reproduce the signature binding that recipient's
identity to their codeword from its own records. The embedded copy is a
convenience that makes offline verification possible, not the sole source of
proof.

## 2.3 Payload layout

Payload positions are not facet indices in file order. They are drawn from
`carrier_positions()`, which is a keyed pseudorandom permutation of the facet
indices filtered down to facets that are safe to write to. Along that ordering:

```
carrier position   0 .. m-1              Tardos codeword, 1 bit per facet
carrier position   m .. m+T-1            identity record, packed 19 bits -> 12 trits
carrier position   m+T .. end            untouched, rotation 0
```

where *m* is the Tardos code length in bits and *T* is the trit count of the
Reed-Solomon-coded identity record.

Two things about this layout matter.

**The Tardos segment uses one bit per facet, not the full 1.585.** That looks
wasteful, but the Tardos score has to be computed per position, with each
position's bit weighted by that position's secret bias. Packing bits densely
across facets would mean a single damaged facet corrupts a whole block of
codeword bits, which breaks the independence the scoring relies on. Writing one
bit per facet keeps damage local: one damaged facet is exactly one erased
codeword bit. The wasted capacity buys clean statistical behaviour.

**The identity segment uses dense packing.** Here the payload is an exact byte
string and Reed-Solomon is already handling errors, so density is worth having.
Blocks of 19 bits are written as 12 trits, since 2^19 = 524,288 fits inside
3^12 = 531,441. That achieves 1.583 bits per facet, which is 99.9% of the
theoretical 1.585, while keeping one damaged facet's effect confined to a single
19-bit block.

The keyed permutation is what makes the layout secret. Without the master key,
an attacker cannot tell which facets carry the Tardos segment, which carry the
signature, and which are untouched, so there is no localised region to excise.

## 2.4 End-to-end flow

### Distribution

```
reference.stl
     |
     v
read_stl()  ---------------------> Mesh (facet order and vertex order preserved)
     |
     v
carrier_positions(db, vertices)
     |   keyed permutation, filtered to geometry-unique non-degenerate facets
     v
for each recipient i:
     |
     +-- db.codeword(i)              m Tardos bits from the secret bias vector
     |
     +-- db.identity_record(i)       magic | id | Falcon-Sign(sk, magic|id|H(codeword))
     |        |
     |        v
     |   ecc.encode()                + 20% Reed-Solomon parity
     |        |
     |        v
     |   bits_to_trits_packed()      19 bits -> 12 trits
     |
     v
rotation vector, length F            0, 1 or 2 per facet
     |
     v
apply_rotations()                    pure reindexing of vertex rows
     |
     v
write_stl()  --------------------> part_i.stl, same byte length, same geometry
```

### Tracing

```
suspect.stl                          reference.stl
     |                                    |
     v                                    v
read_stl()                            read_stl()
     |                                    |
     +--------------> align_suspect() <---+
                           |   geometric signature matching, order-invariant
                           v
                    read_rotations()      recover 0/1/2 per facet, -1 if unreadable
                           |
                           v
                    carrier_positions()   same keyed order as at embed time
                           |
              +------------+------------+
              v                         v
      identity segment            Tardos segment
              |                         |
      trits_to_bits_packed()      per-recipient symmetric scores
              |                         |
      ecc.decode()                accusation_threshold()
              |                         |
      pqc.verify()                accused = scores above threshold
              |                         |
              +------------+------------+
                           v
                      TraceResult
```

## 2.5 Module map

| Module | Responsibility | Depends on |
|---|---|---|
| `stl_io.py` | Lossless binary STL read and write. Preserves the 80-byte header, facet order, per-facet vertex order, and attribute bytes exactly. Also reads ASCII STL for convenience. | numpy |
| `embed.py` | The channel itself: capacity arithmetic, the keyed facet permutation, bit-to-trit packing, applying and reading rotations. | numpy |
| `tardos.py` | Bias vector generation, codeword generation, the symmetric accusation score, the Gaussian threshold, and code length from (n, c, epsilon). | numpy |
| `pqc.py` | Signature keygen, sign, verify. Falcon-512 via pqcrypto, with liboqs and Ed25519 fallbacks, reporting which backend loaded. | pqcrypto or oqs or cryptography |
| `ecc.py` | Reed-Solomon encode and decode parameterised by a redundancy rate. | reedsolo |
| `correspondence.py` | Matching suspect facets to reference facets by rotation-invariant geometric signature. Also computes the carrier mask. | numpy |
| `pipeline.py` | Distributor state (`RecipientDB`), payload layout, `personalize()`, `trace()`. | all of the above |

`stl_io.py`, `embed.py` and `tardos.py` have no dependency on each other and can
be tested in isolation. `pipeline.py` is the only place that knows the payload
layout.

Note that `trimesh` appears nowhere in this table. It is used only by
`experiments/gen_meshes.py` to synthesise test meshes. It cannot be used for the
watermarking path at all, because it may re-sort vertices or recompute normals
on load, which would silently destroy the channel. That is precisely why
`stl_io.py` exists rather than the project using an off-the-shelf STL reader.

## 2.6 What the distributor has to keep

Tracing is not possible from the leaked file alone. The distributor must retain:

- **The master key.** A single secret from which the bias vector seed, the
  per-recipient codeword seeds, and the facet permutation are all derived by
  HMAC-SHA256 with distinct labels. Without it, payload positions are unknown.
- **The signing keypair.** The public key is needed to verify embedded
  signatures; the secret key to issue new copies.
- **The reference mesh.** Every rotation is read *relative to* the reference, so
  without the original file there is no way to tell rotation 0 from rotation 1.
- **The recipient list.** Which IDs were issued, so scores can be computed
  against the right set of codewords.

In the prototype, `RecipientDB` holds all of this in memory and regenerates the
derived values deterministically from the master key on construction. One thing
is *not* deterministic and is cached rather than derived: Falcon signing is
randomised, so signing the same message twice yields two different valid
signatures. `identity_record()` caches per recipient so that re-personalising a
recipient produces byte-identical output. A production version would persist the
records rather than keeping them in process memory.
