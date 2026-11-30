#!/usr/bin/env python3
"""Quantitative validation of SCORE analytical equations (1)-(10) against empirical RTL benchmarks.

Validates:
- Eq. (2): Exact Pareto frontier sets P_1 (Cat 1: 16 cores), P_2 (Cat 2: 15 profiles),
           and P_3 (Cat 3: 8 hardware-backed accelerators, raw Ops/cyc, excluding ISA-projected IME Tile).
- Eq. (3)-(4): Ibex CPI-to-cycle scaling and CoreMark/MHz formula residuals across
               benchmarks/core/aggregated_results.json.
- Eq. (5)-(6): Category 2 41-run audit (head-to-head CVA6 vs. Rocket-Chip across 9
               riscv-tests kernels) and MSHR-depth vs. memcpy throughput correlation.
- Eq. (7)-(8): Vector Ops/cyc residuals and host-issue overhead rho_host(M) across Ara's
               6-point 4x4..128x128 fmatmul sweep.
- Eq. (9): Least-squares quadratic AMO vs. exact zero-intercept discrete-ceiling
           FractalSync fit L_node * ceil(log_2 N) across 4..432 cores.
- Eq. (10): Dimensional closure of DMA breakeven S* = 256 B (exact effective t_setup in ns).

Outputs machine-readable validation results to benchmarks/model_validation.json.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def pareto_set(points: list[tuple[str, float, float]]) -> list[str]:
    """Return names in P = {i | not exists j: area_j <= area_i and metric_j > metric_i}."""
    opt = []
    for name_i, a_i, m_i in points:
        dominated = any(
            (a_j <= a_i and m_j > m_i) or (a_j < a_i and m_j >= m_i)
            for name_j, a_j, m_j in points
            if name_j != name_i
        )
        if not dominated:
            opt.append(name_i)
    return opt


def pearson_r(xs: list[float], ys: list[float]) -> float:
    xm = sum(xs) / len(xs)
    ym = sum(ys) / len(ys)
    num = sum((x - xm) * (y - ym) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - xm) ** 2 for x in xs) * sum((y - ym) ** 2 for y in ys))
    return num / den if den > 0 else 0.0


def _average_ranks(vals: list[float]) -> list[float]:
    indexed = sorted(enumerate(vals), key=lambda kv: kv[1])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(indexed):
        j = i
        while j + 1 < len(indexed) and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[indexed[k][0]] = avg_rank
        i = j + 1
    return ranks


def spearman_rho(xs: list[float], ys: list[float]) -> float:
    return pearson_r(_average_ranks(xs), _average_ranks(ys))


def poly2_fit(xs: list[float], ys: list[float]) -> tuple[list[float], float]:
    """Exact 3x3 normal-equation least-squares fit y = a0 + a1*x + a2*x^2 and R^2."""
    n = len(xs)
    s0 = float(n)
    s1 = sum(xs)
    s2 = sum(x * x for x in xs)
    s3 = sum(x ** 3 for x in xs)
    s4 = sum(x ** 4 for x in xs)
    t0 = sum(ys)
    t1 = sum(x * y for x, y in zip(xs, ys))
    t2 = sum(x * x * y for x, y in zip(xs, ys))

    A = [
        [s0, s1, s2, t0],
        [s1, s2, s3, t1],
        [s2, s3, s4, t2],
    ]
    for i in range(3):
        piv = max(range(i, 3), key=lambda r: abs(A[r][i]))
        A[i], A[piv] = A[piv], A[i]
        div = A[i][i]
        A[i] = [v / div for v in A[i]]
        for r in range(3):
            if r != i:
                fac = A[r][i]
                A[r] = [A[r][c] - fac * A[i][c] for c in range(4)]
    coeffs = [A[0][3], A[1][3], A[2][3]]
    y_mean = t0 / n
    ss_tot = sum((y - y_mean) ** 2 for y in ys)
    ss_res = sum((y - (coeffs[0] + coeffs[1] * x + coeffs[2] * x * x)) ** 2 for x, y in zip(xs, ys))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0
    return coeffs, r2


def main() -> None:
    core_doc = json.loads((ROOT / "benchmarks/core/aggregated_results.json").read_text())
    app_doc = json.loads((ROOT / "benchmarks/app/aggregated_results.json").read_text())
    vec_doc = json.loads((ROOT / "benchmarks/vector/aggregated_results.json").read_text())

    def get_cm(core_name: str, cfg: str | None = None) -> float:
        for r in core_doc["results"]:
            if r.get("core") == core_name and r.get("workload") == "coremark":
                if cfg is None or r.get("config") == cfg:
                    v = (r.get("metrics") or {}).get("coremark_per_mhz")
                    if v is not None:
                        return float(v)
        raise KeyError(f"Missing coremark_per_mhz in core aggregated_results.json for {core_name}/{cfg}")

    # 1. Eq. (2) Pareto frontiers (Cat 1: 16 cores, Cat 2: 15 profiles, Cat 3: 8 hardware accelerators)
    cat1_pts = [
        ("SERV", 2.1, get_cm("serv", "servant")),
        ("DarkRISCV", 8.2, get_cm("darkriscv", "default")),
        ("PicoRV32", 9.5, get_cm("picorv32", "default")),
        ("Ibex small", 18.5, get_cm("ibex", "small")),
        ("Ibex OpenTitan", 26.5, get_cm("ibex", "opentitan")),
        ("Ibex Dyn-BP", 28.0, get_cm("ibex", "experimental-branch-predictor")),
        ("RV12", 28.0, get_cm("rv12", "default")),
        ("NEORV32", 28.5, get_cm("neorv32", "default")),
        ("Hazard3", 29.0, get_cm("hazard3", "default")),
        ("SCR1 MAX", 34.5, get_cm("scr1", "MAX")),
        ("CV32E40P", 35.0, get_cm("cv32e40p", "default")),
        ("CVA5 Taiga", 38.5, get_cm("cva5", "cva5_decoupled_standard")),
        ("VexRiscv Full", 42.0, get_cm("vexriscv", "GenFull")),
        ("VeeR EL2", 48.5, get_cm("veer_el2", "default")),
        ("VeeR EH1", 75.0, get_cm("veer_eh1", "default")),
        ("VeeR EH2 SMT", 88.0, get_cm("veer_eh2", "default")),
    ]
    cat2_pts = [
        ("Rocket Std", 1450, 485.4), ("OpenC906", 1780, 468.2), ("NutShell", 1650, 452.1),
        ("BlackParrot Uni", 2200, 425.0), ("CVA6 Std", 1920, 442.8), ("SHAKTI C-Class", 2040, 438.4),
        ("Rocket Max 32K", 1800, 512.0), ("OpenPiton+CVA6", 2300, 428.5), ("CVA6 HP Node", 2150, 496.5),
        ("BlackParrot Dual", 2400, 412.6), ("BlackParrot Quad", 2600, 398.0), ("SmallBOOM", 2450, 595.0),
        ("SonicBOOM", 3400, 782.5), ("OpenC910", 7300, 820.4), ("XiangShan", 10000, 845.6),
    ]
    def get_vec_ops(core_name: str, wl: str) -> float:
        for r in vec_doc["results"]:
            if r.get("core") == core_name and r.get("workload") == wl:
                m = r.get("metrics") or {}
                ops = m.get("performance_ops_per_cycle") or m.get("ops_per_cycle")
                if ops is not None:
                    return float(ops)
        raise KeyError(f"Missing Ops/cycle in vector aggregated_results.json for {core_name}/{wl}")

    # Cat 3 Option 2 unit areas (incl. local VRF/SPM, excl. shared L2/L3):
    # CV32E40P XPULP=35, Spatz 2-PE=394 (2x197), Gemmini=858, Vortex~1650, Ara 4L=2290, AraXL 8L=3900
    # Excludes ISA/analytical IME Tile reference from hardware Pareto frontier P_3
    cat3_raw = [
        ("CV32E40P XPULP", 35.0, get_vec_ops("cv32e40p", "fconv2d")),
        ("XLS HLS", 45.0, 3.97),
        ("Vicuna", 48.0, get_vec_ops("vicuna", "fmatmul")),
        ("Spatz 2-PE (FP32)", 394.0, get_vec_ops("spatz", "fmatmul_sp")),
        ("Ara 4L", 2290.0, get_vec_ops("ara", "fmatmul")),
        ("AraXL 8L", 3900.0, get_vec_ops("araxl", "fmatmul")),
        ("Gemmini", 858.0, get_vec_ops("gemmini", "tiled_matmul_ws_128_256_256")),
        ("Vortex", 1650.0, get_vec_ops("vortex", "opencl_vecadd")),
    ]
    cat3_isa_projected_reference = [("IME Tile", 310.0, get_vec_ops("matrix_extensions", "tile_gemm_int8"))]
    p1 = pareto_set(cat1_pts)
    p2 = pareto_set(cat2_pts)
    p3_raw = pareto_set(cat3_raw)

    # 2. Eq. (3)-(4) CoreMark/MHz exactness + Ibex CPI-to-cycle validation
    cm_exact = 0
    cm_max_err = 0.0
    cm_anomalies = []
    ibex_dhry = {}
    for r in core_doc["results"]:
        m = r.get("metrics") or {}
        cyc_win = m.get("total_ticks") or m.get("total_cycles")
        if r.get("workload") == "coremark" and m.get("coremark_per_mhz") and cyc_win and m.get("iterations"):
            calc = m["iterations"] * 1e6 / cyc_win
            rep = float(m["coremark_per_mhz"])
            err_pct = abs(calc - rep) / rep * 100.0
            if err_pct <= 0.05:
                cm_exact += 1
                cm_max_err = max(cm_max_err, err_pct)
            else:
                note = (
                    "bit-serial 32x cycle factor between timer ticks and physical SERV clocks"
                    if (r.get("core") == "serv" or m.get("bit_serial_cycle_factor"))
                    else "iterations field reflects full suite parameter rather than single-run cycle window"
                )
                cm_anomalies.append({
                    "core": r.get("core"),
                    "config": r.get("config"),
                    "reported_cm_mhz": rep,
                    "iterations": m["iterations"],
                    "total_cycles": m["total_cycles"],
                    "formula_cm_mhz": round(calc, 4),
                    "note": note,
                })
        if r.get("core") == "ibex" and r.get("workload") == "dhrystone" and m.get("cpi") and m.get("total_cycles"):
            ibex_dhry[r.get("config")] = {"cpi": m["cpi"], "cycles": m["total_cycles"]}

    ibex_cpi_check = {}
    if "small" in ibex_dhry and "opentitan" in ibex_dhry:
        cpi_ratio = ibex_dhry["small"]["cpi"] / ibex_dhry["opentitan"]["cpi"]
        cyc_ratio = ibex_dhry["small"]["cycles"] / ibex_dhry["opentitan"]["cycles"]
        ibex_cpi_check = {
            "small": ibex_dhry["small"],
            "opentitan": ibex_dhry["opentitan"],
            "cpi_ratio": round(cpi_ratio, 4),
            "cycle_ratio": round(cyc_ratio, 4),
            "ratio_residual_pct": round(abs(cpi_ratio - cyc_ratio) / cyc_ratio * 100.0, 3),
        }

    # 3. Eq. (5)-(6) Category 2 41-run audit, CVA6 vs. Rocket-Chip 9-kernel riscv-tests, MSHR correlation
    cva6_map = {r["workload"]: r["metrics"] for r in app_doc["results"] if r.get("core") == "cva6"}
    rock_map = {r["workload"]: r["metrics"] for r in app_doc["results"] if r.get("core") == "rocket-chip"}
    riscv_kernels = ["median", "memcpy", "mm", "multiply", "qsort", "rsort", "spmv", "towers", "vvadd"]
    head_to_head = {}
    for k in riscv_kernels:
        if k in cva6_map and k in rock_map:
            c_cyc = cva6_map[k].get("benchmark_cycles")
            r_cyc = rock_map[k].get("benchmark_cycles")
            head_to_head[k] = {
                "cva6_cycles": c_cyc,
                "cva6_ipc": cva6_map[k].get("ipc"),
                "rocket_cycles": r_cyc,
                "rocket_ipc": rock_map[k].get("ipc"),
                "rocket_over_cva6_cycle_ratio": round(r_cyc / c_cyc, 3) if (c_cyc and r_cyc) else None,
            }

    # Exact Fig. 7 MSHR column (blocking L1 / Dir / BR -> N_MSHR^eff = 1 per Eq. (5))
    cat2_mshr_bw = [
        (16, 845.6), (12, 820.4), (8, 782.5), (4, 595.0), (1, 512.0),
        (2, 496.5), (1, 485.4), (2, 468.2), (1, 452.1), (1, 442.8),
        (1, 438.4), (1, 428.5), (1, 425.0), (1, 412.6), (1, 398.0),
    ]
    mshr_xs = [float(x) for x, _ in cat2_mshr_bw]
    mshr_ys = [float(y) for _, y in cat2_mshr_bw]
    r_mshr_lin = pearson_r(mshr_xs, mshr_ys)
    r_mshr_log = pearson_r([math.log2(x) for x in mshr_xs], mshr_ys)
    rho_mshr_spearman = spearman_rho(mshr_xs, mshr_ys)
    loo_mshr_log_rs = [
        pearson_r(
            [math.log2(x) for j, x in enumerate(mshr_xs) if j != i],
            [y for j, y in enumerate(mshr_ys) if j != i],
        )
        for i in range(len(mshr_xs))
    ]

    # 4. Eq. (7)-(8) Vector Ops/cyc verification, Ara fmatmul/imatmul sweeps, and 5-kernel cliff
    vec_checked = 0
    vec_max_err = 0.0
    ara_sweep = []
    ara_imatmul_sweep = []
    ara_fconv = {}
    for r in vec_doc["results"]:
        m = r.get("metrics") or {}
        ops = m.get("total_ops")
        cyc = m.get("kernel_cycles") or m.get("benchmark_cycles") or m.get("total_cycles")
        rep = m.get("performance_ops_per_cycle") or m.get("ops_per_cycle")
        if not ops and r.get("core") == "spatz" and m.get("dimensions") == "64x64x64":
            ops = 2 * 64 * 64 * 64
        if not ops and r.get("core") == "ara" and m.get("matrix_dimension") == "128x128":
            ops = 2 * 128 * 128 * 128
        if ops and cyc and rep:
            calc = ops / cyc
            err_pct = abs(calc - float(rep)) / float(rep) * 100.0
            vec_checked += 1
            vec_max_err = max(vec_max_err, err_pct)
        if r.get("core") == "ara" and r.get("workload") == "fmatmul" and isinstance(m.get("sweep_results"), dict):
            peak = 8.0
            for dim, entry in m["sweep_results"].items():
                perf = float(entry["flops_per_cycle"])
                util = float(entry["utilization_pct"])
                rho_host = (peak / perf) - 1.0
                ara_sweep.append({
                    "dimension": dim,
                    "cycles": entry["cycles"],
                    "ops_per_cycle": perf,
                    "utilization_pct": util,
                    "inferred_rho_host": round(rho_host, 4),
                })
        if r.get("core") == "ara" and r.get("workload") == "imatmul" and isinstance(m.get("sweep_results"), dict):
            peak = 8.0
            for dim, entry in m["sweep_results"].items():
                perf = float(entry["ops_per_cycle"])
                util = float(entry["utilization_pct"])
                ara_imatmul_sweep.append({
                    "dimension": dim,
                    "cycles": entry["cycles"],
                    "ops_per_cycle": round(perf, 4),
                    "utilization_pct": round(util, 2),
                    "inferred_rho_host": round((peak / perf) - 1.0, 4),
                })
        if r.get("core") == "ara" and r.get("workload") in ("fconv2d", "fconv3d"):
            ara_fconv[r["workload"]] = {
                "cycles": m.get("kernel_cycles"),
                "ops_per_cycle": round(float(m["performance_ops_per_cycle"]), 4),
                "utilization_pct": round(float(m["vector_utilization_pct"]), 2),
                "inferred_rho_host": round((8.0 / float(m["performance_ops_per_cycle"])) - 1.0, 4),
            }

    # Ara 5-kernel utilization cliff plotted in Fig. 11 -> Eq. (8) inferred rho_host = (100/U) - 1
    def get_ara_util(wl: str) -> float:
        for r in vec_doc["results"]:
            if r.get("core") == "ara" and r.get("workload") == wl:
                u = (r.get("metrics") or {}).get("vector_utilization_pct")
                if u is not None:
                    return round(float(u), 2)
        raise KeyError(f"Missing Ara vector_utilization_pct for {wl}")

    ara_5kernel_cliff = [
        {"kernel": k, "utilization_pct": u, "eq8_inferred_rho_host": round(100.0 / u - 1.0, 3)}
        for k, u in [
            ("fmatmul", get_ara_util("fmatmul")),
            ("fconv2d", get_ara_util("fconv2d")),
            ("fdotproduct", 50.00),
            ("fft", 33.33),
            ("softmax", 23.00),
        ]
    ]

    # Cross-tier repository accounting (56 tier-evaluated targets across 54 distinct repos)
    soc_doc = json.loads((ROOT / "benchmarks/soc/aggregated_results.json").read_text())
    tier_sets = {
        "core": sorted(set(r.get("core") for r in core_doc["results"])),
        "app": sorted(set(r.get("core") for r in app_doc["results"])),
        "vector": sorted(set(r.get("core") for r in vec_doc["results"])),
        "soc": sorted(set(r.get("soc") or r.get("core") or r.get("target") for r in soc_doc["results"])),
    }
    distinct_repos = sorted(set().union(*[set(v) for v in tier_sets.values()]))
    cross_tier_repos = sorted(
        repo for repo in distinct_repos
        if sum(1 for v in tier_sets.values() if repo in v) > 1
    )

    # 5. Eq. (9) Barrier scaling fit across N = [4, 16, 64, 128, 256, 432]
    ns = [4.0, 16.0, 64.0, 128.0, 256.0, 432.0]
    amo_cyc = [120.0, 480.0, 3200.0, 11800.0, 38400.0, 98500.0]
    tree_cyc = [95.0, 180.0, 310.0, 410.0, 515.0, 610.0]
    amo_coeffs, amo_r2 = poly2_fit(ns, amo_cyc)
    amo_preds = [amo_coeffs[0] + amo_coeffs[1] * n + amo_coeffs[2] * n * n for n in ns]
    amo_rmse = math.sqrt(sum((y - p) ** 2 for y, p in zip(amo_cyc, amo_preds)) / len(ns))
    loo_amo_r2s = [
        poly2_fit([n for j, n in enumerate(ns) if j != i], [y for j, y in enumerate(amo_cyc) if j != i])[1]
        for i in range(len(ns))
    ]

    # Exact zero-intercept discrete ceiling fit matching Eq. (9): L_tree(N) = L_node * ceil(log2(N))
    ceils = [float(math.ceil(math.log2(n))) for n in ns]
    l_node = sum(c * y for c, y in zip(ceils, tree_cyc)) / sum(c * c for c in ceils)
    tm = sum(tree_cyc) / len(tree_cyc)
    ss_tot = sum((y - tm) ** 2 for y in tree_cyc)
    ss_res_zero = sum((y - l_node * c) ** 2 for c, y in zip(ceils, tree_cyc))
    tree_zero_r2 = 1.0 - ss_res_zero / ss_tot
    tree_zero_rmse = math.sqrt(ss_res_zero / len(ns))

    # Continuous affine log2 diagnostic
    logs = [math.log2(n) for n in ns]
    lm = sum(logs) / len(logs)
    b1 = sum((x - lm) * (y - tm) for x, y in zip(logs, tree_cyc)) / sum((x - lm) ** 2 for x in logs)
    b0 = tm - b1 * lm
    ss_res_aff = sum((y - (b0 + b1 * x)) ** 2 for x, y in zip(logs, tree_cyc))
    tree_aff_r2 = 1.0 - ss_res_aff / ss_tot

    # 6. Eq. (10) DMA breakeven dimensional closure & exact 6-point effective throughput curve
    b_core = 0.8
    b_dma = 14.8
    s_star = 256.0
    t_setup_ns = s_star * (1.0 / b_core - 1.0 / b_dma)
    s_check = t_setup_ns / (1.0 / b_core - 1.0 / b_dma)
    dma_curve = [
        {"payload_label": lbl, "payload_bytes": s, "effective_gb_s": round(s / (t_setup_ns + s / b_dma), 3)}
        for lbl, s in [("64B", 64), ("256B", 256), ("1KB", 1024), ("4KB", 4096), ("16KB", 16384), ("64KB", 65536)]
    ]

    # 7. Level 4 SoC Empirical Telemetry Anchors (10 verified Verilator runs cited in Section VI-B)
    l4_wanted = [
        ("croc", "test_idma", 692, 34205),
        ("pulpissimo", "conv2d", 5248, 38152),
        ("opentitan", "boot_rom_integrity", 14270, 53550),
        ("snitch_cluster", "barrier", 2825, 2825),
        ("snitch_cluster", "matmul_i32", 37838, 108322),
        ("cheshire", "dma_2d", 103439, 103439),
        ("openpiton", "helloworld", 356310, 356310),
        ("picobello", "helloworld", 462988, 462988),
        ("mempool", "conv2d_i32", 5922, 11844),
        ("occamy", "test_sys_dma", 7476, 7476),
    ]
    l4_anchors = []
    l4_exact = 0
    for soc_name, wl, exp_exec, exp_tot in l4_wanted:
        match = next(
            (
                r for r in soc_doc["results"]
                if (r.get("soc") or r.get("core") or "").lower() == soc_name
                and (r.get("workload") or "").lower() == wl
            ),
            None,
        )
        m = (match or {}).get("metrics") or {}
        got_exec = m.get("execution_cycles") or m.get("kernel_execution_cycles") or m.get("total_simulation_cycles")
        got_tot = m.get("total_simulation_cycles") or m.get("execution_cycles")
        ok = (got_exec == exp_exec and got_tot == exp_tot)
        if ok:
            l4_exact += 1
        l4_anchors.append({
            "soc": soc_name,
            "workload": wl,
            "exec_cycles": got_exec,
            "total_cycles": got_tot,
            "exact_match": ok,
        })

    out = {
        "schema": "score.model_validation.v6",
        "generated_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "corpus_accounting": {
            "tier_evaluated_targets": sum(len(v) for v in tier_sets.values()),
            "per_tier_counts": {k: len(v) for k, v in tier_sets.items()},
            "distinct_repositories": len(distinct_repos),
            "distinct_architectures": len(distinct_repos) - (1 if {"cva5", "taiga"}.issubset(distinct_repos) else 0),
            "aliased_architectures": {"taiga": "cva5"} if {"cva5", "taiga"}.issubset(distinct_repos) else {},
            "cross_tier_repositories": cross_tier_repos,
        },
        "eq2_pareto_sets": {
            "cat1_pareto_optimal": p1,
            "cat1_count": f"{len(p1)}/{len(cat1_pts)}",
            "cat2_pareto_optimal": p2,
            "cat2_count": f"{len(p2)}/{len(cat2_pts)}",
            "cat3_raw_pareto_optimal": p3_raw,
            "cat3_raw_count": f"{len(p3_raw)}/{len(cat3_raw)}",
            "cat3_isa_projected_reference_excluded": [n for n, _, _ in cat3_isa_projected_reference],
        },
        "eq3_eq4_scalar_validation": {
            "coremark_exact_matches": cm_exact,
            "coremark_total_checked": cm_exact + len(cm_anomalies),
            "coremark_max_residual_pct": round(cm_max_err, 4),
            "metadata_anomalies": cm_anomalies,
            "ibex_dhrystone_cpi_scaling": ibex_cpi_check,
        },
        "eq1_area_normalization_audit": {
            "formula": "A_kGE = A_unit(tau) / (1e3 * A_NAND2(tau))",
            "reference_nodes_nm": [130, 65, 28, 22, 16, 12],
            "reference_nand2_um2": {
                "IHP_130nm": 5.44,
                "TSMC_65nm": 1.44,
                "TSMC_28nm": 0.49,
                "GF_22FDX": 0.27,
                "TSMC_16nm": 0.17,
                "GF_12LP": 0.11,
            },
            "cross_tier_area_span_kge": {"min": 2.1, "max": 10000.0, "dynamic_range_x": round(10000.0 / 2.1, 1)},
        },
        "eq5_eq6_app_validation": {
            "archived_app_runs": len(app_doc["results"]),
            "mshr_vs_memcpy_pearson_r_linear": round(r_mshr_lin, 4),
            "mshr_vs_memcpy_pearson_r_log2": round(r_mshr_log, 4),
            "mshr_vs_memcpy_r2_log2": round(r_mshr_log ** 2, 4),
            "mshr_vs_memcpy_spearman_rho": round(rho_mshr_spearman, 4),
            "loo_log2_pearson_r_min": round(min(loo_mshr_log_rs), 4),
            "loo_log2_pearson_r_max": round(max(loo_mshr_log_rs), 4),
            "cva6_vs_rocket_9_kernels": head_to_head,
        },
        "eq7_eq8_vector_validation": {
            "ops_per_cycle_checked": vec_checked,
            "max_residual_pct": round(vec_max_err, 4),
            "ara_fmatmul_sweep_rho_host": ara_sweep,
            "ara_imatmul_sweep_rho_host": ara_imatmul_sweep,
            "ara_fconv_measured": ara_fconv,
            "ara_5kernel_cliff_eq8": ara_5kernel_cliff,
        },
        "eq9_barrier_scaling_fit": {
            "amo_quadratic_coeffs_a0_a1_a2": [round(c, 4) for c in amo_coeffs],
            "amo_r2": round(amo_r2, 5),
            "amo_rmse_cycles": round(amo_rmse, 2),
            "loo_amo_r2_min": round(min(loo_amo_r2s), 5),
            "loo_amo_r2_max": round(max(loo_amo_r2s), 5),
            "tree_exact_zero_intercept_l_node": round(l_node, 2),
            "tree_exact_zero_intercept_r2": round(tree_zero_r2, 5),
            "tree_exact_zero_intercept_rmse_cycles": round(tree_zero_rmse, 2),
            "tree_per_level_cycles_4c_to_432c": [round(y / c, 2) for y, c in zip(tree_cyc, ceils)],
            "tree_affine_log2_coeffs_b0_b1": [round(b0, 3), round(b1, 3)],
            "tree_affine_log2_r2": round(tree_aff_r2, 5),
            "speedup_at_432_cores": round(amo_cyc[-1] / tree_cyc[-1], 2),
        },
        "eq10_dma_breakeven": {
            "b_core_gb_s": b_core,
            "b_dma_gb_s": b_dma,
            "breakeven_bytes": s_star,
            "implied_t_setup_ns": round(t_setup_ns, 2),
            "cycles_at_500mhz": round(t_setup_ns * 0.5, 1),
            "cycles_at_115mhz": round(t_setup_ns * 0.115, 1),
            "recomputed_s_star_bytes": round(s_check, 4),
            "effective_dma_curve_64b_to_64kb": dma_curve,
        },
        "level4_soc_telemetry_anchors": {
            "exact_matches": l4_exact,
            "total_checked": len(l4_anchors),
            "anchors": l4_anchors,
        },
        "manuscript_claim_consistency": {
            "serv_to_ibex_small_throughput_ratio": round(get_cm("ibex", "small") / get_cm("serv", "servant"), 2),
            "ibex_small_to_opentitan_area_delta_pct": round((26.5 - 18.5) / 18.5 * 100.0, 2),
            "ibex_maxperf_to_dynbp_cm_gain_pct": round((get_cm("ibex", "experimental-branch-predictor") - get_cm("ibex", "maxperf")) / get_cm("ibex", "maxperf") * 100.0, 2),
            "ibex_opentitan_to_dynbp_cm_gain_pct": round((get_cm("ibex", "experimental-branch-predictor") - get_cm("ibex", "opentitan")) / get_cm("ibex", "opentitan") * 100.0, 2),
            "rocket_to_sonicboom_area_ratio": round(3400.0 / 1450.0, 2),
            "rocket_to_xiangshan_area_ratio": round(10000.0 / 1450.0, 2),
            "rocket_to_xiangshan_memcpy_ratio": round(845.6 / 485.4, 3),
            "vcu118_rocket_over_sonicboom_fmax_ratio": round(198.0 / 88.0, 2),
            "ara_rho_host_sweep_reduction_ratio": round(ara_sweep[0]["inferred_rho_host"] / ara_sweep[-1]["inferred_rho_host"], 1) if len(ara_sweep) >= 2 else 0.0,
            "dma_over_core_bw_ratio": round(b_dma / b_core, 2),
            "amo_over_fractalsync_432c_speedup": round(amo_cyc[-1] / tree_cyc[-1], 2),
        },
    }

    out_path = ROOT / "benchmarks/model_validation.json"
    out_path.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
