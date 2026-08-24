# 07. API reference

Public surface of the `stlmark` package. Types are as annotated in the source.

## 7.1 Typical use

Most callers need four things: `read_stl`, `RecipientDB`, `personalize`, `trace`.

```python
from stlmark import stl_io
from stlmark.pipeline import RecipientDB, personalize, trace
from stlmark.tardos import TardosParams

reference = stl_io.read_stl("part.stl")

db = RecipientDB(
    master_key=b"32 bytes of distributor secret..",
    params=TardosParams(n_recipients=50, max_colluders=8,
                        false_accusation_eps=1e-3),
    ecc_redundancy=0.2,
)

print(f"needs {db.facets_required()} facets, mesh has {reference.facet_count}")

for rid in range(50):
    stl_io.write_stl(personalize(reference, rid, db), f"out/part_{rid}.stl")

suspect = stl_io.read_stl("leaked.stl")
result = trace(suspect, reference, db, recipient_ids=list(range(50)))

if result.exact_id is not None and result.signature_valid:
    print(f"exact match: recipient {result.exact_id}, signature verified")
elif result.accused:
    print(f"statistical accusation: {result.accused}")
    print(f"scores above threshold {result.threshold:.0f}: "
          f"{ {r: round(result.scores[r]) for r in result.accused} }")
else:
    print("no accusation")
```

## 7.2 `stlmark.stl_io`

Lossless binary STL handling. Preserves the 80-byte header, facet order,
per-facet vertex order, and the 2-byte attribute field exactly. This module exists
because general-purpose mesh libraries may re-sort vertices or recompute normals
on load, which would destroy the channel silently.

### `Mesh`

```python
@dataclass
class Mesh:
    header: bytes            # exactly 80 bytes
    normals: np.ndarray      # (F, 3) float32
    vertices: np.ndarray     # (F, 3, 3) float32, rows are V0, V1, V2 in file order
    attributes: np.ndarray   # (F,) uint16
```

| Member | Description |
|---|---|
| `facet_count` | Property, number of facets |
| `facet(i)` | A `Facet` struct view of facet *i*, for readability rather than speed |
| `copy()` | Deep copy; the header is immutable bytes and is shared |

Storage is three parallel arrays rather than an array of structs, because the
experiments need vectorised access.

### `read_stl(path) -> Mesh`

Reads binary or ASCII STL, detected automatically. Detection prefers binary when
the file length equals `84 + 50 * F` for the declared facet count, which is
reliable even when a binary header happens to begin with the word `solid`. ASCII
reading exists for loading test data; the header is replaced and attributes are
zeroed, so ASCII input is not round-trip lossless.

### `write_stl(mesh, path) -> None`

Always writes binary. Output length is exactly `84 + 50 * F`.

## 7.3 `stlmark.embed`

The channel primitives. Usable independently of the fingerprinting layers if you
just want a distortion-free STL data channel.

| Function | Description |
|---|---|
| `capacity_bits(facet_count)` | Theoretical capacity, `floor(F * log2(3))` |
| `packed_capacity_bits(facet_count)` | Capacity under 19-bit/12-trit packing, `(F // 12) * 19` |
| `keyed_bit_order(facet_count, secret_key)` | Pseudorandom permutation of facet indices from the key |
| `apply_rotations(vertices, rotations)` | Cyclically rotate each facet's vertex rows. Pure reindexing |
| `read_rotations(reference_vertices, suspect_vertices)` | Recover 0/1/2 per facet, `-1` where no rotation matches. Arrays must be facet-aligned |
| `embed(vertices, payload_bits, secret_key, mode="packed")` | Returns `(new_vertices, rotations)` |
| `extract(reference_vertices, suspect_vertices, secret_key, n_bits, mode="packed")` | Returns payload bits |
| `bits_to_trits_packed(bits)` | 19 bits to 12 trits, zero-padded to a block boundary |
| `trits_to_bits_packed(trits, n_bits)` | Inverse, truncated to `n_bits` |
| `n_trits_for_bits(n_bits)` | Trits needed for `n_bits` under packing |
| `bytes_to_bits(data)` / `bits_to_bytes(bits)` | Byte and bit array conversion |

`mode` is `"packed"` (19 bits per 12 facets) or `"direct"` (1 bit per facet). See
[03-embedding-channel.md](03-embedding-channel.md) for why both exist.

Standalone channel example:

```python
from stlmark import stl_io, embed

mesh = stl_io.read_stl("part.stl")
print(f"{embed.capacity_bits(mesh.facet_count)} bits available")

payload = embed.bytes_to_bits(b"arbitrary payload bytes")
new_vertices, _ = embed.embed(mesh.vertices, payload, b"key", mode="packed")

out = mesh.copy()
out.vertices = new_vertices
stl_io.write_stl(out, "part_marked.stl")

recovered = embed.extract(mesh.vertices, new_vertices, b"key",
                         n_bits=len(payload), mode="packed")
assert embed.bits_to_bytes(recovered) == b"arbitrary payload bytes"
```

`embed()` raises `ValueError` if the payload needs more facets than the mesh has.

## 7.4 `stlmark.tardos`

| Function | Description |
|---|---|
| `code_length(n, c, eps, constant=pi**2)` | `ceil(A * c^2 * ln(n / eps))`. Raises `ValueError` if `n < 2` or `c < 1` |
| `bias_cutoff(c)` | Tardos's cutoff `1 / (300c)` |
| `generate_bias_vector(m, seed, max_colluders=8)` | *m* biases from the truncated arcsine density |
| `generate_codeword(bias_vector, seed)` | One recipient's codeword, `int8` array in `{0,1}` |
| `accusation_score(suspect_bits, codeword, bias_vector)` | Symmetric score for one recipient. `-1` positions score zero |
| `accusation_scores_matrix(suspect_bits, codewords, bias_vector)` | Vectorised over an `(n, m)` codeword array |
| `accusation_threshold(m_readable, n, eps)` | `Phi^-1(1 - eps/n) * sqrt(m_readable)` |

### `TardosParams`

```python
@dataclass
class TardosParams:
    n_recipients: int
    max_colluders: int
    false_accusation_eps: float
    constant: float = math.pi ** 2
```

`params.m` is a property giving the code length. Seeds accept `bytes` or `int` and
are hashed with SHA-256 before seeding, so any seed length works.

## 7.5 `stlmark.pqc`

| Name | Description |
|---|---|
| `generate_keypair() -> (pk, sk)` | New signing keypair |
| `sign(secret_key, message) -> bytes` | Sign. Randomised in Falcon, so not deterministic |
| `verify(public_key, message, signature) -> bool` | Returns `False` rather than raising on malformed input |
| `info() -> dict` | Backend name, scheme name, `is_pqc` flag, key and signature sizes |
| `SCHEME_NAME`, `IS_PQC`, `SIGNATURE_SIZE`, `PUBLIC_KEY_SIZE`, `SECRET_KEY_SIZE` | Module constants for the backend that loaded |

Always check `IS_PQC` before treating a result as post-quantum. The Ed25519
fallback sets it to `False` and names itself accordingly.

## 7.6 `stlmark.ecc`

| Function | Description |
|---|---|
| `encode(data, redundancy=0.2) -> bytes` | Reed-Solomon encode |
| `decode(coded, redundancy=0.2) -> (bytes, int)` | Returns payload and corrected symbol count. Raises `EccError` when corruption exceeds the code |
| `encoded_length(payload_len, redundancy=0.2) -> int` | Coded length without encoding |
| `nsym_for_rate(redundancy) -> int` | Parity bytes per 255-byte block, forced even and at least 2 |

## 7.7 `stlmark.correspondence`

| Function | Description |
|---|---|
| `carrier_mask(vertices, decimals=5) -> np.ndarray` | Boolean mask of facets safe to carry payload |
| `match_facets(reference_vertices, suspect_vertices, decimals=5) -> MatchResult` | Match by geometric signature |
| `align_suspect(reference_vertices, suspect_vertices, decimals=5) -> (np.ndarray, MatchResult)` | Suspect vertices reindexed to reference facet order, NaN where unmatched |

### `MatchResult`

```python
@dataclass
class MatchResult:
    aligned: np.ndarray          # aligned[i] = suspect index for reference facet i, or -1
    matched: int
    unmatched_reference: int
    unmatched_suspect: int
    ambiguous_groups: int        # signature buckets holding more than one reference facet
```

A non-zero `ambiguous_groups` is worth investigating even though carrier filtering
makes it harmless for payload, since it says the mesh contains coincident
geometry.

## 7.8 `stlmark.pipeline`

### `RecipientDB`

Distributor-side state. Everything except the signing keypair and the cached
identity records is derived deterministically from `master_key`.

```python
@dataclass
class RecipientDB:
    master_key: bytes
    params: TardosParams
    ecc_redundancy: float = 0.2
    # derived on construction:
    bias_vector: np.ndarray
    sign_pk: bytes
    sign_sk: bytes
```

| Member | Description |
|---|---|
| `codeword(recipient_id)` | That recipient's Tardos codeword, derived from the master key and cached |
| `signed_message(recipient_id)` | `magic + id + SHA256(codeword)`, the bytes that get signed |
| `identity_record(recipient_id)` | `magic + id + signature`, cached so personalisation is deterministic |
| `identity_record_len` | Uncoded record length in bytes, 672 with Falcon-512 |
| `identity_coded_len` | After Reed-Solomon, 872 at 20% parity |
| `identity_trits` | Facets the identity layer needs, 4,416 at 20% parity |
| `facets_required()` | `params.m + identity_trits`, the total carrier facets needed |

Construction generates a fresh signing keypair, so a `RecipientDB` rebuilt from the
same master key will have a *different* public key and will not verify signatures
embedded by the earlier instance. Persist the keypair if copies need to be traced
across process lifetimes.

### `carrier_positions(db, reference_vertices) -> np.ndarray`

Payload facet positions: the keyed permutation filtered to carrier facets. Both
`personalize` and `trace` derive this, so it can be computed once and reused when
processing many recipients against one mesh.

### `recipient_rotations(db, recipient_id, reference_vertices, positions=None) -> np.ndarray`

The full per-facet rotation vector one recipient's copy carries, length *F*. Pass
`positions` to reuse a precomputed `carrier_positions()` result. Useful for
statistical work that does not need real mesh files; the collusion experiment
operates at this level after verifying once that it matches mesh-level results.

Raises `ValueError` naming both facet counts when the mesh has too few carriers.

### `personalize(reference, recipient_id, db) -> Mesh`

One recipient's watermarked mesh. Geometry is bit-identical to the reference;
only per-facet vertex order differs.

### `trace(suspect, reference, db, recipient_ids, assume_aligned=False) -> TraceResult`

Full tracing. Set `assume_aligned=True` to skip correspondence matching when facet
counts match and you know the order was preserved. It is faster, and wrong if the
order did in fact change.

### `TraceResult`

```python
@dataclass
class TraceResult:
    exact_id: int | None            # from the identity record, None if unrecoverable
    signature_valid: bool
    accused: list[int]              # Tardos scores above threshold
    scores: dict[int, float]
    threshold: float
    readable_tardos_bits: int
    ecc_corrections: int | None     # None if Reed-Solomon decoding failed outright
    match: MatchResult | None       # None when assume_aligned was used
```

How to read one:

| Observation | Interpretation |
|---|---|
| `exact_id` set, `signature_valid` true | Strongest case. Named recipient with cryptographic proof. Typically a single-source leak |
| `exact_id` set, `signature_valid` false | Should not happen. The record decoded and the magic matched but verification failed. Suspect a wrong public key or a tampered record |
| `exact_id` is `None`, `accused` a singleton | Normal collusion or heavy-damage outcome. Statistical accusation only |
| `accused` has several entries | Multiple coalition members identified. Cross-check against `scores` for the margin above `threshold` |
| `accused` empty | No accusation. Check `readable_tardos_bits` against `params.m`; if it is far lower, extraction failed rather than the fingerprint being absent |
| `ecc_corrections` is `None` | Reed-Solomon could not decode. Expected under collusion, expected above about 1% facet corruption |
| `match.ambiguous_groups` non-zero | The reference mesh has coincident geometry. Harmless for payload thanks to carrier filtering, but worth knowing |

`scores` always contains every recipient in `recipient_ids`, so the full
distribution is available for inspecting how far the accused sit above the
innocent population.

## 7.9 Failure modes and exceptions

| Raised | From | Cause |
|---|---|---|
| `ValueError: truncated binary STL` | `stl_io.read_stl` | File shorter than the declared facet count needs |
| `ValueError: payload needs N facets, mesh has M` | `embed.embed` | Payload exceeds capacity |
| `ValueError: mesh has N carrier facets; scheme needs M` | `pipeline.recipient_rotations` | Too few usable facets, possibly from duplicate geometry |
| `ValueError: need n >= 2 and c >= 1` | `tardos.code_length` | Nonsensical parameters |
| `ValueError: direct mode expects bits in {0,1}` | `embed.embed` | Erasure markers passed as payload |
| `ecc.EccError` | `ecc.decode` | Corruption beyond the code's ability. Caught internally by `trace`, which leaves `exact_id` as `None` |

`trace()` itself does not raise on tracing failure. It returns a `TraceResult` with
`exact_id` as `None` and possibly an empty `accused` list, since failing to trace
is a legitimate outcome rather than an error.
