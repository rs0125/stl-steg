# 11. Related work

Three research areas feed into this design. Each is well developed on its own, and
each stops short of what an outsourced-manufacturing setting needs.

## 11.1 STL encoding redundancy as a data channel

The observation that STL's encoding leaves room for hidden data is not new. The
format stores each triangle independently, with a normal vector that is derivable
from the vertices, three vertices in a file-chosen order, and a 2-byte attribute
field that essentially nothing reads. All of that is redundancy.

Work in this direction, notably by Yampolskiy and colleagues on additive
manufacturing security, has shown that arbitrary data can be carried in STL files
without altering geometry, and has treated it as both an opportunity (embedding
provenance information) and a threat (smuggling data or malicious payloads through
a manufacturing supply chain).

**What that work establishes.** Distortion-free embedding in STL is possible and
practical. The redundancy is real and there is enough of it to be useful.

**Where it stops.** The identifying information embedded is typically protected by
conventional cryptography, and the schemes are not collusion-resistant. Every
recipient effectively gets the same kind of mark, so two recipients who compare
files can locate and strip it. There is no traitor-tracing structure and no bound
on false accusation.

## 11.2 Collusion-resistant 3D mesh watermarking

There is a substantial literature on watermarking 3D meshes robustly, and some of
it uses fingerprint codes including Tardos codes. The dominant technique is spectral
or transform-domain watermarking: decompose the mesh, perturb coefficients, and
reconstruct. The mark then survives a wide range of geometric attacks including
noise, smoothing, cropping and remeshing, which is far more than the channel used
here survives.

**What that work establishes.** Combining a collusion-resistant fingerprint code
with a 3D mesh carrier is a known and sound approach, and spectral methods give
genuinely strong robustness.

**Where it stops.** These methods modify geometry. That is intrinsic: perturbing
transform coefficients moves vertices, and that is what makes the mark survive
remeshing. For decorative or entertainment content it is the right trade. For a
functional or safety-relevant manufactured part it is disqualifying. A load-bearing
bracket whose surface has been perturbed by a fraction of a millimetre is a
different part, and no amount of "imperceptible" helps when the acceptance criterion
is a dimensional inspection rather than a human eye.

The capacity difference matters too. A spectral channel offers enough capacity that
Tardos code length is rarely the binding constraint. A distortion-free channel
offers 1.585 bits per facet, so code length and signature size become primary design
constraints. That is why capacity accounting runs through this entire design rather
than being a footnote.

## 11.3 Post-quantum traitor tracing

The cryptography literature has traitor-tracing schemes built on post-quantum
assumptions, mostly lattice problems such as Learning With Errors. These are strong
theoretical results with security proofs and, in some constructions, tracing
guarantees far beyond what a fingerprint code gives.

**What that work establishes.** Traitor tracing under post-quantum assumptions is
theoretically settled.

**Where it stops.** These are broadcast-encryption-style constructions. They assume
content is delivered as ciphertext under a scheme where each recipient holds a
distinct decryption key, and tracing works from a captured decoder or key. There is
no file format, no embedding mechanism, no notion of a mesh, and no way to apply
them to a scenario where every recipient must receive plaintext geometry that a
slicer can read directly. In additive manufacturing the recipient needs the actual
STL, so encryption-based tracing does not apply.

## 11.4 What this design does differently

The three threads cover, respectively: how to hide data in STL without distortion,
how to make a mark collusion-resistant, and how to make tracing post-quantum. Each
solves one of the three requirements and none combines them, largely because they
sit in different research communities.

This design puts all three together for the specific case of outsourced additive
manufacturing:

| Requirement | This design | Nearest prior approach |
|---|---|---|
| Zero geometric distortion | Cyclic vertex rotation, verified bit-exact | STL redundancy work, but not collusion-resistant |
| Collusion resistance | Symmetric Tardos code with bounded false accusation | Spectral mesh watermarking with Tardos codes, but geometry-modifying |
| Post-quantum unforgeability | Embedded Falcon-512 signature over ID and codeword hash | Lattice traitor tracing, but no file format or embedding |
| Survives facet reordering | Rotation-invariant geometric signature matching | Not applicable to spectral methods, which do not depend on facet order |

The part that turned out to require actual engineering rather than assembly is the
interaction between the first two. Collusion-resistant codes are usually paired with
high-capacity carriers, so code length is not the binding constraint. A
distortion-free channel gives 1.585 bits per facet, which changes the picture in
several ways:

- Signature size becomes a first-order design constraint. Falcon-512 is chosen over
  ML-DSA specifically because 666 bytes versus 2,420 is the difference between
  needing 4,400 facets and needing 15,300. See
  [05-identity-layer.md](05-identity-layer.md).
- The Tardos segment deliberately wastes 37% of channel capacity, writing one bit
  per facet instead of packing, because per-position independence matters more than
  density for statistical scoring. See
  [03-embedding-channel.md](03-embedding-channel.md).
- The identity segment does the opposite and packs at 99.9% of capacity, with a
  block size chosen to bound how far one damaged facet's effect spreads.
- Facet correspondence has to be solved from scratch. Spectral methods work in a
  transform domain that does not care about facet order, so the problem does not
  arise for them. Here it does, and the duplicate-geometry hazard it creates needed
  a structural fix rather than error-correction headroom.
- The minimum mesh size is a real applicability limit, and one that mechanical CAD
  exports fail. That constraint simply does not appear in the spectral literature.

## 11.5 Primary references

**Fingerprint codes**

- G. Tardos, "Optimal probabilistic fingerprint codes", STOC 2003. The original
  construction, with `m = 100 c^2 ceil(ln(n / eps1))` and bias cutoff
  `t = 1/(300c)`.
- B. Skoric, S. Katzenbeisser, M. Celik, "Symmetric Tardos fingerprinting codes for
  arbitrary alphabet sizes", Designs, Codes and Cryptography 46, 2008. The
  symmetric score used here, asymptotically efficient at `A = pi^2 / 2`.
- D. Boneh, J. Shaw, "Collusion-secure fingerprinting for digital data", IEEE
  Transactions on Information Theory, 1998. Earlier collusion-secure codes and the
  marking assumption.

**Post-quantum signatures**

- P. Fouque, J. Hoffstein, P. Kirchner, V. Lyubashevsky, T. Pornin, T. Prest,
  T. Ricosset, G. Seiler, W. Whyte, Z. Zhang, "Falcon: Fast-Fourier lattice-based
  compact signatures over NTRU", NIST post-quantum cryptography standardisation.
- NIST post-quantum cryptography standardisation process, for the comparative sizes
  of ML-DSA and SLH-DSA used in the signature-scheme comparison.

**Additive manufacturing security and STL redundancy**

- M. Yampolskiy et al., work on security of additive manufacturing and on STL
  encoding redundancies as a data channel.

**Error correction**

- I. Reed, G. Solomon, "Polynomial codes over certain finite fields", 1960.

## 11.6 A note on terminology

The phrase "STL steganography" appears in the repository name and in some of the
prior work, and it is worth being precise about it because the distinction changes
what the system has to defend against.

The embedding *mechanism* is steganographic. Cyclic vertex rotation hides data
inside a cover file with no perceptible trace, which is what a steganographic
channel does.

The *system* is a watermarking scheme, specifically a fingerprinting or
traitor-tracing one. The difference is the threat model. Steganography aims to hide
that a message exists at all, and an adversary who detects the channel has already
partly defeated it. Here we assume the adversary knows the scheme exists and knows
how it works, and we care about whether they can read out whose copy they hold,
forge someone else's mark, or erase the mark without destroying the geometry.
Concealment is not a goal; unremovability and unforgeability are.

The accurate description: a distortion-free steganographic embedding channel used
to implement a collusion-resistant, post-quantum-signed fingerprinting scheme.
Steganography is the how, fingerprinting is the why.
