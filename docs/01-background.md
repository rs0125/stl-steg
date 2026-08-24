# 01. Background

Everything a reader needs before the design documents make sense. No prior
knowledge of watermarking or cryptography assumed.

## 1.1 The problem

A company designs a proprietary part and does not own a factory. It sends the
part's STL file to five contract manufacturers so they can quote and print.
Some months later the design turns up in a competitor's catalogue, or on a
file-sharing site, or in a batch of counterfeit spares.

The company now has a question it cannot answer: which of the five leaked it?
Every manufacturer received the same bytes, so there is nothing in the leaked
file that points at any of them. Worse, if two manufacturers were working
together they could have compared their files first and stripped out anything
that looked like an identifier.

What the company wants is:

1. Every recipient gets a file that is uniquely identifiable as theirs.
2. The printed part is unaffected. Not "visually indistinguishable", but
   dimensionally and geometrically identical, because these are often functional
   or safety-relevant parts and a modified surface is a modified part.
3. If a leak happens, the source can be named, with a defensible bound on the
   chance of accusing the wrong party.
4. That still works when several recipients collude.
5. Nobody, including a future adversary with a quantum computer, can forge a
   file that frames an innocent recipient.

Requirements 2 and 3 pull against each other, which is what makes this
interesting. The usual way to hide information in a 3D mesh is to nudge vertex
positions slightly. That is exactly what requirement 2 forbids.

## 1.2 The STL file format

STL is the workhorse format for 3D printing. It is deliberately simple: a mesh
is a flat list of triangles with no shared vertex table, no topology, no
materials, and no metadata beyond an 80-byte header.

A binary STL file is:

```
bytes 0..79      header, 80 bytes, arbitrary content
bytes 80..83     uint32 facet count F
then F records of exactly 50 bytes each:
    12 bytes     normal vector, 3 x float32
    36 bytes     three vertices, 9 x float32 in order V0, V1, V2
     2 bytes     "attribute byte count", uint16, almost always zero
```

So a binary STL is exactly `84 + 50 * F` bytes. That fixed layout is useful
later: it lets us detect binary files reliably and guarantee that a watermarked
copy is byte-for-byte the same size as the original.

The important part is the redundancy. Consider a triangle with corners A, B, C.
The file has to store them in *some* order, and several orders describe the same
triangle:

- `(A,B,C)`, `(B,C,A)`, `(C,A,B)` are the three **cyclic rotations**. All three
  describe the same triangle traversed in the same direction, so they have the
  same winding and the same outward normal by the right-hand rule.
- `(A,C,B)`, `(C,B,A)`, `(B,A,C)` are the reversed orders. These describe the
  same three points but traversed the other way, which flips the computed
  normal and therefore flips which side of the triangle is "outside".

Only the first group is safe. The three cyclic rotations are interchangeable
without changing anything a slicer cares about. That gives us three equally
valid states per facet, which is the entire basis of the carrier channel. See
[03-embedding-channel.md](03-embedding-channel.md).

One more format quirk matters. Because there is no shared vertex table, the same
vertex coordinate appears once per facet that touches it, and there is nothing
in the format that says two facets are adjacent. Facets are just a bag of
triangles, informally called a "triangle soup". A tool is free to write them in
any order. This is why extraction needs a facet-matching step
([06-correspondence.md](06-correspondence.md)).

## 1.3 Steganography, watermarking, fingerprinting

These three terms get used loosely, and the distinction determines what the
system has to defend against.

**Steganography** hides the fact that a message exists at all. The adversary is
someone trying to detect the hidden channel, and if they succeed the scheme has
already partly failed. Secrecy of existence is the goal.

**Watermarking** embeds information that identifies the origin of a file. The
adversary knows perfectly well that a mark exists, and is trying to remove it or
forge it. Survival under attack is the goal, not concealment.

**Fingerprinting**, also called **traitor tracing**, is watermarking where every
recipient gets a *different* mark, so the mark identifies not just the owner of
the content but the specific recipient of that specific copy. This adds a threat
the other two do not have: recipients can compare their copies with each other.

This project is fingerprinting. The embedding technique is steganographic in
mechanism, since cyclic vertex rotation genuinely hides data inside a cover file
with no perceptible trace, but the threat model is a watermarking one. We assume
a sophisticated adversary knows the scheme exists and knows how it works. What
they must not be able to do is read out whose copy they hold, forge someone
else's mark, or erase the mark without also destroying the geometry.

That distinction is worth stating precisely, because "steganography" would
suggest we care about undetectability, and we do not. What we care about is
unremovability and unforgeability.

## 1.4 Why independent random codewords fail

The obvious approach: give each recipient a random bitstring, remember who got
which, and look it up later. This falls apart against two colluders.

Suppose Alice and Bob both received copies. They compare their files position by
position. Wherever the two files agree, they learn nothing, and they cannot
change those positions without guessing. But wherever the two files *differ*,
they have found a watermark position with certainty, and they can set it to
whatever they like. With independent random codewords, two colluders expose
roughly half of all watermark positions and can randomise them freely. Three
colluders expose about three quarters. The tracing signal collapses.

This is formalised as the **marking assumption**: a coalition can set a position
to any value it likes if and only if at least two of its members hold different
values there. Positions where the whole coalition agrees are called
*undetectable*, and the coalition must leave them alone, because it has no way
to know whether that position carries watermark data or not, and changing it
risks damaging the file. Every serious collusion-resistant code is designed
against exactly this assumption.

## 1.5 How Tardos codes solve it

Gabor Tardos's 2003 construction is the standard answer, and it is
counterintuitive at first.

The trick is to make the codewords *statistically dependent* across recipients
while keeping them individually unpredictable. Before any codeword is issued,
the distributor generates a secret **bias vector**: one probability `p_j` per bit
position, drawn from a specific arcsine-shaped distribution. Then every
recipient's bit at position *j* is an independent coin flip with that same bias
`p_j`.

So at a position with `p_j = 0.95`, nearly everybody has a 1. At a position with
`p_j = 0.05`, nearly everybody has a 0. The biases themselves stay secret.

Two things follow. First, colluders cannot infer the bias from a handful of
copies, so they cannot tell a heavily-biased position from a balanced one, which
means they cannot tell which positions are safe to attack. Second, and this is
the useful part, the *rarity* of a symbol becomes evidence. If position *j* has
`p_j = 0.02`, meaning almost nobody holds a 1 there, and the leaked file holds a
1 there, then whoever leaked it is very likely one of the few recipients who had
a 1. That single position is strong evidence. A position with `p_j = 0.5` carries
almost no information.

The **accusation score** turns this into arithmetic. For each recipient, walk
every position and add a reward when their codeword bit matches the leaked file's
bit, weighted by how surprising that match is, and subtract a penalty when it
does not. Rare matches are worth a lot; common matches are worth little. Sum
over all positions. An innocent recipient's score is a sum of many independent
mean-zero terms, so it behaves like a Gaussian centred on zero. A guilty
recipient's score grows linearly in the code length. Accuse anyone above a
threshold set from the Gaussian tail.

What Tardos proved is that this works against *any* coalition strategy satisfying
the marking assumption, with a code length of order `c^2 * ln(n / epsilon)` bits,
where *c* is the coalition size you want to survive, *n* the number of
recipients, and epsilon the tolerable probability of accusing a specific innocent
recipient. The `c^2` is what makes collusion resistance expensive: doubling the
coalition you can handle costs four times the code length. Concretely, at 50
recipients and epsilon of 1e-3, the implementation here needs 428 bits for a
coalition of 2 and 6,835 bits for a coalition of 8.

Details of the exact score function and constants used are in
[04-tardos-layer.md](04-tardos-layer.md).

## 1.6 Why post-quantum signatures

The Tardos layer gives a statistical accusation: "recipient 17's score is
4,393 against a threshold of 340". That is strong, but it is an argument about
probability, and it depends on the accuser's own secret bias vector and codeword
database. A sceptical recipient can ask why they should trust records that the
accuser generated and holds privately.

A digital signature closes that gap. If each file carries a record saying "this
copy went to recipient 17", signed with the distributor's private key, then
anyone with the public key can verify it. The distributor cannot have forged it
for a different recipient after the fact without also having produced a valid
signature, and no third party can fabricate one at all.

The reason to use a post-quantum scheme rather than RSA or ECDSA is the time
horizon. Manufacturing IP disputes surface years after a file is distributed, and
a signature is only as good as the assumption that nobody can forge it at the
time the dispute is argued. Shor's algorithm breaks RSA and elliptic-curve
signatures outright once a sufficiently large quantum computer exists. A file
signed today with ECDSA and litigated in 2040 may be worthless. Lattice-based
schemes have no known quantum attack.

We use **Falcon-512**, specifically because of its size. Falcon signatures are
666 bytes in the padded variant. The alternatives are much larger: ML-DSA
(Dilithium) at security level 2 produces about 2,400 bytes, and SPHINCS+ runs
into the tens of kilobytes. Since our carrier channel yields only 1.585 bits per
facet, signature size translates directly into a minimum mesh size, and the
difference between 666 and 2,400 bytes is the difference between needing about
4,400 facets and needing about 15,300. That trade-off is worked through in
[05-identity-layer.md](05-identity-layer.md).

The signature is also *constant-length* in the padded variant, which matters
because the payload layout is computed in advance and needs a fixed-size slot.

## 1.7 Why error correction is needed

An STL file rarely reaches its destination untouched. It gets opened in a repair
tool, run through a slicer, exported again, maybe converted through another
format. Some of these operations preserve the geometry exactly but reorder facets
or rewrite vertex order. Anything that rewrites vertex order damages our
channel.

Reed-Solomon coding lets the identity record survive a modest amount of that
damage. It works over bytes: adding *k* parity bytes per block lets you correct
up to *k/2* corrupted bytes in that block. We add 20% parity by default.

Note that the two payload layers need error correction for completely different
reasons, and get it in completely different ways. The identity record is an exact
byte string, so a single wrong bit ruins the signature verification, and it needs
Reed-Solomon. The Tardos codeword is a statistical object where each bit
contributes independently to a sum, so corrupted bits just weaken the score
slightly and no coding is needed at all. This shows up dramatically in the
measurements: the identity record dies at under 1% facet corruption while the
Tardos layer still works at 50%. See [09-results.md](09-results.md).

## 1.8 Glossary

**Attribute byte count** The 2-byte field at the end of each binary STL facet
record. Almost always zero. We preserve it verbatim.

**Carrier facet** A facet allowed to hold payload. Facets with geometry that is
duplicated elsewhere in the mesh, and fully degenerate facets, are excluded.

**Codeword** One recipient's Tardos bit string, *m* bits long.

**Erasure** A payload position that could not be read at all, as opposed to one
read incorrectly. Erasures are easier to handle: they contribute zero to a
Tardos score rather than negative.

**Facet** One triangle in an STL file.

**Marking assumption** A coalition may only alter positions where at least two
of its members hold different symbols. See 1.4.

**Reference mesh** The original unwatermarked file, retained by the distributor
and required for tracing.

**Rotation** Which of the three cyclic vertex orders a facet stores: 0, 1 or 2.
This is the payload symbol.

**Trit** A base-3 digit. One facet stores one trit.

**Winding** The direction a triangle's vertices are traversed, which determines
which face is outward. Cyclic rotation preserves it; swapping two vertices does
not.
