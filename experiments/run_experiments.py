"""Run all experiments for the STL watermarking prototype and emit
results/results.json + PNG plots + console tables."""

import json
import sys
import time

import numpy as np

sys.path.insert(0, ".")

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from stlmark import ecc, embed, pqc, stl_io, tardos
from stlmark.correspondence import match_facets
from stlmark.pipeline import (
    RecipientDB,
    carrier_positions,
    personalize,
    recipient_rotations,
    trace,
    trace_rotations,
)
from stlmark.tardos import TardosParams

RESULTS = {}
KEY = b"\x13" * 32  # distributor master key (fixed for reproducibility)
N_RECIPIENTS = 50
EPS = 1e-3
C_MAX = 8  # design-time collusion bound for the headline deployment

REAL_MESHES = ["angle_block", "idler_riser", "featuretype", "featuretype_subdiv"]
SYNTH_MESHES = [
    "synth_cube",
    "synth_icosphere_s2",
    "synth_icosphere_s3",
    "synth_torus",
    "synth_icosphere_s4",
    "synth_icosphere_s5",
    "synth_sphere_hires",
]

# --- dataviz palette (light mode) -------------------------------------------
C_BLUE, C_AQUA, C_RED, C_YELLOW = "#2a78d6", "#1baf7a", "#e34948", "#eda100"
INK, INK2, GRID = "#1a1a19", "#5f5e56", "#e5e4de"

plt.rcParams.update({
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "axes.edgecolor": GRID,
    "axes.labelcolor": INK,
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linewidth": 0.8,
    "xtick.color": INK2,
    "ytick.color": INK2,
    "text.color": INK,
    "font.size": 11,
    "axes.titlesize": 12,
    "legend.frameon": False,
    "lines.linewidth": 2.0,
    "lines.markersize": 7,
})


def load(name):
    return stl_io.read_stl(f"test_models/{name}.stl")


def make_db(c_max=C_MAX):
    return RecipientDB(
        master_key=KEY,
        params=TardosParams(N_RECIPIENTS, c_max, EPS),
    )


# =========================================================================
# Experiment 1: capacity table
# =========================================================================
def exp1_capacity():
    print("\n=== Experiment 1: capacity ===")
    dbs = {c: make_db(c) for c in (2, 4, 8)}
    rows = []
    for name in SYNTH_MESHES + REAL_MESHES:
        mesh = load(name)
        F = mesh.facet_count
        row = {
            "mesh": name,
            "facets": F,
            "capacity_bits": embed.capacity_bits(F),
            "packed_capacity_bits": embed.packed_capacity_bits(F),
            "feasible": {
                f"c={c}": F >= db.facets_required() for c, db in dbs.items()
            },
        }
        rows.append(row)
        print(f"{name:24s} F={F:6d} cap={row['capacity_bits']:6d}b "
              + " ".join(f"c={c}:{'Y' if ok else 'n'}"
                         for c, ok in ((c, F >= db.facets_required())
                                       for c, db in dbs.items())))
    budget = {
        f"c={c}": {
            "tardos_bits_m": db.params.m,
            "identity_record_bytes": db.identity_record_len,
            "identity_coded_bytes": db.identity_coded_len,
            "identity_trits": db.identity_trits,
            "facets_required": db.facets_required(),
        }
        for c, db in dbs.items()
    }
    for k, v in budget.items():
        print(f"  {k}: m={v['tardos_bits_m']} id_trits={v['identity_trits']} "
              f"-> min facets {v['facets_required']}")
    RESULTS["capacity"] = {"meshes": rows, "budget": budget,
                           "params": {"n": N_RECIPIENTS, "eps": EPS}}

    # plot: facets required vs c, with mesh sizes as reference lines
    cs = np.arange(2, 13)
    req = [make_db(int(c)).facets_required() for c in cs]
    fig, ax = plt.subplots(figsize=(7.2, 4.6))
    ax.plot(cs, req, color=C_BLUE, marker="o", label="facets required")
    ax.annotate("facets required\n(Tardos + Falcon id + RS)", xy=(cs[-4], req[-4]),
                xytext=(6, -34), textcoords="offset points", color=C_BLUE, fontsize=9)
    for name, style in [("synth_icosphere_s4", "-"), ("featuretype_subdiv", "-"),
                        ("synth_icosphere_s5", "-"), ("synth_sphere_hires", "-")]:
        F = load(name).facet_count
        ax.axhline(F, color=GRID, linewidth=1.2, zorder=0)
        ax.text(12.15, F, f"{name} ({F:,})", va="center", fontsize=8, color=INK2)
    ax.set_xlabel("design collusion bound c")
    ax.set_ylabel("facets")
    ax.set_yscale("log")
    ax.set_title(f"Mesh size needed vs collusion bound  (n={N_RECIPIENTS}, ε={EPS:g})")
    ax.set_xlim(1.6, 12.4)
    fig.savefig("results/capacity.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


# =========================================================================
# Experiment 2: geometric invariance
# =========================================================================
def exp2_invariance():
    print("\n=== Experiment 2: geometric invariance ===")
    db = make_db()
    out = {}
    for name in ["featuretype_subdiv", "synth_icosphere_s5"]:
        ref = load(name)
        checks = []
        for rid in range(5):
            wm = personalize(ref, rid, db)
            # vertex coordinate multiset identical, bit-exact
            a = np.sort(ref.vertices.reshape(-1, 3).view("<u4"), axis=0)
            b = np.sort(wm.vertices.reshape(-1, 3).view("<u4"), axis=0)
            same_vertex_multiset = bool(np.array_equal(a, b))
            # per-facet: same 3 vertices as a set (only order may differ)
            fa = np.sort(ref.vertices.view("<u4"), axis=1)
            fb = np.sort(wm.vertices.view("<u4"), axis=1)
            same_facet_sets = bool(np.array_equal(fa, fb))
            same_normals = bool(np.array_equal(ref.normals, wm.normals))
            same_attrs = bool(np.array_equal(ref.attributes, wm.attributes))
            rot = embed.read_rotations(ref.vertices, wm.vertices)
            changed = int((rot != 0).sum())
            checks.append(dict(
                recipient=rid,
                same_vertex_multiset=same_vertex_multiset,
                same_facet_vertex_sets=same_facet_sets,
                same_normals=same_normals,
                same_attributes=same_attrs,
                facets_rotated=changed,
            ))
        ok = all(all(v for k, v in c.items() if isinstance(v, bool))
                 for c in checks)
        out[name] = {"all_pass": ok, "checks": checks}
        print(f"{name}: all invariance checks pass = {ok}; "
              f"rotated facets per copy ~{checks[0]['facets_rotated']}")
    RESULTS["invariance"] = out


# =========================================================================
# Experiments 3+4: single leak, facet shuffle (full file-level pipeline)
# =========================================================================
def exp3_exp4_single_leak_and_shuffle():
    print("\n=== Experiments 3+4: single leak / facet shuffle ===")
    db = make_db()
    ids = list(range(N_RECIPIENTS))
    out = {}
    for name in ["featuretype_subdiv", "synth_icosphere_s5"]:
        ref = load(name)
        rid = 17
        wm = personalize(ref, rid, db)
        stl_io.write_stl(wm, f"results/leak_{name}_r{rid}.stl")
        leaked = stl_io.read_stl(f"results/leak_{name}_r{rid}.stl")

        t0 = time.time()
        res = trace(leaked, ref, db, ids)
        t_plain = time.time() - t0

        rng = np.random.default_rng(42)
        perm = rng.permutation(leaked.facet_count)
        shuffled = leaked.copy()
        shuffled.vertices = leaked.vertices[perm]
        shuffled.normals = leaked.normals[perm]
        shuffled.attributes = leaked.attributes[perm]
        t0 = time.time()
        res_sh = trace(shuffled, ref, db, ids)
        t_shuf = time.time() - t0

        for tag, r, dt in [("plain", res, t_plain), ("shuffled", res_sh, t_shuf)]:
            print(f"{name} [{tag}]: exact_id={r.exact_id} sig_valid={r.signature_valid} "
                  f"accused={r.accused} thresh={r.threshold:.0f} "
                  f"score[{rid}]={r.scores[rid]:.0f} "
                  f"readable={r.readable_tardos_bits}/{db.params.m} "
                  f"ecc_corr={r.ecc_corrections} ({dt:.1f}s)")
            out[f"{name}/{tag}"] = {
                "true_recipient": rid,
                "exact_id": r.exact_id,
                "signature_valid": r.signature_valid,
                "accused": r.accused,
                "score_true": r.scores[rid],
                "threshold": r.threshold,
                "readable_tardos_bits": r.readable_tardos_bits,
                "ecc_corrections": r.ecc_corrections,
                "trace_seconds": round(dt, 2),
                "match_stats": None if r.match is None else {
                    "matched": r.match.matched,
                    "unmatched_reference": r.match.unmatched_reference,
                    "ambiguous_groups": r.match.ambiguous_groups,
                },
            }
    RESULTS["single_leak_and_shuffle"] = out


# =========================================================================
# Experiment 4b: dirty reference mesh (duplicate + degenerate facets)
# =========================================================================
def exp4b_dirty_mesh():
    """Regression test for the duplicate/degenerate-facet hazard: a reference
    mesh containing 50 exactly-duplicated facets and 20 fully-degenerate
    facets must still personalize and trace exactly, including after a facet
    shuffle (carrier filtering excludes the unsafe facets on both ends)."""
    print("\n=== Experiment 4b: dirty reference mesh ===")
    db = make_db()
    ids = list(range(N_RECIPIENTS))
    ref = load("synth_icosphere_s5")
    rng = np.random.default_rng(5)
    F = ref.facet_count
    dup_idx = rng.choice(F, size=50, replace=False)
    degen_src = rng.choice(F, size=20, replace=False)
    degen = np.repeat(ref.vertices[degen_src][:, :1, :], 3, axis=1)
    dirty = stl_io.Mesh(
        header=ref.header,
        vertices=np.concatenate([ref.vertices, ref.vertices[dup_idx], degen]),
        normals=np.concatenate([ref.normals, ref.normals[dup_idx],
                                ref.normals[degen_src]]),
        attributes=np.concatenate([ref.attributes, ref.attributes[dup_idx],
                                   ref.attributes[degen_src]]),
    )
    pos = carrier_positions(db, dirty.vertices)
    excluded = dirty.facet_count - len(pos)
    print(f"dirty mesh: {dirty.facet_count} facets, "
          f"{excluded} excluded from carrying (expect 50*2 dups + 20 degen = 120)")

    rid = 31
    wm = personalize(dirty, rid, db)
    perm = rng.permutation(wm.facet_count)
    shuffled = stl_io.Mesh(wm.header, wm.normals[perm], wm.vertices[perm],
                           wm.attributes[perm])
    res = trace(shuffled, dirty, db, ids)
    ok = (res.exact_id == rid and res.signature_valid
          and res.accused == [rid] and res.ecc_corrections == 0)
    print(f"dirty+shuffled trace: exact_id={res.exact_id} "
          f"sig_valid={res.signature_valid} accused={res.accused} "
          f"ecc_corr={res.ecc_corrections} readable="
          f"{res.readable_tardos_bits}/{db.params.m} -> {'PASS' if ok else 'FAIL'}")
    RESULTS["dirty_mesh"] = {
        "facets": int(dirty.facet_count),
        "excluded_carriers": int(excluded),
        "true_recipient": rid,
        "exact_id": res.exact_id,
        "signature_valid": res.signature_valid,
        "accused": res.accused,
        "ecc_corrections": res.ecc_corrections,
        "pass": bool(ok),
    }
    assert ok, "dirty-mesh regression test failed"


# =========================================================================
# Experiment 5: collusion
# =========================================================================
def collude(rot_matrix, strategy, rng):
    """rot_matrix: (c, F) colluder rotation vectors -> pirate rotation vector.
    Both strategies respect the marking assumption (undetectable positions,
    where all colluders agree, are untouched)."""
    c, F = rot_matrix.shape
    if strategy == "random":
        pick = rng.integers(0, c, size=F)
        return rot_matrix[pick, np.arange(F)]
    counts = np.stack([(rot_matrix == v).sum(axis=0) for v in range(3)])
    if strategy == "majority":
        counts = counts + rng.random((3, F))  # random tie-break
        return counts.argmax(axis=0).astype(np.int8)
    if strategy == "minority":
        # strongest marking-compliant attack here: pick the RAREST symbol
        # present among the colluders' copies at each facet
        counts = counts.astype(float)
        counts[counts == 0] = np.inf  # may only choose observed symbols
        counts = counts + rng.random((3, F))
        return counts.argmin(axis=0).astype(np.int8)
    raise ValueError(strategy)


def exp5_collusion(n_trials=200):
    print("\n=== Experiment 5: collusion ===")
    db = make_db()
    ids = list(range(N_RECIPIENTS))
    ref = load("synth_icosphere_s5")
    F = ref.facet_count
    pos = carrier_positions(db, ref.vertices)
    all_rots = np.stack([recipient_rotations(db, r, ref.vertices, pos)
                         for r in ids])

    # sanity: one full mesh-level collusion equals rotation-level collusion
    rng = np.random.default_rng(7)
    subset = [3, 11, 29]
    meshes = [personalize(ref, r, db) for r in subset]
    pirate_rot_mesh = np.stack([
        embed.read_rotations(ref.vertices, wm.vertices) for wm in meshes
    ])
    assert np.array_equal(pirate_rot_mesh, all_rots[subset]), \
        "mesh-level and rotation-level colluder copies must agree"
    print("mesh-level == rotation-level colluder copies: verified")

    strategies = ["majority", "random", "minority"]
    cs = list(range(2, 9)) + [10, 12, 14, 16]  # past the design bound c=8
    data = {s: {"catch": [], "false": [], "sig": []} for s in strategies}
    rng = np.random.default_rng(2026)
    for strategy in strategies:
        for c in cs:
            caught = false_acc = sig_ok = 0
            for _ in range(n_trials):
                coalition = rng.choice(N_RECIPIENTS, size=c, replace=False)
                pirate = collude(all_rots[coalition], strategy, rng)
                res = trace_rotations(pirate, db, ids, pos)
                acc = set(res.accused)
                if acc & set(coalition.tolist()):
                    caught += 1
                if acc - set(coalition.tolist()):
                    false_acc += 1
                if res.signature_valid:
                    sig_ok += 1
            data[strategy]["catch"].append(caught / n_trials)
            data[strategy]["false"].append(false_acc / n_trials)
            data[strategy]["sig"].append(sig_ok / n_trials)
            print(f"{strategy:9s} c={c}: catch={caught/n_trials:.3f} "
                  f"false={false_acc/n_trials:.4f} sig_recovered={sig_ok/n_trials:.3f}")
    RESULTS["collusion"] = {"c_values": cs, "n_trials": n_trials,
                            "design_c_max": C_MAX, "data": data}

    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.4), sharex=True)
    for ax, metric, title, ylim in [
        (axes[0], "catch", "Catch rate (≥1 true colluder accused)", (-0.03, 1.03)),
        (axes[1], "false", "False accusation rate (any innocent accused)", None),
    ]:
        ax.axvline(C_MAX, color=GRID, linewidth=1.2, zorder=0)
        ax.text(C_MAX, 1.05 if metric == "catch" else ax.get_ylim()[1],
                " design bound", fontsize=8, color=INK2, va="bottom",
                transform=ax.get_xaxis_transform())
        for strategy, color in [("majority", C_BLUE), ("random", C_AQUA),
                                ("minority", "#4a3aa7")]:
            ax.plot(cs, data[strategy][metric], color=color, marker="o",
                    label=f"{strategy} strategy")
            ax.annotate(f"{strategy}", xy=(cs[-1], data[strategy][metric][-1]),
                        xytext=(6, 0), textcoords="offset points",
                        color=color, fontsize=9, va="center")
        ax.set_xlabel("actual colluders c")
        ax.set_title(title, fontsize=11)
        if ylim:
            ax.set_ylim(*ylim)
        ax.set_xlim(1.5, 17.6)
    axes[0].set_ylabel("rate over trials")
    axes[0].legend(loc="lower left", fontsize=9)
    fig.suptitle(
        f"Collusion tracing  (n={N_RECIPIENTS}, design c≤{C_MAX}, "
        f"ε={EPS:g}, m={db.params.m} bits, {n_trials} trials/point)",
        y=1.02, fontsize=12)
    fig.savefig("results/collusion.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


# =========================================================================
# Experiment 6: corruption robustness
# =========================================================================
def exp6_corruption(n_trials=30):
    print("\n=== Experiment 6: corruption ===")
    db = make_db()
    ids = list(range(N_RECIPIENTS))
    ref = load("synth_icosphere_s5")
    F = ref.facet_count
    db40 = RecipientDB(
        master_key=KEY, params=TardosParams(N_RECIPIENTS, C_MAX, EPS),
        ecc_redundancy=0.4,
    )
    rid = 23
    pos = carrier_positions(db, ref.vertices)  # same key/mesh -> same for db40
    base_rot = recipient_rotations(db, rid, ref.vertices, pos)
    base_rot40 = recipient_rotations(db40, rid, ref.vertices, pos)
    m = db.params.m
    codeword = db.codeword(rid)

    ps = [0.0, 0.002, 0.005, 0.008, 0.01, 0.015, 0.02, 0.03, 0.05,
          0.08, 0.12, 0.20, 0.30, 0.40, 0.50]
    rng = np.random.default_rng(99)
    rows = []
    for p in ps:
        raw_ber = sig_rate = sig40_rate = tardos_rate = exact_rate = 0.0
        for _ in range(n_trials):
            n_flip = int(round(p * F))
            idx = rng.choice(F, size=n_flip, replace=False)
            shift = rng.integers(1, 3, size=n_flip)
            rot = base_rot.copy()
            rot[idx] = (rot[idx] + shift) % 3
            res = trace_rotations(rot, db, ids, pos)
            rot40 = base_rot40.copy()
            rot40[idx] = (rot40[idx] + shift) % 3
            res40 = trace_rotations(rot40, db40, ids, pos)
            # raw Tardos-segment bit error rate (rotation 2 / lost = error)
            got = rot[pos[:m]]
            raw_ber += float((got != codeword).mean())
            sig_rate += res.signature_valid
            sig40_rate += res40.signature_valid
            exact_rate += res.exact_id == rid
            tardos_rate += (rid in res.accused) and (set(res.accused) == {rid})
        rows.append(dict(
            p=p,
            raw_tardos_ber=raw_ber / n_trials,
            sig_recovery_rate=sig_rate / n_trials,
            sig_recovery_rate_rs40=sig40_rate / n_trials,
            exact_id_rate=exact_rate / n_trials,
            tardos_trace_rate=tardos_rate / n_trials,
        ))
        print(f"p={p:5.3f}: raw_ber={rows[-1]['raw_tardos_ber']:.3f} "
              f"sig(20%)={rows[-1]['sig_recovery_rate']:.2f} "
              f"sig(40%)={rows[-1]['sig_recovery_rate_rs40']:.2f} "
              f"tardos={rows[-1]['tardos_trace_rate']:.2f}")
    RESULTS["corruption"] = {"n_trials": n_trials, "rows": rows}

    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.4))
    px = [r["p"] * 100 for r in rows]
    ax = axes[0]
    ax.plot(px, [r["raw_tardos_ber"] * 100 for r in rows], color=C_YELLOW,
            marker="o", label="raw Tardos-segment BER")
    ax.plot([0, 50], [0, 50], color=GRID, linewidth=1.2, zorder=0)
    ax.set_xlabel("corrupted facets p (%)")
    ax.set_ylabel("bit error rate (%)")
    ax.set_title("Channel error vs corruption", fontsize=11)
    ax.legend(loc="upper left", fontsize=9)
    ax = axes[1]
    ax.plot(px, [r["sig_recovery_rate"] for r in rows], color=C_RED, marker="o",
            label="identity layer, RS 20%")
    ax.plot(px, [r["sig_recovery_rate_rs40"] for r in rows], color="#eb6834",
            marker="o", label="identity layer, RS 40%")
    ax.plot(px, [r["tardos_trace_rate"] for r in rows], color=C_BLUE, marker="o",
            label="Tardos layer (exactly the true recipient)")
    ax.set_xscale("symlog", linthresh=1.0)
    ax.set_xlabel("corrupted facets p (%), log scale above 1%")
    ax.set_ylabel("success rate")
    ax.set_ylim(-0.03, 1.06)
    ax.set_title("Tracing success vs corruption", fontsize=11)
    ax.legend(loc="center left", fontsize=9)
    fig.suptitle(
        f"Corruption robustness  (icosphere s5, F={F:,}, {n_trials} trials/point)",
        y=1.02, fontsize=12)
    fig.savefig("results/corruption.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


def main():
    t0 = time.time()
    RESULTS["environment"] = {
        "pqc": pqc.info(),
        "numpy": np.__version__,
    }
    print("PQC backend:", pqc.info())
    exp1_capacity()
    exp2_invariance()
    exp3_exp4_single_leak_and_shuffle()
    exp4b_dirty_mesh()
    exp5_collusion()
    exp6_corruption()
    with open("results/results.json", "w") as fh:
        json.dump(RESULTS, fh, indent=2, default=str)
    print(f"\nAll experiments done in {time.time()-t0:.0f}s "
          f"-> results/results.json")


if __name__ == "__main__":
    main()
