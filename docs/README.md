# Documentation

Design notes, methodology and results for `stlmark`, a scheme that traces leaked
STL files back to the recipient who leaked them without altering the printed
geometry.

## Where to start

If you are new to the project, read the first three documents in order. They
build up the whole picture from nothing. The rest can be read on demand.

| | Document | What it covers |
|---|---|---|
| 01 | [Background](01-background.md) | The STL format, what watermarking and traitor tracing actually mean, how Tardos codes work, why post-quantum signatures come into it. Assumes no prior knowledge. |
| 02 | [Architecture](02-architecture.md) | How the three layers fit together, the payload layout inside a mesh, the end-to-end data flow, and which module does what. |
| 03 | [The embedding channel](03-embedding-channel.md) | Cyclic vertex rotation, why it is distortion-free, capacity arithmetic, the bit-to-trit packing, keyed spreading, and carrier facet selection. |
| 04 | [The Tardos layer](04-tardos-layer.md) | Bias vectors, codeword generation, the symmetric accusation score, the threshold, and how code length is chosen. |
| 05 | [The identity layer](05-identity-layer.md) | The Falcon-512 signature record, why the signature size dominates the facet budget, and the Reed-Solomon coding around it. |
| 06 | [Facet correspondence](06-correspondence.md) | Re-aligning a suspect mesh whose facet order has changed, geometric signatures, and the duplicate-facet hazard. |
| 07 | [API reference](07-api.md) | Every public function, with types and worked examples. |
| 08 | [Experiments](08-experiments.md) | What each experiment tests, how it is set up, how to reproduce it, and the fast test suite in `tests/`. |
| 09 | [Results](09-results.md) | All measured numbers, with interpretation and the places where the data disagreed with expectations. |
| 10 | [Threat model](10-threat-model.md) | What the scheme defends against, what it does not, and the known open problems. |
| 11 | [Related work](11-related-work.md) | The three research threads this draws on and where each stops. |

## The short version

An STL facet stores three vertices in some order. Rotating that order cyclically
gives the identical triangle with the identical normal, so each facet holds a
free ternary symbol and the geometry never changes. Spread a Tardos
collusion-resistant codeword plus a Falcon-512 signed identity record across
those symbols using a secret key, and you can hand every recipient a
geometrically identical file that still identifies them.

Measured on real and synthetic meshes: zero distortion, a 100% catch rate
against coalitions of up to 14 out of 50 recipients, roughly 4.5e-4 false
accusations, and tracing that survives more than half the facets being
randomised.

## Conventions used throughout

- **Facet** is one STL triangle. **Rotation** is which of the three cyclic
  vertex orders that facet currently stores, written as 0, 1 or 2.
- **Reference mesh** is the original, unwatermarked file. The distributor keeps
  it. Tracing is always relative to it.
- **Recipient** is one party who received a personalised copy. **Coalition** or
  **colluders** are recipients who pooled their copies.
- *n* is the number of recipients, *c* the collusion bound, *m* the Tardos code
  length in bits, *F* the facet count, and epsilon the false-accusation target.
- Bits are `{0, 1}`. A value of `-1` anywhere in an extracted array means the
  position was unreadable, which is treated as an erasure rather than an error.
