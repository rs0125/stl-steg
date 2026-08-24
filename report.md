# PQC + Tardos Traitor-Tracing Watermarking for STL Files — Prototype Report

Date: 2026-07-12. Research prototype for a patent-disclosure feasibility study;
not production cryptographic software.

## 1. What was built

Full pipeline under `stlmark/`: lossless binary STL I/O → keyed-PRF facet
ordering → distortion-free cyclic-rotation embedding (log₂3 ≈ 1.585 bits/facet)
→ two payload layers per copy:

- **Tardos layer** (survives collusion): one codeword bit per facet, symmetric
  Tardos score at trace time.
- **Identity layer** (exact, non-repudiable, single-leak): `magic ‖
  recipient_id ‖ Falcon-512 signature over (magic ‖ id ‖ SHA-256(codeword))`,
  Reed–Solomon coded, block-packed at 19 bits → 12 trits (1.583 bits/facet,
  99.9% of channel capacity).

Tracing first tries the identity layer (exact recipient + signature
verification); the Tardos accusation scores run regardless and take over when
collusion or heavy damage destroys the identity record. Facet correspondence
(`correspondence.py`) re-aligns suspect meshes by a rotation-invariant
geometric signature (sorted rounded vertex triples), so file-order shuffling
does not matter.

Payload positions are restricted to **carrier facets**: facets whose geometry
is unique within the mesh and non-degenerate. Duplicate-geometry facets could
be swapped undetectably by a processing tool (crosswise rotation reads) and
fully-degenerate facets have no readable rotation, so both are excluded — the
embedder and tracer derive the identical carrier set deterministically from
the shared reference mesh (`carrier_positions()`).

## 2. Environment — everything real, nothing stubbed

| Component | Actually used | Notes |
|---|---|---|
| PQC signature | **Falcon-padded-512** via `pqcrypto 0.4.0` (PQClean bindings) | **No fallback needed.** Padded variant chosen for constant-length signatures. Observed sizes: signature **666 B**, public key **897 B**, secret key **1281 B**. |
| ECC | `reedsolo 1.7.0` | RS(255, 255−nsym), nsym from redundancy rate (20% → 50 parity B/block) |
| Arrays / plots | numpy 2.5.1, matplotlib 3.11.0 | |
| Mesh generation only | trimesh 4.12.2 | Never touches embedding/extraction paths |
| Python | 3.13.9 (Fedora 41) | |

The only stub-like element anywhere: Tardos length constant A = π² instead of
Tardos's original A = 100 (see §4). The Falcon signing, RS coding, and STL
handling are all real.

Test meshes: 3 real STLs downloaded (angle_block 704 facets, idler_riser
1572, featuretype 3476 — the cow.stl URL 404'd and was replaced by two other
trimesh-repo models), one subdivided real mesh (featuretype_subdiv, 13 904),
and 7 synthetic meshes from 12 to 81 920 facets.

## 3. Experiment 1 — capacity

Parameters: n = 50 recipients, ε = 10⁻³ false-accusation bound.

Fixed cost of the identity layer: 672-byte record (6 B header + 666 B Falcon
signature) → 872 B after RS-20% → **4416 facets**. This dominates the budget
at small collusion bounds — Falcon's signature size is the price of the PQC
requirement (an Ed25519 record would need 612 facets).

| Design bound c | Tardos bits m | Identity trits | **Min facets** |
|---|---|---|---|
| 2 | 428 | 4416 | **4 844** |
| 4 | 1 709 | 4416 | **6 125** |
| 8 | 6 835 | 4416 | **11 251** |

| Mesh | Facets | Capacity (bits) | c=2 | c=4 | c=8 |
|---|---|---|---|---|---|
| synth_cube | 12 | 19 | – | – | – |
| synth_icosphere_s2 | 320 | 507 | – | – | – |
| angle_block (real) | 704 | 1 115 | – | – | – |
| synth_icosphere_s3 | 1 280 | 2 028 | – | – | – |
| idler_riser (real) | 1 572 | 2 491 | – | – | – |
| synth_torus | 2 304 | 3 651 | – | – | – |
| featuretype (real) | 3 476 | 5 509 | – | – | – |
| synth_icosphere_s4 | 5 120 | 8 115 | ✓ | – | – |
| featuretype_subdiv | 13 904 | 22 037 | ✓ | ✓ | ✓ |
| synth_icosphere_s5 | 20 480 | 32 460 | ✓ | ✓ | ✓ |
| synth_sphere_hires | 81 920 | 129 840 | ✓ | ✓ | ✓ |

![capacity](results/capacity.png)

**Interpretation.** The scheme becomes feasible at ≈ **4.8k facets** (c=2) to
≈ **11.3k facets** (c=8). Typical *mechanical* CAD exports (700–3500 facets in
our real samples) are below that; production-quality/organic 3D-printing
meshes (10⁴–10⁶ facets) are comfortably above it. One uniform subdivision
pass (×4 facets, geometry-preserving on the limit surface used here) moved
featuretype from infeasible to feasible at c=8. For low-poly parts the
practical options are: smaller c, dropping the embedded signature (keep it in
a server-side database), or a shorter PQC-signature scheme.

## 4. Experiment 5 setup note — Tardos parameters (no made-up constants)

Code length implemented as m = ⌈A·c²·ln(n/ε₁)⌉ with the bias density and
cutoff (t = 1/(300c), p = sin²r) exactly per Tardos (STOC 2003), and the
**symmetric score** of Škorić et al. (2008), for which m ≈ (π²/2)·c²·ln(n/ε₁)
suffices asymptotically. We set **A = π²** — a 2× safety margin over the
asymptotic constant, ~10× below Tardos's very conservative original A = 100 —
and validated the choice empirically (below). Accusation threshold
Z = Φ⁻¹(1−ε₁/n)·√m_readable (innocent scores are ~N(0, m); Bonferroni over n).

## 5. Experiment 2 — geometric invariance (distortion-freeness)

For 5 recipients × 2 meshes (featuretype_subdiv, icosphere s5), each
personalized copy was checked against the original, **bit-exact on the float32
level** (coordinates compared as raw uint32 patterns):

- identical vertex-coordinate multiset over the whole mesh: **pass**
- per-facet identical 3-vertex set (only cyclic order differs): **pass**
- normals and 2-byte attribute fields byte-identical: **pass**
- file size identical; ~6 270 of the facets carry a non-zero rotation.

This is empirical proof (not just argument) that the watermark introduces
**zero geometric distortion**: every slicer sees the identical triangle soup.

## 6. Experiments 3 & 4 — single leak and facet-shuffle robustness

Full file-level round trip (personalize → write STL → re-read → trace),
recipient 17 of 50, design c=8:

| Case | Exact ID | Falcon sig | Tardos accusation | Score vs threshold | Trace time |
|---|---|---|---|---|---|
| featuretype_subdiv, as-leaked | 17 | valid | {17} only | 4393 vs 340 | 0.3 s |
| featuretype_subdiv, facet order randomly permuted | 17 | valid | {17} only | 4393 vs 340 | 0.3 s |
| icosphere s5, as-leaked | 17 | valid | {17} only | 4393 vs 340 | 0.5 s |
| icosphere s5, shuffled | 17 | valid | {17} only | 4393 vs 340 | 0.5 s |

Correspondence matched **100% of facets with zero ambiguous signature
buckets** on both meshes, so a repair tool that reorders facets (but preserves
geometry) has no effect at all. RS corrected 0 symbols; all 6 835 Tardos bits
readable.

**Experiment 4b (dirty reference mesh).** A deliberately unclean reference —
icosphere s5 plus 50 exactly-duplicated facets and 20 fully-degenerate
(zero-area, single-point) facets, then facet-shuffled after watermarking —
still traces exactly (correct ID, valid signature, singleton accusation,
0 RS corrections). Carrier filtering excluded exactly the 120 unsafe facets
(both members of each duplicate pair + the degenerates) from ever carrying
payload, which eliminates the crosswise-read hazard rather than leaning on
ECC headroom to absorb it.

## 7. Experiment 5 — collusion

Design c_max = 8 (m = 6 835 bits), n = 50, ε = 10⁻³; actual coalition size
swept 2–16 (deliberately to 2× the design bound); three marking-assumption-
compliant strategies (per-facet majority vote, uniform-random colluder choice,
and *minority* — always pick the rarest observed symbol, predicted to be the
strongest of the three but measured as the weakest, see below); 200 trials per
point (6 600 trials total). Mesh-level and
rotation-vector-level colluder copies were verified identical once, then
trials ran at rotation level for speed.

![collusion](results/collusion.png)

- **Catch rate 100% for every strategy at every c ≤ 14.** First misses appear
  only at c = 16 (98.0–98.5% for majority/random), double the design bound.
- **False accusations: 3 events in 6 600 trials ≈ 5×10⁻⁴**, consistent with
  the design ε = 10⁻³ (binomial 95% CI covers ε).
- The embedded Falcon identity record was recovered in **0 of 6 600** collusion
  trials — as designed, mixing destroys it; the Tardos layer does the tracing.
- **The *minority* strategy was the weakest attack, not the strongest.** It was
  included on the reasoning that picking the rarest observed symbol minimises
  correlation with any single colluder. Measured, it was the only strategy that
  never missed: 100% catch at every c including 16, where majority and random
  fell to 98.0–98.5%. In hindsight the score weights explain it: contributions
  scale as √((1−p)/p), so rare symbols carry the *largest* weights, and a symbol
  rare within the coalition was held by few members — the attack concentrates
  evidence on those few rather than diluting it.

**Interpretation.** At these parameters the maximum tolerable collusion is at
least 14 of 50 recipients, comfortably above the declared c = 8; the π²
length constant is validated with margin. The safety margin also means m
could plausibly be tightened (or ε lowered) in production tuning.

None of the three strategies is the known worst case for Tardos codes, so this
should be read as "these three attacks do not break it at these parameters",
not as "no attack breaks it".

## 8. Experiment 6 — corruption robustness

Fraction p of all facets set to a random *different* rotation (simulating
incidental mesh-processing damage), p swept 0–50%, 30 trials/point, single
recipient copy on icosphere s5:

![corruption](results/corruption.png)

- **Raw channel BER tracks p exactly** (left panel) — no error amplification
  in the Tardos segment itself.
- **Identity layer (RS 20%) dies sharply around p ≈ 0.8–1%**: the 12-trit
  packing blocks amplify one flipped facet into up to 19 flipped bits
  (~2–3 RS symbols), so the RS budget (10% of symbols per block) is exhausted
  at ~1% facet corruption. Doubling redundancy to RS 40% moves the cliff to
  ~1.5–2% — tunable but always a cliff.
- **Tardos layer: 100% exact-recipient accusation at every p up to 50%.** At
  p = 0.5 half the codeword is randomized, yet the expected score
  (≈(2m/π)(1−1.5p) ≈ 1090) still clears the threshold (340) with room; the
  Gaussian threshold auto-adjusts to the number of readable positions.

**Interpretation.** The two layers have complementary failure profiles: the
exact-ID layer is fragile (sub-1% damage at RS 20%) but cheapest to interpret;
the statistical layer is extremely robust (>50% damage). Losing the embedded
signature does *not* lose non-repudiation: the tracer still recovers the
recipient via Tardos scores, and the signature binding codeword→identity can
be re-produced from the distributor's records; the embedded copy is a
convenience for offline verification.

## 9. Practical limits (summary)

| Limit | Value at (n=50, ε=10⁻³) |
|---|---|
| Minimum mesh size, c=2 | ~4 850 facets (identity layer dominates: 4 416 of them) |
| Minimum mesh size, c=8 | ~11 250 facets |
| Max collusion traced (designed c=8) | ≥14 of 50 recipients, 100% catch; 98% at 16 |
| False accusation rate (measured) | ~5×10⁻⁴ over 6 600 trials (design ε = 10⁻³) |
| Corruption tolerance, Tardos trace | >50% of facets |
| Corruption tolerance, embedded Falcon ID | ~0.8% (RS 20%), ~1.5% (RS 40%) |
| Distortion | Zero (bit-exact vertex data, empirically verified) |
| Facet reordering | No effect (100% correspondence recovery) |

## 10. Honest caveats / stubs

1. **Tardos constant A = π², not a proven finite-c bound.** The symmetric-score
   asymptotic constant is π²/2; we run at 2× that and validated empirically at
   n = 50, c ≤ 16. A production deployment should either use a published
   finite-length symmetric-Tardos bound or re-run the validation at the target
   (n, c, ε).
2. **Statistical trials ran at rotation-vector level** (after verifying once
   that mesh-level and rotation-level colluder copies are bit-identical) —
   pure runtime optimization, mathematically the same pipeline.
3. **Threat model as scoped**: incidental processing + collusion under the
   marking assumption. A sanitizer that re-sorts every facet's vertex order
   canonically (aware of this scheme) strips the channel; that's an explicit
   non-goal of this prototype. Vertex-coordinate re-quantization (e.g.
   float rounding by a repair tool) would also break the exact-match
   correspondence/rotation reads — the tolerance-based matching handles
   reordering, not requantization, today.
4. **Falcon signing is randomized**; identity records are cached per recipient
   so re-personalization is deterministic. (Found the hard way: two
   personalizations of the same recipient otherwise differ in the identity
   segment while both verifying correctly.)
5. ~~Duplicate-geometry facets would create ambiguous correspondence
   buckets~~ — **fixed**: payload never touches duplicate-geometry or
   fully-degenerate facets (carrier filtering, §1), and a regression test
   (experiment 4b) confirms exact tracing on a deliberately dirty reference
   mesh (50 duplicated + 20 degenerate facets, then facet-shuffled).

## 11. Artifacts

- Code: `stlmark/` (7 modules), `experiments/` (mesh gen, experiment runner, replot).
- Raw numbers: `results/results.json`; plots: `results/{capacity,collusion,corruption}.png`.
- Example leaked/watermarked STLs: `results/leak_*.stl`.
- Reproduce: `README.md`.
