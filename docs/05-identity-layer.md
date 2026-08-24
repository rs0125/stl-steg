# 05. The identity layer

Implemented in `stlmark/pqc.py`, `stlmark/ecc.py`, and the record assembly in
`stlmark/pipeline.py`.

## 5.1 What it is for

The Tardos layer produces a statistical accusation. The identity layer produces
an exact, publicly verifiable one.

The record embedded in every copy says, in effect: "this file was issued to
recipient 17, and here is the distributor's signature over that claim". Anyone
holding the distributor's public key can check it. The distributor cannot have
written it for a different recipient after the fact, and no third party can
fabricate one.

The two layers cover different cases. A single recipient who forwarded their file
more or less intact leaves the identity record readable, and you get a named
recipient with a verified signature. A coalition that mixed copies destroys the
record entirely, and the Tardos layer takes over. Tracing runs both and reports
both, so no case needs to be detected in advance.

## 5.2 The record

```python
MAGIC = b"SM"
ID_STRUCT = struct.Struct("<2sI")     # magic + uint32 recipient id

def signed_message(recipient_id):
    cw_hash = hashlib.sha256(codeword(recipient_id).tobytes()).digest()
    return MAGIC + struct.pack("<I", recipient_id) + cw_hash

def identity_record(recipient_id):
    sig = pqc.sign(sign_sk, signed_message(recipient_id))
    sig = sig.ljust(pqc.SIGNATURE_SIZE, b"\0")
    return ID_STRUCT.pack(MAGIC, recipient_id) + sig
```

Layout on the wire: 2 bytes magic, 4 bytes recipient ID, 666 bytes Falcon
signature. 672 bytes total.

The magic marker is a cheap sanity check. Reed-Solomon decoding can succeed on
garbage input and return plausible-looking bytes, so checking for `"SM"` before
attempting signature verification avoids wasting work and avoids treating noise as
a candidate record.

The signed message includes the SHA-256 hash of the recipient's Tardos codeword,
not just the ID. This binds the two layers together. Without it, the signature
would attest only "recipient 17 exists", and someone could in principle graft
recipient 17's identity record onto a file carrying a different codeword. With
it, the signature attests "recipient 17 was issued this specific codeword", so
the identity record and the Tardos evidence corroborate each other rather than
being two independent claims.

Note that the recipient ID appears twice: once in plaintext at the start of the
record, and once inside the signed message. The plaintext copy is what the tracer
reads first, to know which recipient's `signed_message` to reconstruct for
verification. Verification then confirms the two agree, since a mismatched ID
produces a different message and the signature fails.

## 5.3 Falcon-512

`pqc.py` prefers `falcon_padded_512` from `pqcrypto`, which wraps PQClean.
Measured sizes on the run this documentation describes:

| | Bytes |
|---|---|
| Signature | 666 |
| Public key | 897 |
| Secret key | 1,281 |

The **padded** variant is chosen specifically. Plain Falcon signatures are
variable-length, because the underlying lattice sampling produces a signature
whose compressed size depends on the values sampled. Variable length would be
awkward here, since the payload layout and the required facet count are computed
before signing. The padded variant pads to a constant 666 bytes, so the layout is
fixed and known in advance. The code still handles the plain variant by padding
with zero bytes and trying both the stripped and unstripped forms at verification
time.

Falcon is randomised. Signing the same message twice produces two different
signatures, both valid. This caused a real confusion during development: two
personalisations of the same recipient produced files differing in the identity
segment, while both verified correctly. `identity_record()` therefore caches per
recipient, so personalisation is deterministic within a `RecipientDB` lifetime. A
production version would persist these records rather than relying on process
memory.

### Backend fallbacks

`pqc.py` tries three backends in order and reports which one loaded:

1. `pqcrypto` Falcon-padded-512. Post-quantum, constant-length. Preferred.
2. `pqcrypto` plain `falcon_512`. Post-quantum, variable-length.
3. `liboqs-python` Falcon-512. Post-quantum. Needs a C library built.
4. Ed25519 via `cryptography`. **Classical, not post-quantum.** A stand-in so the
   pipeline can be exercised on a machine where no PQC library builds.

`pqc.info()` returns `is_pqc` and a scheme name that says so explicitly when the
Ed25519 path is active. Any result produced on that path is not a post-quantum
result and the flag exists so that cannot be overlooked. On the documented run,
backend 1 loaded and no fallback was used.

### Why Falcon and not something else

Signature size drives the minimum mesh size directly, because the channel yields
1.583 bits per facet in packed mode. The comparison:

The figures below add the 6-byte header, apply 20% parity, and convert through
the 19-bit-to-12-trit packing, so they are directly comparable facet costs:

| Scheme | Signature | Record coded | Facets needed | Post-quantum |
|---|---|---|---|---|
| Ed25519 | 64 B | 120 B | 612 | No |
| Falcon-512 (padded) | 666 B | 872 B | 4,416 | Yes |
| ML-DSA-44 (Dilithium2) | ~2,420 B | ~3,026 B | ~15,300 | Yes |
| SPHINCS+-128s | ~7,856 B | ~9,812 B | ~49,584 | Yes |

Falcon is about 3.5x cheaper than the next post-quantum option in facet terms,
which is the difference between fitting in a 12,000-facet mesh and needing over
26,000. SPHINCS+ would need a 50,000-facet mesh for the signature alone. Given
that the goal is to work on real manufacturing meshes, this decides it.

The cost of the post-quantum requirement is visible in the first two rows: about
7x more facets than a classical signature would need. That is the price paid for
a signature that still means something in twenty years.

## 5.4 Reed-Solomon coding

```python
def nsym_for_rate(redundancy):
    nsym = math.ceil(255 * redundancy)
    return max(2, min(nsym, 254) & ~1)
```

At the default 20%, that is 50 parity bytes per 255-byte Reed-Solomon block, so
205 data bytes per block. The 672-byte record needs 4 blocks, giving
`672 + 4 * 50 = 872` bytes coded. `reedsolo` handles the chunking internally.

Reed-Solomon over bytes corrects up to `nsym / 2` corrupted bytes per block, so 25
bytes per block at 20% parity.

Coded record to facet count:

```
872 bytes = 6,976 bits
6,976 bits / 19 bits per block = 368 blocks (rounded up)
368 blocks * 12 trits = 4,416 facets
```

At 40% parity: 102 parity bytes per block, 1,182 bytes coded, 5,976 facets. So
doubling the parity costs about 1,560 facets, roughly a 35% increase in the
identity layer's footprint.

## 5.5 Why this layer is fragile, and why that is acceptable

The measured corruption tolerance of the identity layer is about 0.8% of facets at
20% parity. That is much lower than one might expect from a code that corrects 25
of every 255 bytes, and the reason is the interaction with the trit packing.

Walk the amplification. One corrupted facet is one wrong trit. That trit sits in a
12-trit block that decodes to 19 bits, and a single wrong trit changes the decoded
19-bit value essentially arbitrarily, so up to 19 bits go wrong. 19 bits spans 2
or 3 byte boundaries, so 2 or 3 Reed-Solomon symbols are damaged. Meanwhile a
255-byte Reed-Solomon block spans about 107 packing blocks. At 1% facet
corruption, a 12-trit packing block escapes damage with probability
`0.99^12 = 0.886`, so roughly 11% of packing blocks are hit, which is about 12 of
the 107 in each Reed-Solomon block, which is 24 to 36 damaged symbols. The budget
is 25. Exhausted right around there.

The measured curve matches this analysis closely: 100% recovery at 0.2% facet
corruption, 93% at 0.5%, 30% at 0.8%, 3% at 1%, zero from 1.5% onward. At 40%
parity the cliff moves to roughly 1.5% to 2%. It is tunable but it is always a
cliff, because Reed-Solomon has a hard correction limit rather than graceful
degradation.

Three reasons this is acceptable.

First, the fragile case is the easy case. An unmodified or lightly-handled leaked
file has 0% corruption and the record reads perfectly. The scenarios that produce
1% facet corruption are heavy reprocessing, and those are also the scenarios where
you would expect to fall back to statistical evidence anyway.

Second, the Tardos layer covers the same range and much further. Every corruption
level where the identity record fails is a level where Tardos tracing still
returned exactly the correct recipient, all the way to 50%.

Third, losing the embedded signature does not lose non-repudiation. The tracer
identifies the recipient from Tardos scores, and the distributor then reproduces
the signature over that recipient's ID and codeword hash from its own records.
The embedded copy is a convenience that lets a third party verify offline without
contacting the distributor, not the only path to a verifiable claim.

If a deployment cares more about the identity layer than about collusion
resistance, the knobs are: raise the parity rate (moves the cliff, costs facets),
or interleave the packing blocks across Reed-Solomon blocks so one damaged facet
spreads its damage across many Reed-Solomon blocks instead of concentrating it in
one. The second is the more effective fix and is not implemented here.
