"""Tardos collusion-resistant fingerprinting code (symmetric-score variant).

References
----------
- G. Tardos, "Optimal probabilistic fingerprint codes", STOC 2003.
  Original construction: code length m = 100 * c^2 * ceil(ln(n/eps1)),
  bias cutoff t = 1/(300c), one-sided score (only y=1 positions scored).
- B. Skoric, S. Katzenbeisser, M. Celik, "Symmetric Tardos fingerprinting
  codes for arbitrary alphabet sizes", Des. Codes Cryptogr. 46 (2008).
  The symmetric score function halves the required length; asymptotically
  m ~ (pi^2 / 2) * c^2 * ln(n/eps1) suffices.

We implement the symmetric score and use A = pi^2 (a 2x safety factor over
the asymptotic constant, far below Tardos's very conservative A = 100).  The
collusion experiments in experiments/ validate this choice empirically.

Conventions: bits are {0,1} int8 arrays; an extracted pirate bit of -1 means
"unreadable/erased" and contributes zero score.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from statistics import NormalDist

import numpy as np

DEFAULT_LENGTH_CONSTANT = math.pi**2


def _rng_from_seed(seed: bytes | int) -> np.random.Generator:
    if isinstance(seed, int):
        seed = seed.to_bytes(16, "big", signed=False)
    digest = hashlib.sha256(seed).digest()
    return np.random.default_rng(np.frombuffer(digest, dtype=np.uint64))


def code_length(
    n_recipients: int,
    max_colluders: int,
    false_accusation_eps: float,
    constant: float = DEFAULT_LENGTH_CONSTANT,
) -> int:
    """Code length m = ceil(A * c^2 * ln(n / eps1)).

    eps1 bounds the probability that any fixed innocent user is accused; the
    ln(n) term Bonferroni-corrects the threshold across all n recipients.
    """
    if n_recipients < 2 or max_colluders < 1:
        raise ValueError("need n >= 2 and c >= 1")
    return math.ceil(
        constant
        * max_colluders**2
        * math.log(n_recipients / false_accusation_eps)
    )


def bias_cutoff(max_colluders: int) -> float:
    """Tardos's cutoff t = 1/(300c) keeping biases away from {0,1}."""
    return 1.0 / (300.0 * max_colluders)


def generate_bias_vector(m: int, seed: bytes | int, max_colluders: int = 8) -> np.ndarray:
    """Per-column biases p_i = sin^2(r_i), r_i ~ U[t', pi/2 - t'], sin^2 t' = t.

    This is the arcsine-like density Tardos prescribes (a Beta(1/2, 1/2)
    truncated to [t, 1-t]).
    """
    t = bias_cutoff(max_colluders)
    t_prime = math.asin(math.sqrt(t))
    rng = _rng_from_seed(seed)
    r = rng.uniform(t_prime, math.pi / 2 - t_prime, size=m)
    return np.sin(r) ** 2


def generate_codeword(bias_vector: np.ndarray, seed: bytes | int) -> np.ndarray:
    """One recipient codeword: independent Bernoulli(p_i) per column."""
    rng = _rng_from_seed(seed)
    return (rng.random(len(bias_vector)) < bias_vector).astype(np.int8)


def accusation_score(
    suspect_bits: np.ndarray,
    codeword: np.ndarray,
    bias_vector: np.ndarray,
) -> float:
    """Symmetric Tardos score of one recipient against the pirate copy.

    Positions where suspect_bits == -1 (erasure) score zero.  For an innocent
    recipient each readable position has mean 0 and variance 1, so the total
    innocent score is approximately N(0, m_readable).
    """
    y = np.asarray(suspect_bits)
    x = np.asarray(codeword)
    p = np.asarray(bias_vector)
    g1 = np.sqrt((1.0 - p) / p)  # reward when codeword bit matches a 1
    g0 = np.sqrt(p / (1.0 - p))  # reward when codeword bit matches a 0
    score = np.where(x == 1, g1, -g0) * (y == 1) + np.where(x == 0, g0, -g1) * (y == 0)
    return float(score.sum())


def accusation_scores_matrix(
    suspect_bits: np.ndarray,
    codewords: np.ndarray,
    bias_vector: np.ndarray,
) -> np.ndarray:
    """Vectorized scores for all recipients at once. codewords: (n, m)."""
    y = np.asarray(suspect_bits)
    x = np.asarray(codewords)
    p = np.asarray(bias_vector)
    g1 = np.sqrt((1.0 - p) / p)
    g0 = np.sqrt(p / (1.0 - p))
    pos = np.where(x == 1, g1, -g0) * (y == 1)
    neg = np.where(x == 0, g0, -g1) * (y == 0)
    return (pos + neg).sum(axis=1)


def accusation_threshold(
    m_readable: int, n_recipients: int, false_accusation_eps: float
) -> float:
    """Gaussian threshold: P[innocent score > Z] <= eps1/n per recipient."""
    z = NormalDist().inv_cdf(1.0 - false_accusation_eps / n_recipients)
    return z * math.sqrt(max(m_readable, 1))


@dataclass
class TardosParams:
    n_recipients: int
    max_colluders: int
    false_accusation_eps: float
    constant: float = DEFAULT_LENGTH_CONSTANT

    @property
    def m(self) -> int:
        return code_length(
            self.n_recipients,
            self.max_colluders,
            self.false_accusation_eps,
            self.constant,
        )
