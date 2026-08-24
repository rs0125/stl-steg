# 10. Threat model and limitations

What the scheme defends against, what it does not, and what is still open.

## 10.1 The setting

A distributor owns a proprietary part design and sends it to *n* recipients, each
of whom needs the real geometry to manufacture. The distributor keeps the master
key, the signing keypair, the reference mesh and the recipient list. Later, a copy
appears somewhere it should not, and the distributor wants to identify the source.

Assumptions granted to the adversary, following Kerckhoffs's principle:

- They know a fingerprinting scheme is in use and know exactly how it works, having
  read this documentation.
- They know their own file completely.
- They can pool files with any number of other recipients.
- They have unlimited compute, including a quantum computer, for forgery attempts.

Assumptions denied to the adversary:

- They do not have the master key, so they cannot compute payload positions, the
  bias vector, or any codeword.
- They do not have the reference mesh, so they cannot determine any facet's
  rotation in absolute terms.
- They do not have the signing secret key.
- They need the geometry to remain manufacturable, which is what gives the marking
  assumption physical force.

## 10.2 Attacks the scheme handles

### Single-source leak

The base case. Forwarding a copy unmodified leaves both layers intact: exact ID
plus a verified signature, and a Tardos score about 13x the threshold. Measured
outcome in [09-results.md](09-results.md) section 9.4.

### Facet reordering

Any tool that rebuilds the mesh may emit facets in a different order. Geometric
signature matching removes file order from consideration entirely. Measured: 100%
of facets re-matched, and results identical to the unpermuted case down to the
score.

### Collusion

Several recipients pool copies, identify positions where they differ, and set those
to whatever they choose. The Tardos code is built for exactly this. Measured: 100%
catch rate up to coalition size 14 against a design bound of 8, with 3 false
accusations in 6,600 trials.

The mechanism is that colluders can only alter positions where they disagree, and
under the biased-codeword construction those are the balanced positions carrying
the least evidence. The heavily biased positions, where the coalition almost
certainly agrees and therefore cannot act, are the ones carrying the most.

### Selective damage to a suspected watermark region

A naive attacker might assume the fingerprint sits in a contiguous region and
damage a portion of the file. Payload positions follow a keyed pseudorandom
permutation over the whole mesh, so there is no such region. Damaging a fraction of
facets removes a proportional fraction of payload, which the Tardos layer tolerates
past 50%.

### Incidental processing damage

Repair tools, slicers and format conversions may disturb vertex ordering on some
facets. Reed-Solomon protects the identity record to about 0.8% facet corruption at
20% parity, and the Tardos layer traces correctly past 50%.

### Forging a copy to frame an innocent recipient

Writing a fake identity record requires signing a message under the distributor's
secret key. Falcon-512 has no known classical or quantum attack. Producing a
plausible Tardos codeword requires the bias vector, which is derived from the
master key.

### Repudiation

A recipient claiming "that is not my copy" faces two independent pieces of
evidence: a Falcon signature over their ID and codeword hash, verifiable by anyone
with the public key, and a Tardos score with a stated false-accusation bound. The
signed message includes the codeword hash specifically so the two corroborate each
other rather than being separable claims.

### Duplicate and degenerate facets

Not an attack so much as a correctness hazard, but it would have been exploitable.
Facets with identical geometry cannot be distinguished by the matcher, so swapping
them would cause crosswise rotation reads. Carrier filtering excludes them from
carrying payload. Verified in experiment 4b.

## 10.3 Attacks the scheme does not handle

Stated plainly. These are scope boundaries, not oversights, but they are real.

### Deliberate canonicalisation

**This is the significant one.** A tool that sorts every facet's vertex list into a
canonical order, for instance rotating each facet so its lexicographically smallest
vertex comes first, erases the entire channel in one pass. The geometry is
untouched, the part prints identically, and every payload symbol is gone.

Such a tool is trivial to write, perhaps twenty lines. There is no defence within
this design, because the defence would require the channel to have some state that
canonicalisation cannot normalise, and the whole premise is that the channel *is*
the ordering.

Three things to say about it honestly.

It is an explicit non-goal of this prototype, which targets incidental processing
and collusion rather than a scheme-aware sanitiser.

The attacker has to know the scheme and choose to run the tool. In a contract
manufacturing setting the recipient is a business partner with a contract, not an
anonymous adversary, and canonicalising a delivered file is a deliberate act.
That is a legal and procedural argument, not a technical one, and it should not be
oversold.

Any distortion-free channel built on encoding redundancy has this property. The
redundancy that makes it distortion-free is exactly the redundancy a normaliser
removes. Avoiding it means giving up distortion-freeness and modifying geometry,
which was the requirement that motivated the whole design. This is a genuine and
probably fundamental trade-off rather than an implementation gap.

### Vertex coordinate requantisation

A tool that rewrites coordinates at reduced precision, say rounding to four
decimals, breaks extraction. Signature matching tolerates rounding at the fifth
decimal so facets still match, but `read_rotations()` uses exact float comparison
and would find no matching rotation, turning the whole payload into erasures.

Partially fixable by making the rotation read tolerance-based, at the risk of
mismatching on nearly-degenerate facets where two vertices are close enough that
the wrong rotation matches within tolerance. Not implemented, not measured.

### Remeshing, decimation, subdivision

Any operation that changes the facet set breaks correspondence. Reference facets
have no counterparts, so everything becomes erasures. This is arguably out of scope
in a different way from the others: remeshing changes the surface, so the output is
no longer the same part, and a recipient who remeshes a functional component has
altered the deliverable.

### Marking assumption violations

A coalition willing to set positions where all its members agree is outside the
model. In this setting they cannot know which facets carry payload, so doing this
means randomising vertex order across the mesh indiscriminately, which is
canonicalisation by a slower route. The marking assumption has physical force here
in a way it does not in, say, video watermarking, but it remains an assumption.

### Attacks on the reference mesh or key material

The scheme provides no protection if the master key, signing secret key or
reference mesh is compromised. With the master key an adversary can read payload
positions, identify the fingerprint, and strip or rewrite it. Key management is out
of scope and this prototype does no key protection at all.

### Traitor tracing with a stolen identity

If recipient A gives their credentials or their whole copy to recipient B and B
leaks it, the scheme correctly identifies A. It identifies the copy, not the
person who moved it. That is inherent to fingerprinting.

## 10.4 Implementation limitations

Distinct from design limitations. These are things about this specific prototype.

**Not production cryptographic software.** No constant-time operations, no secure
memory handling, no key zeroisation, no protection against side channels. It was
written to produce feasibility numbers.

**The Tardos length constant is chosen, not proven.** `A = pi^2` is twice the
asymptotic constant for the symmetric score, validated empirically at *n* = 50 and
coalition sizes to 16. Not a finite-length bound. See
[04-tardos-layer.md](04-tardos-layer.md) section 4.5.

**The keyed permutation is not a cryptographically analysed PRP.** It is numpy's
default generator seeded from an HMAC-SHA256 digest. Adequate for spreading and
reproducibility, not a construction with a security proof.

**`RecipientDB` state is in-process only.** Construction generates a fresh signing
keypair, so rebuilding from the same master key produces a different public key and
will not verify previously embedded signatures. Falcon signing is randomised, so
identity records are cached in memory to keep personalisation deterministic within
one lifetime. Both need real persistence for anything beyond an experiment.

**Correspondence signature construction is a Python loop** with a per-facet sort
and `repr()`. Fine to 80,000 facets, would need vectorising for millions.

**Identity layer packing is not interleaved.** One corrupted facet concentrates its
damage in one 19-bit block and therefore one Reed-Solomon block. Interleaving
packing blocks across Reed-Solomon blocks would spread that damage and raise the
corruption cliff considerably. Not implemented, and probably the highest-value
improvement available.

**Only one parameter set was validated end to end.** *n* = 50, epsilon = 1e-3,
bound 8, 20% parity.

## 10.5 Open questions worth resolving

Roughly in order of how much they would change the picture.

1. **What do real tools actually do to vertex ordering?** Run watermarked files
   through Netfabb, Meshmixer, Cura, PrusaSlicer, Blender and a CAD import-export
   cycle, and measure the resulting facet corruption rate. Everything about the
   identity layer's practical viability hangs on this. If real tools cause under
   0.1% corruption, the sub-1% tolerance is fine. If they cause 5%, the identity
   layer is unusable in practice and only the Tardos layer matters.

2. **Interleave the identity layer packing.** A concrete, self-contained change
   that should move the corruption cliff substantially.

3. **Derive or find a finite-length bound for the symmetric Tardos score** at
   realistic (*n*, *c*, epsilon), replacing the empirically validated constant.

4. **Tolerance-based rotation reading**, to survive coordinate requantisation, with
   care around nearly-degenerate facets.

5. **Behaviour on real symmetric parts.** Measure the duplicate-geometry fraction
   on parts with arrayed or mirrored features and quantify the capacity loss.

6. **Low-poly strategy.** The three real mechanical meshes tested were all too
   small. Options are a distributor-side signature database, a smaller collusion
   bound, or a second carrier channel such as the attribute byte field. Each is a
   different point on the capacity-versus-fragility trade-off and none has been
   evaluated.

7. **Scaling.** Vectorise signature construction and measure on million-facet
   meshes.

## 10.6 What to claim and what not to claim

Since the gap between the two is easy to blur:

**Supported by measurement.** Zero geometric distortion, verified bit-exact.
Immunity to facet reordering. 100% catch rate against coalitions to 14 of 50 under
three attack strategies at these parameters. False accusation rate about 4.5e-4
against a 1e-3 target. Tardos tracing past 50% facet corruption. Sub-second tracing
on a 20,000-facet mesh. A working post-quantum signature embedded in an STL file
with no geometric change.

**Supported by construction but not measured here.** Unforgeability of the identity
record, which rests on Falcon-512's security rather than on anything in this
prototype. The Tardos false-accusation bound in general, as opposed to at the one
parameter set tested.

**Not supported.** Any claim about behaviour under real slicer or repair tool
round trips. Any claim of resistance to a scheme-aware canonicaliser, which
defeats it completely. Any claim that these three collusion strategies represent
the worst case. Any claim of production readiness.
