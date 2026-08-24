# 08. Experiments

What each experiment tests, how it is constructed, and how to reproduce it.
Numbers are in [09-results.md](09-results.md).

## 8.1 Reproducing the run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

bash experiments/fetch_models.sh              # real STLs
.venv/bin/python experiments/gen_meshes.py    # synthetic STLs
.venv/bin/python tests/test_smoke.py          # fast sanity check first
.venv/bin/python experiments/run_experiments.py
```

`requirements.txt` pins the versions listed in
[09-results.md](09-results.md) section 9.1, so the published numbers reproduce.

Output goes to `results/`: `results.json` with every raw number, three PNG plots,
and two example watermarked STL files. The console output mirrors the JSON in
readable form. The full run takes a few minutes, dominated by the 6,600 collusion
trials.

`experiments/replot_collusion.py` redraws the collusion figure from saved results
without re-running the trials, which is useful when iterating on the plot.

Everything is deterministic. The master key is fixed at `b"\x13" * 32` and every
random draw comes from an explicitly seeded generator, so a re-run reproduces the
numbers exactly. The one exception is Falcon signing, which is randomised, so the
signature bytes differ between runs. That does not affect any measured outcome,
since the record is a fixed 666 bytes either way.

## 8.2 Test meshes

Three real STLs from the `trimesh` repository's models directory, chosen as
representative mechanical CAD exports:

| Mesh | Facets | Bytes |
|---|---|---|
| `angle_block` | 704 | 35,284 |
| `idler_riser` | 1,572 | 78,684 |
| `featuretype` | 3,476 | 173,884 |

Note the upstream files use an uppercase `.STL` extension; `fetch_models.sh`
saves them lowercase for uniform loading. An earlier attempt used `cow.stl` from
the same repository, which returned 404, so two other models were substituted.

Seven synthetic meshes generated with `trimesh` give controlled facet counts from
12 to 81,920, which is what makes the capacity sweep meaningful:

| Mesh | Facets |
|---|---|
| `synth_cube` | 12 |
| `synth_icosphere_s2` | 320 |
| `synth_icosphere_s3` | 1,280 |
| `synth_torus` | 2,304 |
| `synth_icosphere_s4` | 5,120 |
| `synth_icosphere_s5` | 20,480 |
| `synth_sphere_hires` | 81,920 |

Plus `featuretype_subdiv` at 13,904 facets, which is the real `featuretype` mesh
put through one uniform subdivision pass. Subdivision multiplies facet count by
four while keeping the same surface, so this shows what happens when a real
mechanical part is remeshed finely enough for the scheme to fit.

`trimesh` is confined to `gen_meshes.py`. It is never imported by anything on the
watermarking path, because it may re-sort vertices or recompute normals on load,
which would destroy the channel. Every generated file is written by `trimesh` and
then re-read through `stlmark.stl_io` to confirm the facet count.

## 8.3 Headline parameters

Unless an experiment says otherwise:

| Parameter | Value |
|---|---|
| Recipients *n* | 50 |
| False-accusation target epsilon | 1e-3 |
| Design collusion bound *c* | 8 |
| Tardos code length *m* | 6,835 bits |
| Reed-Solomon parity | 20% |
| Master key | `b"\x13" * 32`, fixed for reproducibility |

50 recipients is a realistic scale for a contract manufacturing network. A design
bound of 8 is deliberately generous relative to the collusion sizes plausible in
that setting, and the experiments then push actual coalition size to 16 to see
where it breaks rather than only confirming it works inside the bound.

## 8.4 Experiment 1: capacity

**Question.** How large does a mesh have to be for this scheme to fit, and do real
manufacturing meshes qualify?

**Method.** For collusion bounds 2, 4 and 8, compute the facet budget:
`facets_required = m + identity_trits`. Compare against each test mesh's facet
count. Also plot facets required against collusion bound from 2 to 12 with real
mesh sizes drawn as reference lines.

**Why it is first.** It bounds the applicability of everything else. A scheme that
needs more facets than real parts have is not interesting regardless of how well it
traces.

## 8.5 Experiment 2: geometric invariance

**Question.** Is the distortion actually zero, or only small?

**Method.** For 5 recipients across 2 meshes, compare each personalised copy
against the reference at the raw bit level. Coordinates are compared as `uint32`
views of the float32 patterns, not as floating-point numbers, so the check is
bit-exact and no tolerance is involved. Four assertions per copy:

1. The multiset of all vertex coordinates over the whole mesh is identical.
2. For every facet, the *set* of its three vertices is identical, so only the
   order within the facet may differ.
3. Normal vectors are byte-identical.
4. Attribute fields are byte-identical.

The count of facets whose rotation is non-zero is also recorded.

**Why bit-exact rather than tolerance-based.** The central claim of the whole
scheme is that geometry is untouched. "Within tolerance" would be a weaker claim
and would leave open the possibility of accumulated drift over repeated
processing. Comparing raw bit patterns turns the claim from an argument about the
implementation into a measurement.

## 8.6 Experiments 3 and 4: single leak and facet shuffle

**Question.** Does a full file-level round trip work, and does it survive a tool
that reorders facets?

**Method.** Personalise for recipient 17, write to disk as a binary STL, read it
back, and trace. Then permute the facet order with a seeded generator (permuting
vertices, normals and attributes together, so the mesh stays valid) and trace
again. Record exact ID, signature validity, accusation set, score against
threshold, readable bit count, Reed-Solomon corrections, correspondence
statistics, and wall-clock time. Repeated on `featuretype_subdiv` and
`synth_icosphere_s5`.

**Why the disk round trip matters.** Going through `write_stl` and `read_stl`
exercises the float32 packing, the facet record layout and the header handling. A
test that keeps everything in memory would not catch a bug where writing loses
precision or reorders bytes.

**Why the shuffle matters.** This is the most common realistic transformation. Any
tool that rebuilds the mesh internally may emit facets in a different order, and
the printed part is unaffected. If the scheme could not survive facet reordering it
would be useless in practice.

## 8.7 Experiment 4b: unclean reference mesh

**Question.** Does the duplicate and degenerate facet hazard from
[06-correspondence.md](06-correspondence.md) actually get eliminated by carrier
filtering?

**Method.** Build a deliberately polluted reference: `synth_icosphere_s5` plus 50
exact duplicates of randomly chosen facets, plus 20 fully degenerate facets whose
three vertices are the same point. Check how many facets carrier filtering
excludes, expecting 120 (both members of each of the 50 duplicate pairs, plus the
20 degenerates). Personalise for recipient 31, shuffle the facet order, and trace.
The experiment asserts, so the run fails loudly if this regresses.

**Why it exists.** This is a regression test for a bug found by reasoning about
the design rather than by observing a failure. Duplicate-geometry facets could be
swapped by a processing tool with no geometric consequence, and the matcher cannot
tell them apart, so their rotations would be read crosswise. The fix was to
exclude them from carrying payload. This experiment is the proof that the fix
covers the case, including under facet shuffling, and that it excludes exactly the
right facets rather than over- or under-filtering.

## 8.8 Experiment 5: collusion

The main experiment.

**Question.** How many colluding recipients can the scheme tolerate, and how often
does it accuse someone innocent?

**Method.** Design bound 8, so *m* = 6,835. Sweep actual coalition size over
2, 3, 4, 5, 6, 7, 8, 10, 12, 14, 16, deliberately to twice the design bound. Three
attack strategies, 200 trials per point. 3 strategies x 11 sizes x 200 trials =
6,600 trials.

Each trial draws a random coalition of the given size, combines their rotation
vectors per the strategy, and traces. Record whether at least one true colluder
was accused (catch), whether any non-colluder was accused (false accusation), and
whether the embedded signature survived.

**The three strategies**, all compliant with the marking assumption, since each
only ever emits a symbol that some coalition member actually holds:

```python
if strategy == "random":
    pick = rng.integers(0, c, size=F)
    return rot_matrix[pick, np.arange(F)]

counts = np.stack([(rot_matrix == v).sum(axis=0) for v in range(3)])

if strategy == "majority":
    counts = counts + rng.random((3, F))       # random tie-break
    return counts.argmax(axis=0)

if strategy == "minority":
    counts = counts.astype(float)
    counts[counts == 0] = np.inf               # only observed symbols allowed
    counts = counts + rng.random((3, F))
    return counts.argmin(axis=0)
```

- **majority** picks the most common symbol at each facet. The intuitive attack.
- **random** picks a uniformly random coalition member at each facet. Maximises
  mixing.
- **minority** picks the rarest symbol actually present among the coalition. This
  was included on the reasoning that it should be the strongest attack, since it
  minimises correlation with any single member. The results contradicted that
  prediction, which is discussed in [09-results.md](09-results.md).

Marking-assumption compliance is automatic: at facets where all coalition members
agree, all three strategies emit the agreed symbol, since it is the only one
present.

**Mesh level versus rotation level.** Running 6,600 trials through full mesh
personalisation and STL round-tripping would be slow. Instead the trials operate
on rotation vectors directly, via `recipient_rotations()`. Before the sweep, the
experiment asserts that rotation vectors extracted from three actual personalised
meshes are array-identical to the directly computed ones:

```python
assert np.array_equal(pirate_rot_mesh, all_rots[subset])
```

So the shortcut is verified rather than assumed. It is a runtime optimisation, and
mathematically the same pipeline.

**Why push to 16.** Confirming the scheme works inside its design bound tests
almost nothing, since it was built to. Pushing to twice the bound shows where the
margin actually runs out, which is what tells you whether the code length constant
is right. This matters because that constant is chosen rather than derived; see
[04-tardos-layer.md](04-tardos-layer.md) section 4.5.

## 8.9 Experiment 6: corruption robustness

**Question.** How much incidental damage can each layer take?

**Method.** Take one recipient's rotation vector. For a corruption fraction *p*,
pick `round(p * F)` facets uniformly at random and set each to a *different*
random rotation, so every selected facet genuinely changes. Trace. Sweep *p* over
0, 0.2%, 0.5%, 0.8%, 1%, 1.5%, 2%, 3%, 5%, 8%, 12%, 20%, 30%, 40%, 50%, with 30
trials per point on `synth_icosphere_s5`.

Four things are measured at each point:

1. Raw bit error rate in the Tardos segment, as a channel-level sanity check.
2. Identity layer recovery at 20% Reed-Solomon parity.
3. Identity layer recovery at 40% parity, run in parallel with a second
   `RecipientDB`. Since the master key and mesh are the same, carrier positions
   are identical, so both variants see exactly the same corrupted facets.
4. Whether the Tardos layer accused exactly the true recipient and nobody else.

The Tardos criterion is deliberately strict: `set(accused) == {true_recipient}`,
not merely "the true recipient is among the accused". A weaker criterion could be
satisfied by a scheme that accuses everybody.

**Why forcing a different rotation.** Choosing a random rotation from all three
would leave a third of selected facets unchanged, so nominal *p* would overstate
actual damage by 50%. Forcing a change makes *p* mean what it says, which is why
the measured raw bit error rate tracks *p* almost exactly and confirms the channel
is not amplifying errors.

**Why 40% parity in the same run.** It answers the immediate follow-up question,
which is whether the identity layer's fragility is fixable by spending more
parity. Running it against the identical corruption pattern makes the comparison
exact rather than statistical.

## 8.10 The fast test suite

The experiments are the evidence, but they take minutes, which makes them a poor
feedback loop while changing code. `tests/test_smoke.py` runs 37 tests in under
two seconds using only the standard library's `unittest`, so no test dependency
is added.

```bash
python tests/test_smoke.py
python -m unittest discover -s tests    # equivalent
```

It uses `synth_icosphere_s4` (5,120 facets) at a collusion bound of 2, which
needs 4,844 facets, so the full pipeline runs on the smallest mesh that fits.
Coverage by area:

| Area | Checks |
|---|---|
| STL I/O | Byte-exact binary round trip, the `84 + 50F` length formula, a binary header beginning with the word `solid` not being misread as ASCII, truncated files raising |
| Channel | Rotation round trip, bit-exact geometry preservation, damaged facets reading as erasures, packing round trip at block boundaries (1, 18, 19, 20, 100, 6976 bits), capacity arithmetic, key-dependence and permutation-ness of the facet order, over-capacity and bad-input errors |
| Correspondence | Signatures being rotation-invariant so they do not leak the payload symbol, realignment after a full facet shuffle, carrier filtering excluding exactly the duplicates and degenerates, negative zero not splitting signatures |
| Tardos | Code length scaling as `c^2` and matching known values, parameter validation, biases inside the cutoff, innocent scores within 4 standard deviations of zero while a guilty score exceeds 20, erasures scoring exactly zero, the threshold shrinking as `sqrt(readable)` |
| Coding and signing | Reed-Solomon round trip and correction count, failure beyond capacity, sign and verify including rejection of a wrong message and a zeroed signature, and a skip with a clear message if a non-PQC fallback backend is active |
| Pipeline | Facet budget arithmetic, distortion-freeness, determinism across repeated personalisation, distinct copies per recipient, tracing through an actual disk round trip, tracing after a facet shuffle, the unwatermarked reference accusing nobody, 30% corruption keeping the Tardos layer while losing the signature, a two-recipient collusion accusing a colluder and no innocent, and the too-small-mesh error naming both counts |

Two of these deserve a note, because they assert properties that would otherwise
fail silently rather than loudly.

**The unwatermarked reference must accuse nobody.** A scoring bug that inflated
everyone's score would still pass every positive tracing test, since the true
recipient would remain top-ranked. Tracing the clean reference catches it.

**The two layers must fail in the documented order.** At 30% corruption the test
asserts both that the Tardos layer still accuses exactly the right recipient
*and* that `exact_id` is `None`. If the identity layer somehow survived, the
documented complementary failure profile would be wrong, and that is worth
knowing either way.

The suite was checked against deliberate regressions rather than assumed useful.
Five mutations were introduced one at a time and all five were caught: removing
the lexicographic sort that makes signatures rotation-invariant (3 failures),
removing the negative-zero normalisation (1), making `carrier_mask` stop
excluding duplicates (1), changing the packing block from 19 bits to 20 (5), and
dropping the penalty branch from the Tardos score (4).

## 8.11 What is not tested

Stated plainly, because absence of a result is easy to mistake for a negative
result.

- **Real slicer and repair tool round trips.** Corruption is modelled as random
  rotation flips, and facet reordering is modelled as a random permutation. Neither
  is a substitute for actually running files through Netfabb, Meshmixer, Cura,
  PrusaSlicer or a CAD re-export and measuring what those tools do. This is the
  most important gap, because it is the only thing that would establish what
  corruption rate is realistic, and therefore whether the identity layer's
  sub-1% tolerance is a real problem or a theoretical one.
- **Vertex requantisation.** Known to break extraction, not measured.
- **A deliberate canonicalisation attack.** A tool that sorts every facet's vertex
  order canonically strips the channel completely. This is an acknowledged
  non-goal, not an untested question.
- **Symmetric parts with heavy geometric duplication.** Experiment 4b uses 50
  artificial duplicates in a 20,480-facet mesh, well under 1%. A real part with
  arrayed or mirrored features could have a much larger duplicate fraction, and
  the capacity effect has not been measured.
- **Scaling past 81,920 facets.** Correspondence signature construction is a
  Python loop and would need vectorising for million-facet meshes.
- **Recipient counts other than 50.** The code length formula covers other values
  of *n*, but the empirical validation of the length constant was run only at
  *n* = 50.
