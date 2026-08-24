"""Fast correctness tests for stlmark.

The experiment suite in experiments/ is the real evidence, but it takes minutes.
This runs in a few seconds and checks the invariants that matter, so a change
that breaks the channel, the payload layout or the scoring fails immediately.

Run:  python tests/test_smoke.py
  or: python -m unittest discover -s tests
"""

import os
import sys
import tempfile
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from stlmark import ecc, embed, pqc, stl_io
from stlmark.correspondence import align_suspect, carrier_mask, match_facets
from stlmark.pipeline import (
    RecipientDB,
    carrier_positions,
    personalize,
    recipient_rotations,
    trace,
)
from stlmark.tardos import (
    TardosParams,
    accusation_score,
    accusation_threshold,
    code_length,
    generate_bias_vector,
    generate_codeword,
)

KEY = b"\x13" * 32
# c=2 needs 4,844 facets, so icosphere_s4 (5,120) fits and keeps the suite fast.
MESH = os.path.join(ROOT, "test_models", "synth_icosphere_s4.stl")
N_RECIPIENTS = 20
EPS = 1e-3
C_MAX = 2


def load_mesh():
    if not os.path.exists(MESH):
        raise unittest.SkipTest(
            f"{MESH} missing; run experiments/gen_meshes.py first"
        )
    return stl_io.read_stl(MESH)


def make_db():
    return RecipientDB(
        master_key=KEY,
        params=TardosParams(N_RECIPIENTS, C_MAX, EPS),
    )


class TestStlIo(unittest.TestCase):
    def test_binary_round_trip_is_byte_exact(self):
        mesh = load_mesh()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "out.stl")
            stl_io.write_stl(mesh, path)
            back = stl_io.read_stl(path)
            self.assertEqual(back.facet_count, mesh.facet_count)
            # Compare raw bit patterns, not float values.
            self.assertTrue(np.array_equal(
                back.vertices.view("<u4"), mesh.vertices.view("<u4")))
            self.assertTrue(np.array_equal(
                back.normals.view("<u4"), mesh.normals.view("<u4")))
            self.assertTrue(np.array_equal(back.attributes, mesh.attributes))
            self.assertEqual(back.header, mesh.header[:80].ljust(80, b"\0"))

    def test_file_length_formula(self):
        mesh = load_mesh()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "out.stl")
            stl_io.write_stl(mesh, path)
            self.assertEqual(os.path.getsize(path), 84 + 50 * mesh.facet_count)

    def test_binary_header_starting_with_solid_is_not_read_as_ascii(self):
        """The length check must win over the 'solid' magic word."""
        mesh = load_mesh()
        mesh = mesh.copy()
        mesh.header = b"solid this is actually binary".ljust(80, b"\0")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "tricky.stl")
            stl_io.write_stl(mesh, path)
            back = stl_io.read_stl(path)
        self.assertEqual(back.facet_count, mesh.facet_count)
        self.assertTrue(np.array_equal(
            back.vertices.view("<u4"), mesh.vertices.view("<u4")))

    def test_truncated_file_raises(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "trunc.stl")
            with open(path, "wb") as fh:
                fh.write(b"\0" * 80)
                fh.write((1000).to_bytes(4, "little"))  # claims 1000 facets
                fh.write(b"\0" * 100)                   # supplies 2
            with self.assertRaises(ValueError):
                stl_io.read_stl(path)


class TestChannel(unittest.TestCase):
    def test_rotation_round_trip(self):
        mesh = load_mesh()
        rng = np.random.default_rng(0)
        rot = rng.integers(0, 3, size=mesh.facet_count).astype(np.int8)
        rotated = embed.apply_rotations(mesh.vertices, rot)
        self.assertTrue(np.array_equal(
            embed.read_rotations(mesh.vertices, rotated), rot))

    def test_rotation_preserves_geometry_bit_exactly(self):
        mesh = load_mesh()
        rng = np.random.default_rng(1)
        rot = rng.integers(0, 3, size=mesh.facet_count).astype(np.int8)
        rotated = embed.apply_rotations(mesh.vertices, rot)
        # Whole-mesh coordinate multiset identical, compared as bit patterns.
        a = np.sort(mesh.vertices.reshape(-1, 3).view("<u4"), axis=0)
        b = np.sort(rotated.reshape(-1, 3).view("<u4"), axis=0)
        self.assertTrue(np.array_equal(a, b))
        # Per-facet vertex set identical, only order differs.
        self.assertTrue(np.array_equal(
            np.sort(mesh.vertices.view("<u4"), axis=1),
            np.sort(rotated.view("<u4"), axis=1)))

    def test_unmatched_facet_reads_as_erasure(self):
        mesh = load_mesh()
        damaged = mesh.vertices.copy()
        damaged[5] = damaged[5] + 1.0  # move a facet
        rot = embed.read_rotations(mesh.vertices, damaged)
        self.assertEqual(rot[5], -1)
        self.assertTrue(np.all(rot[np.arange(len(rot)) != 5] == 0))

    def test_packing_round_trip(self):
        rng = np.random.default_rng(2)
        for n_bits in (1, 18, 19, 20, 100, 6976):
            bits = rng.integers(0, 2, size=n_bits).astype(np.int8)
            trits = embed.bits_to_trits_packed(bits)
            self.assertTrue(np.all((trits >= 0) & (trits <= 2)))
            self.assertEqual(len(trits), embed.n_trits_for_bits(n_bits))
            back = embed.trits_to_bits_packed(trits, n_bits)
            self.assertTrue(np.array_equal(back, bits), f"n_bits={n_bits}")

    def test_capacity_math(self):
        self.assertEqual(embed.capacity_bits(12), 19)      # floor(12*log2 3)
        self.assertEqual(embed.packed_capacity_bits(12), 19)
        self.assertEqual(embed.packed_capacity_bits(11), 0)  # under one block
        self.assertEqual(embed.capacity_bits(20480), 32460)

    def test_keyed_order_depends_on_key(self):
        a = embed.keyed_bit_order(1000, b"key-a")
        b = embed.keyed_bit_order(1000, b"key-b")
        again = embed.keyed_bit_order(1000, b"key-a")
        self.assertTrue(np.array_equal(a, again))       # deterministic
        self.assertFalse(np.array_equal(a, b))         # key-dependent
        self.assertEqual(sorted(a.tolist()), list(range(1000)))  # a permutation

    def test_payload_over_capacity_raises(self):
        mesh = load_mesh()
        too_big = np.zeros(embed.capacity_bits(mesh.facet_count) + 10_000,
                           dtype=np.int8)
        with self.assertRaises(ValueError):
            embed.embed(mesh.vertices, too_big, KEY)

    def test_standalone_channel_example_from_docs(self):
        """The example in docs/07-api.md section 7.3 must work as written."""
        mesh = load_mesh()
        payload = embed.bytes_to_bits(b"arbitrary payload bytes")
        new_vertices, _ = embed.embed(mesh.vertices, payload, b"key",
                                      mode="packed")
        recovered = embed.extract(mesh.vertices, new_vertices, b"key",
                                  n_bits=len(payload), mode="packed")
        self.assertEqual(embed.bits_to_bytes(recovered),
                         b"arbitrary payload bytes")

    def test_direct_mode_rejects_erasure_markers(self):
        mesh = load_mesh()
        bits = np.array([0, 1, -1, 1], dtype=np.int8)
        with self.assertRaises(ValueError):
            embed.embed(mesh.vertices, bits, KEY, mode="direct")


class TestCorrespondence(unittest.TestCase):
    def test_signature_is_rotation_invariant(self):
        """Signatures must not leak the watermark symbol."""
        mesh = load_mesh()
        rng = np.random.default_rng(3)
        rot = rng.integers(0, 3, size=mesh.facet_count).astype(np.int8)
        rotated = embed.apply_rotations(mesh.vertices, rot)
        result = match_facets(mesh.vertices, rotated)
        self.assertEqual(result.matched, mesh.facet_count)
        self.assertEqual(result.unmatched_reference, 0)
        # Rotation-invariance means facet i still maps to itself.
        self.assertTrue(np.array_equal(result.aligned,
                                       np.arange(mesh.facet_count)))

    def test_shuffled_facets_realign(self):
        mesh = load_mesh()
        rng = np.random.default_rng(4)
        perm = rng.permutation(mesh.facet_count)
        aligned, result = align_suspect(mesh.vertices, mesh.vertices[perm])
        self.assertEqual(result.matched, mesh.facet_count)
        self.assertTrue(np.array_equal(aligned.view("<u4"),
                                       mesh.vertices.view("<u4")))

    def test_carrier_mask_excludes_duplicates_and_degenerates(self):
        mesh = load_mesh()
        rng = np.random.default_rng(5)
        dup_idx = rng.choice(mesh.facet_count, size=10, replace=False)
        degen_src = rng.choice(mesh.facet_count, size=4, replace=False)
        degen = np.repeat(mesh.vertices[degen_src][:, :1, :], 3, axis=1)
        dirty = np.concatenate([mesh.vertices, mesh.vertices[dup_idx], degen])
        mask = carrier_mask(dirty)
        # Both members of each duplicate pair, plus every degenerate facet.
        self.assertEqual(int((~mask).sum()), 10 * 2 + 4)
        for i in dup_idx:
            self.assertFalse(mask[i])
        self.assertFalse(mask[-4:].any())

    def test_negative_zero_does_not_split_signatures(self):
        a = np.array([[[0.0, 1.0, 2.0], [3.0, 4.0, 5.0], [6.0, 7.0, 8.0]]],
                     dtype=np.float32)
        b = a.copy()
        b[0, 0, 0] = -0.0
        self.assertEqual(match_facets(a, b).matched, 1)


class TestTardos(unittest.TestCase):
    def test_code_length_scales_with_c_squared(self):
        m2 = code_length(50, 2, 1e-3)
        m4 = code_length(50, 4, 1e-3)
        self.assertEqual(m2, 428)
        self.assertEqual(m4, 1709)
        self.assertAlmostEqual(m4 / m2, 4.0, delta=0.02)

    def test_code_length_rejects_bad_params(self):
        with self.assertRaises(ValueError):
            code_length(1, 2, 1e-3)
        with self.assertRaises(ValueError):
            code_length(50, 0, 1e-3)

    def test_biases_stay_inside_cutoff(self):
        p = generate_bias_vector(5000, b"seed", max_colluders=8)
        t = 1.0 / (300.0 * 8)
        self.assertGreaterEqual(p.min(), t - 1e-9)
        self.assertLessEqual(p.max(), 1.0 - t + 1e-9)

    def test_innocent_score_is_mean_zero_unit_variance(self):
        """The score weights are calibrated so innocent scores are ~N(0, m)."""
        m = 20000
        p = generate_bias_vector(m, b"bias-seed", max_colluders=8)
        guilty = generate_codeword(p, b"guilty")
        innocent = generate_codeword(p, b"innocent")
        s_innocent = accusation_score(guilty, innocent, p)
        s_guilty = accusation_score(guilty, guilty, p)
        # Innocent score within ~4 standard deviations of zero.
        self.assertLess(abs(s_innocent), 4.0 * np.sqrt(m))
        # Guilty score grows linearly in m, so it dwarfs sqrt(m).
        self.assertGreater(s_guilty, 20.0 * np.sqrt(m))

    def test_erasures_contribute_zero_score(self):
        m = 500
        p = generate_bias_vector(m, b"s", max_colluders=8)
        cw = generate_codeword(p, b"r")
        all_erased = np.full(m, -1, dtype=np.int8)
        self.assertEqual(accusation_score(all_erased, cw, p), 0.0)

    def test_threshold_shrinks_as_positions_are_lost(self):
        full = accusation_threshold(6835, 50, 1e-3)
        half = accusation_threshold(6835 // 2, 50, 1e-3)
        self.assertLess(half, full)
        self.assertAlmostEqual(full / half, np.sqrt(2.0), delta=0.01)


class TestEccAndPqc(unittest.TestCase):
    def test_ecc_round_trip_and_correction(self):
        data = bytes(range(256)) * 2
        coded = ecc.encode(data, 0.2)
        self.assertEqual(len(coded), ecc.encoded_length(len(data), 0.2))
        decoded, corrections = ecc.decode(coded, 0.2)
        self.assertEqual(decoded, data)
        self.assertEqual(corrections, 0)
        # Corrupt a few bytes inside the first block's correction budget.
        damaged = bytearray(coded)
        for i in range(5):
            damaged[i * 7] ^= 0xFF
        decoded, corrections = ecc.decode(bytes(damaged), 0.2)
        self.assertEqual(decoded, data)
        self.assertGreaterEqual(corrections, 5)

    def test_ecc_raises_beyond_correction_capacity(self):
        data = b"x" * 100
        coded = bytearray(ecc.encode(data, 0.2))
        for i in range(len(coded)):
            coded[i] ^= 0xFF
        with self.assertRaises(ecc.EccError):
            ecc.decode(bytes(coded), 0.2)

    def test_signature_sign_and_verify(self):
        pk, sk = pqc.generate_keypair()
        msg = b"recipient 17"
        sig = pqc.sign(sk, msg)
        self.assertTrue(pqc.verify(pk, msg, sig))
        self.assertFalse(pqc.verify(pk, b"recipient 18", sig))
        self.assertFalse(pqc.verify(pk, msg, b"\0" * len(sig)))

    def test_signature_backend_is_reported(self):
        info = pqc.info()
        self.assertIn("scheme", info)
        self.assertIsInstance(info["is_pqc"], bool)
        if not info["is_pqc"]:
            self.skipTest(
                f"non-PQC fallback active ({info['scheme']}); "
                "install pqcrypto for a post-quantum run")
        self.assertEqual(pqc.SIGNATURE_SIZE, 666)


class TestPipeline(unittest.TestCase):
    """End-to-end. One RecipientDB shared, since keygen is the slow part."""

    @classmethod
    def setUpClass(cls):
        cls.mesh = load_mesh()
        cls.db = make_db()
        cls.ids = list(range(N_RECIPIENTS))
        if cls.mesh.facet_count < cls.db.facets_required():
            raise unittest.SkipTest("test mesh too small for these params")

    def test_facet_budget_accounting(self):
        db = self.db
        self.assertEqual(db.identity_record_len, 6 + pqc.SIGNATURE_SIZE)
        self.assertEqual(db.identity_coded_len,
                         ecc.encoded_length(db.identity_record_len, 0.2))
        self.assertEqual(db.facets_required(),
                         db.params.m + db.identity_trits)

    def test_personalize_is_distortion_free(self):
        wm = personalize(self.mesh, 3, self.db)
        a = np.sort(self.mesh.vertices.reshape(-1, 3).view("<u4"), axis=0)
        b = np.sort(wm.vertices.reshape(-1, 3).view("<u4"), axis=0)
        self.assertTrue(np.array_equal(a, b))
        self.assertTrue(np.array_equal(
            np.sort(self.mesh.vertices.view("<u4"), axis=1),
            np.sort(wm.vertices.view("<u4"), axis=1)))
        self.assertTrue(np.array_equal(self.mesh.normals, wm.normals))
        self.assertTrue(np.array_equal(self.mesh.attributes, wm.attributes))

    def test_personalize_is_deterministic(self):
        """Falcon signing is randomised; records are cached so this holds."""
        a = personalize(self.mesh, 7, self.db)
        b = personalize(self.mesh, 7, self.db)
        self.assertTrue(np.array_equal(a.vertices.view("<u4"),
                                       b.vertices.view("<u4")))

    def test_recipients_get_different_copies(self):
        a = personalize(self.mesh, 1, self.db)
        b = personalize(self.mesh, 2, self.db)
        self.assertFalse(np.array_equal(a.vertices.view("<u4"),
                                        b.vertices.view("<u4")))

    def test_trace_single_leak_through_disk(self):
        rid = 5
        wm = personalize(self.mesh, rid, self.db)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "leak.stl")
            stl_io.write_stl(wm, path)
            leaked = stl_io.read_stl(path)
        res = trace(leaked, self.mesh, self.db, self.ids)
        self.assertEqual(res.exact_id, rid)
        self.assertTrue(res.signature_valid)
        self.assertEqual(res.accused, [rid])
        self.assertEqual(res.ecc_corrections, 0)
        self.assertEqual(res.readable_tardos_bits, self.db.params.m)
        self.assertGreater(res.scores[rid], res.threshold)

    def test_trace_survives_facet_shuffle(self):
        rid = 11
        wm = personalize(self.mesh, rid, self.db)
        rng = np.random.default_rng(42)
        perm = rng.permutation(wm.facet_count)
        shuffled = stl_io.Mesh(wm.header, wm.normals[perm],
                               wm.vertices[perm], wm.attributes[perm])
        res = trace(shuffled, self.mesh, self.db, self.ids)
        self.assertEqual(res.exact_id, rid)
        self.assertTrue(res.signature_valid)
        self.assertEqual(res.accused, [rid])
        self.assertEqual(res.match.ambiguous_groups, 0)
        self.assertEqual(res.match.unmatched_reference, 0)

    def test_clean_mesh_accuses_nobody(self):
        """The unwatermarked reference must not incriminate anyone."""
        res = trace(self.mesh, self.mesh, self.db, self.ids)
        self.assertEqual(res.accused, [])
        self.assertIsNone(res.exact_id)

    def test_heavy_corruption_keeps_tardos_but_loses_signature(self):
        """The two layers must fail in the documented order."""
        rid = 9
        pos = carrier_positions(self.db, self.mesh.vertices)
        rot = recipient_rotations(self.db, rid, self.mesh.vertices, pos)
        rng = np.random.default_rng(7)
        n_flip = int(0.30 * len(rot))
        idx = rng.choice(len(rot), size=n_flip, replace=False)
        rot[idx] = (rot[idx] + rng.integers(1, 3, size=n_flip)) % 3
        damaged = self.mesh.copy()
        damaged.vertices = embed.apply_rotations(self.mesh.vertices, rot)
        res = trace(damaged, self.mesh, self.db, self.ids)
        self.assertEqual(res.accused, [rid], "Tardos layer must survive 30%")
        self.assertIsNone(res.exact_id, "identity layer must be gone by 30%")

    def test_collusion_accuses_a_true_colluder(self):
        coalition = [2, 13]
        pos = carrier_positions(self.db, self.mesh.vertices)
        rots = np.stack([recipient_rotations(self.db, r, self.mesh.vertices, pos)
                         for r in coalition])
        rng = np.random.default_rng(8)
        pick = rng.integers(0, len(coalition), size=rots.shape[1])
        pirate = rots[pick, np.arange(rots.shape[1])]
        pirated = self.mesh.copy()
        pirated.vertices = embed.apply_rotations(self.mesh.vertices, pirate)
        res = trace(pirated, self.mesh, self.db, self.ids)
        self.assertTrue(set(res.accused) & set(coalition),
                        f"no colluder accused; accused={res.accused}")
        self.assertFalse(set(res.accused) - set(coalition),
                         f"innocent accused; accused={res.accused}")

    def test_too_small_mesh_raises_with_both_counts(self):
        tiny = self.mesh.copy()
        tiny.vertices = tiny.vertices[:100]
        with self.assertRaises(ValueError) as ctx:
            recipient_rotations(self.db, 0, tiny.vertices)
        self.assertIn("carrier facets", str(ctx.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
