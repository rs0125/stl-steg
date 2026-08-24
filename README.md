# stlmark

A research prototype for tracing leaked 3D-printable STL files back to the
recipient who leaked them, without changing the printed geometry by even one
floating-point bit.

The setting is outsourced manufacturing. A company sends a proprietary part
design to several contract manufacturers. If that file later turns up somewhere
it should not be, the company wants to know which manufacturer it came from,
and it wants an answer that still holds when several manufacturers compare
their copies and merge them to hide the evidence.

`stlmark` gives every recipient a personalised copy of the same STL file. The
copies are geometrically identical (identical vertex coordinates, identical
normals, identical file size), but each one carries a different hidden
fingerprint. Given any leaked copy, the tool names the source.

## How it works in one page

The scheme has three parts, each solving a different problem.

**1. A distortion-free carrier channel.** An STL facet lists three vertices.
Rotating that list cyclically, `(V0,V1,V2)` to `(V1,V2,V0)` to `(V2,V0,V1)`,
describes the exact same triangle with the same winding and the same outward
normal. So each facet carries a free ternary symbol worth log2(3) = 1.585 bits,
and no coordinate is ever modified. Every slicer, printer and inspection tool
sees byte-identical geometry. Symbol positions are spread across the whole mesh
by a keyed pseudorandom permutation, so the fingerprint has no localised region
that could be cut out.

**2. A collusion-resistant fingerprint code.** Handing out independent random
codewords fails as soon as two recipients compare files: wherever their copies
differ, they know they are looking at watermark positions and can scramble them.
Tardos codes solve this. Each bit position gets a secret bias, and every
recipient's bit at that position is drawn from that shared bias. The resulting
statistics let the tracer compute an accusation score per recipient with a
provable bound on the chance of accusing someone innocent, even when a coalition
combines its copies adversarially.

**3. A post-quantum identity record.** The Tardos layer gives a statistical
accusation. For the common case of a single-source leak, the file also carries
an explicit record: the recipient ID plus a Falcon-512 signature over that ID
and the codeword hash, protected by Reed-Solomon coding. That record is exact
and non-repudiable, and the signature stays unforgeable against an attacker with
a quantum computer. Collusion destroys this record by design, which is fine,
because that is the case the Tardos layer handles.

Tracing runs both layers. If the identity record survives, you get an exact ID
with a verified signature. If it does not, the Tardos scores still name the
culprit.

## What the measurements show

Full details in [docs/09-results.md](docs/09-results.md). Headline numbers, all
at 50 recipients and a false-accusation target of 1e-3:

| Property | Measured |
|---|---|
| Geometric distortion | Zero, verified bit-exact on the float32 patterns |
| Smallest usable mesh | ~4,850 facets at collusion bound 2; ~11,250 at bound 8 |
| Collusion traced | 100% catch rate up to 14 colluders out of 50, against a design bound of 8 |
| False accusations | 3 events in 6,600 collusion trials, about 4.5e-4 |
| Facet reordering by a repair tool | No effect, 100% of facets re-matched |
| Corruption tolerated by the Tardos layer | Over 50% of facets randomised |
| Corruption tolerated by the identity record | About 0.8% of facets at 20% Reed-Solomon parity |
| Trace time on a 20k-facet mesh | Under one second |

## Install

Python 3.11 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

The pins in `requirements.txt` are the versions used for the documented run, so
the published numbers reproduce. Relax them if you only want the library.

`pqcrypto` supplies the Falcon-512 signatures through PQClean bindings. If it
will not build on your platform, `stlmark/pqc.py` falls back to
`liboqs-python`, and then to Ed25519 as a clearly flagged classical stand-in.
Check which one loaded with `python -c "from stlmark import pqc;
print(pqc.info())"`. `trimesh` is only used to synthesise test meshes and never
touches the watermarking path.

## Quickstart

```python
from stlmark import stl_io
from stlmark.pipeline import RecipientDB, personalize, trace
from stlmark.tardos import TardosParams

reference = stl_io.read_stl("test_models/synth_icosphere_s5.stl")

db = RecipientDB(
    master_key=b"a 32-byte distributor secret ...",
    params=TardosParams(n_recipients=50, max_colluders=8,
                        false_accusation_eps=1e-3),
)

# Hand each manufacturer their own copy.
for rid in range(50):
    stl_io.write_stl(personalize(reference, rid, db), f"out/part_{rid}.stl")

# A copy shows up somewhere it should not.
suspect = stl_io.read_stl("out/part_17.stl")
result = trace(suspect, reference, db, recipient_ids=list(range(50)))

print(result.exact_id)          # 17
print(result.signature_valid)   # True
print(result.accused)           # [17]
```

Keep the `RecipientDB` state (master key and signing keypair) and the original
reference mesh. Both are needed to trace, and the master key is what stops
anyone else from reading or rewriting the fingerprint.

## Tests

```bash
.venv/bin/python tests/test_smoke.py
```

37 tests, under two seconds. Covers lossless STL round-tripping, the rotation
channel, bit-to-trit packing, correspondence matching, carrier filtering, the
Tardos score calibration, Reed-Solomon, signing, and end-to-end tracing
including facet shuffling, 30% corruption and a two-recipient collusion. Run this
before the experiment suite; it catches most breakage in a fraction of the time.

## Reproducing the experiments

```bash
bash experiments/fetch_models.sh          # real STLs from the trimesh repo
.venv/bin/python experiments/gen_meshes.py    # synthetic meshes, 12 to 81,920 facets
.venv/bin/python experiments/run_experiments.py
```

The run takes a few minutes and writes `results/results.json` plus three plots
into `results/`. It covers capacity, geometric invariance, single-leak tracing,
facet-shuffle robustness, a deliberately unclean reference mesh, 6,600 collusion
trials across three attack strategies, and a corruption sweep.

## Repository layout

```
stlmark/
  stl_io.py          binary STL reader and writer that preserves facet and vertex order
  embed.py           rotation channel, keyed spreading, bit-to-trit packing
  tardos.py          bias vectors, codewords, symmetric accusation score, code length
  pqc.py             Falcon-512 signatures with documented fallbacks
  ecc.py             Reed-Solomon wrapper
  correspondence.py  matching suspect facets back to the reference mesh
  pipeline.py        personalize() and trace(), payload layout, distributor state
experiments/
  fetch_models.sh    download the real test STLs
  gen_meshes.py      synthesise test meshes at controlled facet counts
  run_experiments.py all experiments, writes results/
  replot_collusion.py  redraw the collusion figure from saved results
tests/
  test_smoke.py      fast correctness suite, no extra dependencies
docs/                design and methodology documentation
test_models/         real and synthetic STL inputs
results/             experiment outputs, plots, example watermarked files
report.md            the original run report
requirements.txt     pinned versions matching the documented run
```

## Documentation

Start at [docs/README.md](docs/README.md). It covers the background a new reader
needs, the design of each layer, the API, the experimental methodology, the
results, the threat model, and how this relates to existing work.

## Scope and caveats

This is a feasibility prototype, not production cryptographic software. The
things worth knowing before you rely on any of it:

- The Tardos code length uses a constant of pi squared, which is twice the
  asymptotic constant for the symmetric score rather than a proven finite-length
  bound. It was validated empirically at 50 recipients and up to 16 colluders,
  but a deployment should re-derive it for its own parameters.
- The threat model covers incidental mesh processing and collusion under the
  marking assumption. A tool that deliberately canonicalises every facet's
  vertex order will erase the channel. That is an explicit non-goal, discussed
  in [docs/10-threat-model.md](docs/10-threat-model.md).
- Facet matching tolerates reordering but not vertex requantisation. A repair
  tool that rounds coordinates would break extraction.
- The scheme needs meshes in the ten-thousand-facet range. Low-poly mechanical
  parts do not have enough facets to carry an embedded Falcon signature.

## References

- G. Tardos, "Optimal probabilistic fingerprint codes", STOC 2003.
- B. Skoric, S. Katzenbeisser, M. Celik, "Symmetric Tardos fingerprinting codes
  for arbitrary alphabet sizes", Designs, Codes and Cryptography 46, 2008.
- P. Fouque et al., "Falcon: Fast-Fourier lattice-based compact signatures over
  NTRU", NIST post-quantum cryptography standardisation.
- M. Yampolskiy et al., work on STL encoding redundancies as a data channel.
