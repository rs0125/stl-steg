# 09. Results

All measurements from the run recorded in `results/results.json`, dated
2026-07-12. Methodology in [08-experiments.md](08-experiments.md). Raw plots in
`results/`.

## 9.1 Environment

Everything on the cryptographic and coding path is real. Nothing is stubbed.

| Component | What actually ran |
|---|---|
| Signature | Falcon-padded-512 via `pqcrypto` 0.4.0 (PQClean bindings). No fallback was needed. Signature 666 B, public key 897 B, secret key 1,281 B |
| Error correction | `reedsolo` 1.7.0, 50 parity bytes per 255-byte block at 20% |
| Arrays and plots | numpy 2.5.1, matplotlib 3.11.0 |
| Mesh generation only | trimesh 4.12.2, never on the watermarking path |
| Python | 3.13.9 on Fedora 41 |

The one value in the whole implementation that is chosen rather than derived is
the Tardos length constant, `A = pi^2` instead of Tardos's original `A = 100`.
That choice is discussed in [04-tardos-layer.md](04-tardos-layer.md) section 4.5
and validated empirically in section 9.5 below.

## 9.2 Capacity

At *n* = 50 recipients and epsilon = 1e-3.

The identity layer's cost is fixed regardless of collusion bound: a 672-byte
record (6 bytes header plus a 666-byte Falcon signature), 872 bytes after 20%
Reed-Solomon parity, which is 4,416 facets under the 19-bit-to-12-trit packing.

| Design bound *c* | Tardos bits *m* | Identity trits | Minimum facets |
|---|---|---|---|
| 2 | 428 | 4,416 | **4,844** |
| 4 | 1,709 | 4,416 | **6,125** |
| 8 | 6,835 | 4,416 | **11,251** |

At *c* = 2 the signature is 91% of the entire budget. Only past *c* = 6 or so does
the Tardos code overtake it. That inverts the intuition about where the cost lies:
the collusion resistance is comparatively cheap at small bounds, and the
post-quantum signature is what sets the floor. An Ed25519 record would have needed
612 facets instead of 4,416.

Against the test meshes:

| Mesh | Facets | Capacity (bits) | c=2 | c=4 | c=8 |
|---|---|---|---|---|---|
| `synth_cube` | 12 | 19 | no | no | no |
| `synth_icosphere_s2` | 320 | 507 | no | no | no |
| `angle_block` (real) | 704 | 1,115 | no | no | no |
| `synth_icosphere_s3` | 1,280 | 2,028 | no | no | no |
| `idler_riser` (real) | 1,572 | 2,491 | no | no | no |
| `synth_torus` | 2,304 | 3,651 | no | no | no |
| `featuretype` (real) | 3,476 | 5,509 | no | no | no |
| `synth_icosphere_s4` | 5,120 | 8,115 | **yes** | no | no |
| `featuretype_subdiv` | 13,904 | 22,037 | **yes** | **yes** | **yes** |
| `synth_icosphere_s5` | 20,480 | 32,460 | **yes** | **yes** | **yes** |
| `synth_sphere_hires` | 81,920 | 129,840 | **yes** | **yes** | **yes** |

![capacity](../results/capacity.png)

**What this means.** The scheme becomes usable somewhere between about 4,850
facets (bound 2) and about 11,250 (bound 8).

None of the three real mechanical CAD exports qualify. At 704 to 3,476 facets they
are all below even the *c* = 2 floor. That is a genuine limitation and worth
stating without softening: mechanical parts with flat faces and simple features
export to very few triangles, because few triangles are all that is needed to
describe them exactly.

Meshes at production 3D-printing density do qualify comfortably. Organic
geometry, topology-optimised parts, scanned parts and anything with curved
surfaces land in the 10^4 to 10^6 facet range. One uniform subdivision pass moved
the real `featuretype` mesh from failing at every bound to passing at all three,
at a cost of 4x the file size and no change to the surface.

For genuinely low-poly parts the options are: reduce the collusion bound, drop the
embedded signature and keep it in a distributor-side database (which removes 4,416
facets from the budget in one step and is by far the most effective lever), or
subdivide before distribution.

## 9.3 Geometric invariance

5 recipients across 2 meshes, 10 personalised copies total, compared against the
reference at the raw float32 bit-pattern level.

| Check | Result |
|---|---|
| Identical vertex-coordinate multiset across the whole mesh | pass, all 10 |
| Per-facet identical vertex set, only cyclic order differing | pass, all 10 |
| Normal vectors byte-identical | pass, all 10 |
| Attribute fields byte-identical | pass, all 10 |
| File size identical | pass, all 10 |

Facets carrying a non-zero rotation ranged from 6,303 to 6,389 per copy, out of
11,251 payload positions. That is about 56%, consistent with expectation: the
Tardos segment uses only rotations 0 and 1 so about half its facets stay at 0, and
the identity segment uses all three roughly uniformly so about a third stay at 0.

Because the comparison is on `uint32` views rather than floating-point values,
this is a bit-exactness measurement rather than a tolerance check. Every slicer
receives literally the same set of triangles. The distortion is zero, not small.

## 9.4 Single leak, facet shuffle, and unclean reference

Full file-level round trip: personalise, write binary STL, read back, trace.
Recipient 17 of 50, design bound 8.

| Case | Exact ID | Signature | Tardos accusation | Score vs threshold | Trace time |
|---|---|---|---|---|---|
| `featuretype_subdiv`, as leaked | 17 | valid | {17} only | 4,393 vs 340 | 0.47 s |
| `featuretype_subdiv`, facets permuted | 17 | valid | {17} only | 4,393 vs 340 | 0.51 s |
| `synth_icosphere_s5`, as leaked | 17 | valid | {17} only | 4,393 vs 340 | 0.70 s |
| `synth_icosphere_s5`, facets permuted | 17 | valid | {17} only | 4,393 vs 340 | 0.70 s |

Correspondence matched 100% of facets with zero ambiguous signature buckets on
both meshes. Reed-Solomon corrected 0 symbols. All 6,835 Tardos bits were
readable.

The permuted and unpermuted rows are identical down to the score, which is the
point: correspondence matching fully removes facet order from the picture. A
repair tool that reorders facets while preserving geometry has no effect at all.

The score margin is about 13x the threshold, and the gap between the true
recipient and the highest-scoring innocent recipient is wide enough that the
accusation is not a marginal call.

**Unclean reference mesh (experiment 4b).** `synth_icosphere_s5` plus 50 exact
duplicate facets and 20 fully degenerate facets, so 20,550 facets, watermarked for
recipient 31 and then facet-shuffled:

| Measurement | Result |
|---|---|
| Facets excluded from carrying payload | 120, exactly as predicted (50 duplicate pairs = 100 facets, plus 20 degenerates) |
| Exact ID recovered | 31 |
| Signature | valid |
| Tardos accusation | {31} |
| Reed-Solomon corrections | 0 |

Carrier filtering excluded precisely the unsafe facets, no more and no fewer, and
tracing was unaffected. The hazard is eliminated structurally rather than absorbed
by error-correction headroom.

## 9.5 Collusion

Design bound 8, so *m* = 6,835 bits. Coalition size swept 2 to 16, three
marking-assumption-compliant strategies, 200 trials per point, 6,600 trials total.

![collusion](../results/collusion.png)

Catch rate, meaning at least one true colluder accused:

| Coalition size | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 10 | 12 | 14 | 16 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| majority | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.980 |
| random | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.985 |
| minority | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |

**Catch rate is 100% for every strategy at every coalition size up to 14.** The
first misses appear at 16, which is twice the design bound, and even there the rate
is 98.0% to 98.5% for two of the three strategies. The declared bound of 8 has
substantial margin.

**False accusations: 3 events in 6,600 trials, about 4.5e-4.** They occurred at
scattered points (majority at size 5, minority at size 6, random at size 14) with
no pattern, which is what independent rare events should look like. The design
target was 1e-3, and a binomial 95% confidence interval around 3 out of 6,600
comfortably covers it. So the false-accusation bound holds as designed, with the
measured rate slightly better than the target.

**The embedded Falcon signature was recovered in 0 of 6,600 collusion trials.**
This is by design and not a failure. Any coalition of two or more differs at
enough facets that the packed identity segment is destroyed beyond Reed-Solomon
recovery. It is the reason the Tardos layer exists.

### Where the data contradicted the prediction

The `minority` strategy was included on the reasoning that always picking the
rarest symbol among the coalition would minimise correlation with any individual
member, making it the strongest attack of the three. The measurement says the
opposite: minority was the *only* strategy that never missed, holding 100% catch
rate even at coalition size 16 where the other two dropped below 99%.

The mechanism, in hindsight, follows from the score function. Weights scale as
`sqrt((1-p)/p)`, so positions where a symbol is *rare* carry the largest score
contributions. Deliberately choosing the rarest symbol present therefore steers the
pirate copy toward exactly the high-weight positions, and since a rare symbol was
by definition held by few coalition members, that handful of members gets a large
positive contribution. The attack concentrates evidence rather than diluting it.

Worth recording for two reasons. First, it is a reminder that intuitions about
attack strength do not survive contact with the actual score function, and the
strongest attack against a Tardos code is not obvious by inspection. Second, none
of the three strategies is the known worst case for Tardos codes, so the margin
observed here should be read as "these three attacks do not break it at these
parameters", not as "no attack breaks it".

**Reading the margin.** At these parameters the tolerable coalition is at least 14
of 50 against a declared bound of 8, which validates `A = pi^2` with room to
spare. That margin also means *m* could plausibly be tightened, or epsilon
lowered at the same length, in production tuning. It does not license carrying
`A = pi^2` to different (*n*, *c*, epsilon) without re-validating.

## 9.6 Corruption robustness

A fraction *p* of all facets set to a random *different* rotation, simulating
incidental processing damage. 30 trials per point, single recipient copy on
`synth_icosphere_s5`.

![corruption](../results/corruption.png)

| *p* | Raw Tardos BER | Identity, RS 20% | Identity, RS 40% | Tardos exact trace |
|---|---|---|---|---|
| 0 | 0.000 | 1.00 | 1.00 | 1.00 |
| 0.2% | 0.002 | 1.00 | 1.00 | 1.00 |
| 0.5% | 0.005 | 0.93 | 1.00 | 1.00 |
| 0.8% | 0.008 | 0.30 | 1.00 | 1.00 |
| 1% | 0.010 | 0.03 | 1.00 | 1.00 |
| 1.5% | 0.015 | 0.00 | 0.73 | 1.00 |
| 2% | 0.020 | 0.00 | 0.07 | 1.00 |
| 3% | 0.030 | 0.00 | 0.00 | 1.00 |
| 5% | 0.049 | 0.00 | 0.00 | 1.00 |
| 8% | 0.080 | 0.00 | 0.00 | 1.00 |
| 12% | 0.121 | 0.00 | 0.00 | 1.00 |
| 20% | 0.200 | 0.00 | 0.00 | 1.00 |
| 30% | 0.300 | 0.00 | 0.00 | 1.00 |
| 40% | 0.400 | 0.00 | 0.00 | 1.00 |
| 50% | 0.499 | 0.00 | 0.00 | 1.00 |

"Tardos exact trace" is the strict criterion: the accusation set equals exactly
`{true recipient}`, not merely contains it.

**Raw bit error rate tracks *p* almost exactly** across four orders of magnitude.
The channel does not amplify errors: corrupt 20% of facets and you get a 20% bit
error rate in the Tardos segment, no more. That confirms the direct-mode
one-bit-per-facet choice is doing what it was meant to.

**The identity layer dies between 0.5% and 1% at 20% parity**, going from 93%
recovery at 0.5% to 3% at 1%. Doubling parity to 40% moves the cliff to roughly
1.5% to 2%. It is tunable, but it is always a cliff, because Reed-Solomon has a
hard correction limit rather than graceful degradation.

The reason the cliff is this early is the packing amplification, worked through in
[05-identity-layer.md](05-identity-layer.md) section 5.5. One corrupted facet is
one wrong trit, which corrupts a whole 19-bit block, which spans 2 to 3
Reed-Solomon symbols. Corrupting 1% of facets damages roughly 12% of packing
blocks, which exhausts the 25-symbols-per-block budget. The measured curve matches
that analysis closely.

**The Tardos layer traced exactly the correct recipient at every corruption level
up to 50%**, with no misses and no false accusations in any of the 450 trials. At
*p* = 0.5 half the codeword is randomised, and the expected score is still around
1,090 against a threshold of 340. Two things make this work: the score degrades
linearly in the corrupted fraction while the threshold scales as the square root
of the readable count, and the threshold is computed from `m_readable` rather than
*m*, so it drops automatically as positions are lost.

**Complementary failure profiles.** The two layers fail in opposite ways, which is
the whole reason for having both. The identity layer is fragile (under 1% damage at
20% parity) but gives the strongest possible answer when it works. The statistical
layer tolerates over 50% damage but gives a probabilistic answer. Every corruption
level where the identity record failed is a level where Tardos tracing still
returned exactly the right recipient.

And losing the embedded signature does not lose non-repudiation. The tracer
identifies the recipient from Tardos scores, and the signature binding that
recipient's identity to their codeword can be reproduced from the distributor's
records. The embedded copy is a convenience for offline verification, not the only
route to a verifiable claim.

## 9.7 Summary of measured limits

At *n* = 50, epsilon = 1e-3:

| Property | Measured value |
|---|---|
| Minimum mesh size, bound c=2 | ~4,850 facets, of which 4,416 are the signature |
| Minimum mesh size, bound c=8 | ~11,250 facets |
| Maximum collusion traced (design bound 8) | at least 14 of 50 at 100% catch; 98% at 16 |
| False accusation rate | ~4.5e-4 measured over 6,600 trials, against a 1e-3 target |
| Corruption tolerance, Tardos layer | over 50% of facets |
| Corruption tolerance, embedded signature | ~0.8% at 20% parity, ~1.5% at 40% |
| Geometric distortion | zero, verified bit-exact |
| Facet reordering | no effect, 100% correspondence recovery |
| Trace time, 20,480 facets, 50 recipients | 0.5 to 0.7 s |
| Signature recovery under any collusion | 0 of 6,600 trials, by design |

## 9.8 Caveats on these results

1. **The Tardos constant `A = pi^2` is not a proven finite-length bound.** The
   asymptotic constant for the symmetric score is `pi^2 / 2`; this runs at twice
   that and was validated empirically at *n* = 50 and coalition sizes up to 16. A
   deployment should use a published finite-length bound or repeat this validation
   at its own parameters.

2. **Collusion trials ran at the rotation-vector level**, after verifying once
   that rotation vectors read from actual personalised meshes are array-identical
   to the directly computed ones. A runtime optimisation, mathematically the same
   pipeline, but the 6,600 trials did not each go through a real STL round trip.

3. **Corruption is modelled, not observed.** Random rotation flips are a
   reasonable stand-in for incidental damage, but no result here says what a real
   slicer or repair tool actually does to vertex ordering. Until that is measured,
   there is no way to know whether the identity layer's sub-1% tolerance is a
   practical problem or a theoretical one. This is the most important gap.

4. **The three collusion strategies are not the known worst case.** They are
   plausible attacks that all failed to break the scheme at these parameters. That
   is evidence, not a proof of security.

5. **Requantisation breaks extraction.** Correspondence tolerates facet
   reordering, not coordinate rewriting. Not measured, but it follows directly
   from `read_rotations()` using exact float comparison.

6. **Only *n* = 50 was validated empirically.** The code length formula covers
   other recipient counts, but the constant was checked at one value of *n*.

## 9.9 Artifacts

- Raw numbers: `results/results.json`
- Plots: `results/capacity.png`, `results/collusion.png`, `results/corruption.png`
- Example watermarked files: `results/leak_featuretype_subdiv_r17.stl`,
  `results/leak_synth_icosphere_s5_r17.stl`
- Original run report: `report.md`
- Reproduction: [08-experiments.md](08-experiments.md) section 8.1
