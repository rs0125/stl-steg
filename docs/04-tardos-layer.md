# 04. The Tardos layer

Implemented in `stlmark/tardos.py`. This is the layer that survives collusion.

Read [01-background.md](01-background.md) section 1.5 first if the idea of a
Tardos code is unfamiliar.

## 4.1 The bias vector

Everything starts with a secret vector of *m* probabilities, one per codeword
position. Tardos prescribes drawing them from an arcsine-shaped density,
truncated away from 0 and 1:

```python
def bias_cutoff(max_colluders):
    return 1.0 / (300.0 * max_colluders)

def generate_bias_vector(m, seed, max_colluders=8):
    t = bias_cutoff(max_colluders)
    t_prime = math.asin(math.sqrt(t))
    rng = _rng_from_seed(seed)
    r = rng.uniform(t_prime, math.pi / 2 - t_prime, size=m)
    return np.sin(r) ** 2
```

Sampling `r` uniformly and taking `sin^2(r)` produces the arcsine distribution,
which is Beta(1/2, 1/2). Its density piles up near 0 and near 1, which is the
point: most positions are heavily biased, so most positions are ones where an
unusual symbol is strong evidence.

The truncation at `t = 1/(300c)` is Tardos's, and it is there to keep the score
weights finite. The score weight at a position with bias *p* involves
`sqrt((1-p)/p)`, which diverges as *p* approaches zero. Cutting off at *t* bounds
the maximum contribution any single position can make, which is what stops one
extreme position from dominating the sum and breaking the Gaussian approximation
the threshold relies on. The cutoff tightens as *c* grows, because larger
coalitions need more positions and therefore tighter control on the tail.

The bias vector is a *secret*. If colluders knew it, they would know which
positions carry the most evidence and could concentrate their attack there.

## 4.2 Codewords

Each recipient's codeword is independent Bernoulli draws against the shared
biases:

```python
def generate_codeword(bias_vector, seed):
    rng = _rng_from_seed(seed)
    return (rng.random(len(bias_vector)) < bias_vector).astype(np.int8)
```

The seed comes from the master key and the recipient ID:

```python
seed = hmac.new(master_key, b"codeword|%d" % recipient_id, hashlib.sha256).digest()
```

So codewords are deterministic given the master key, and there is no per-recipient
state to store. Re-deriving recipient 17's codeword years later needs only the
master key and the number 17.

The structure to notice: codewords are independent *across recipients* at a given
position, but they share that position's bias. Two recipients agree at a position
with `p = 0.98` with probability about 0.96, and at a position with `p = 0.5` with
probability 0.5. Under the marking assumption, coalitions can only alter positions
where they disagree, and those are precisely the balanced positions where the
evidence per position is weakest. The heavily biased positions, where a coalition
almost certainly agrees, are the ones they cannot touch, and those are exactly the
positions carrying the most evidence. That is the whole mechanism.

## 4.3 The symmetric accusation score

Tardos's original 2003 score is one-sided: it only looks at positions where the
pirate copy holds a 1. Skoric, Katzenbeisser and Celik showed in 2008 that
scoring both symbols roughly halves the required code length. We use the symmetric
version:

```python
g1 = np.sqrt((1.0 - p) / p)    # weight when the codeword bit matches a 1
g0 = np.sqrt(p / (1.0 - p))    # weight when the codeword bit matches a 0

score = (np.where(x == 1,  g1, -g0) * (y == 1)
       + np.where(x == 0,  g0, -g1) * (y == 0))
```

where `x` is the recipient's codeword and `y` the bits read from the suspect file.
Reading the four cases:

| Suspect bit | Recipient bit | Contribution | Reading |
|---|---|---|---|
| 1 | 1 | `+sqrt((1-p)/p)` | Match. Large when *p* is small, since holding a rare 1 is incriminating. |
| 1 | 0 | `-sqrt(p/(1-p))` | Mismatch. The penalty is large when *p* is large, since almost everyone had a 1 and this recipient did not. |
| 0 | 0 | `+sqrt(p/(1-p))` | Match. Large when *p* is large, since holding a rare 0 is incriminating. |
| 0 | 1 | `-sqrt((1-p)/p)` | Mismatch, mirror of the second case. |

Positions where the suspect bit is `-1` (unreadable) contribute exactly zero,
since both indicator terms are false. This is the erasure handling: an unreadable
position is neither evidence for nor against anybody, and the threshold adjusts
for the reduced number of readable positions.

The weights are calibrated so that for an innocent recipient, whose codeword bit
is an independent Bernoulli(*p*) draw, each readable position contributes mean 0
and variance 1. Verifying the mean at a position where the suspect holds a 1:

```
E[contribution] = p * sqrt((1-p)/p) - (1-p) * sqrt(p/(1-p))
                = sqrt(p(1-p)) - sqrt(p(1-p))
                = 0
```

So an innocent recipient's total score over `m_readable` positions is
approximately Normal(0, `m_readable`). A guilty recipient's score grows linearly
in *m*, because at every position they contributed to, the suspect's bit
correlates with theirs. That linear-versus-square-root gap is what makes the
scheme work, and it widens as *m* grows.

`accusation_scores_matrix()` computes all *n* recipients at once against an
`(n, m)` codeword array, which is what makes 6,600 collusion trials feasible.

## 4.4 The threshold

```python
def accusation_threshold(m_readable, n_recipients, false_accusation_eps):
    z = NormalDist().inv_cdf(1.0 - false_accusation_eps / n_recipients)
    return z * math.sqrt(max(m_readable, 1))
```

Two things are happening. The `sqrt(m_readable)` factor is the standard deviation
of an innocent score, so the threshold is stated in units of innocent-score
standard deviations. The `eps / n` inside the inverse CDF is a Bonferroni
correction: we test *n* recipients, so to keep the probability that *any* innocent
recipient is accused below epsilon, each individual test must be at `eps / n`.

Using `m_readable` rather than *m* is what makes the threshold adapt to damage.
If half the payload facets are unreadable, the innocent score distribution
narrows to Normal(0, m/2), and the threshold drops accordingly rather than staying
at a level calibrated for undamaged data. That is why the corruption experiment
shows exact tracing all the way to 50% facet corruption: the threshold tracks the
signal loss.

At the headline parameters (n=50, epsilon=1e-3, m=6,835 all readable) the
threshold is 339.6, and the true recipient of an unmodified copy scores 4,392.8.
A margin of about 13x.

## 4.5 Code length

```python
DEFAULT_LENGTH_CONSTANT = math.pi ** 2

def code_length(n_recipients, max_colluders, false_accusation_eps, constant=DEFAULT_LENGTH_CONSTANT):
    return math.ceil(constant * max_colluders**2
                     * math.log(n_recipients / false_accusation_eps))
```

So `m = ceil(A * c^2 * ln(n / eps))`.

The choice of *A* deserves a straight explanation, because it is the one place in
the implementation where a value is chosen rather than derived.

- Tardos's original paper uses **A = 100**. That constant is provably correct but
  known to be very conservative, chosen for proof convenience rather than
  tightness.
- The symmetric score of Skoric et al. is asymptotically efficient at
  **A = pi^2 / 2**, about 4.93. That is an asymptotic result, valid as *c* grows
  large, not a finite-length guarantee.
- This implementation uses **A = pi^2**, about 9.87. That is 2x the asymptotic
  constant, giving a safety margin for finite *c*, and about 10x below Tardos's
  conservative value.

That choice is not a proven finite-length bound, and it should not be presented
as one. It was instead validated empirically: the collusion experiment sweeps
coalition sizes from 2 to 16 against a design bound of 8, across three attack
strategies, 200 trials each. The catch rate is 100% at every coalition size up to
14, first misses appear only at 16 (twice the design bound), and the measured
false-accusation rate is about 4.5e-4 against a design target of 1e-3. So the
constant holds with margin at these parameters, and there is arguably room to
tighten it.

The honest statement for a deployment: either use a published finite-length bound
for the symmetric Tardos score, or re-run this validation at the target
(n, c, epsilon). Do not carry A = pi^2 across to different parameters on the
strength of these measurements alone.

Resulting code lengths at n=50, epsilon=1e-3:

| c | m (bits) | Note |
|---|---|---|
| 2 | 428 | |
| 4 | 1,709 | 4x the c=2 length, as the c^2 term predicts |
| 8 | 6,835 | |
| 12 | 15,378 | |
| 16 | 27,338 | |

The `c^2` growth is the dominant practical constraint. Since one codeword bit
costs one facet, tolerating a coalition of 16 rather than 8 costs 20,000 extra
facets.

## 4.6 What the layer does not do

It does not identify *all* colluders. The Tardos guarantee is that at least one
member of the coalition is accused, with bounded false-accusation probability.
In practice the experiments here often accuse exactly the full coalition, but that
is not what is guaranteed and should not be relied on.

It does not give cryptographic proof. A Tardos accusation is a statistical
argument computed from the accuser's own secret bias vector and codeword
database. It is strong, and the false-accusation bound is real, but it is not
publicly verifiable the way a signature is. That gap is what the identity layer
exists to fill; see [05-identity-layer.md](05-identity-layer.md).

It does not survive an attacker who violates the marking assumption. A coalition
willing to alter positions where all members agree, accepting whatever damage
that does to the file, is outside the model. In our setting that damage would be
geometric corruption of the part, so the assumption has physical teeth, but it is
still an assumption.
