#!/usr/bin/env python3
"""Generate publication-quality V0.2 validation charts from benchmarks/results/v0.2/v02_summary.json."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SUMMARY_PATH = ROOT / "benchmarks" / "results" / "v0.2" / "v02_summary.json"
CHARTS_DIR = ROOT / "benchmarks" / "results" / "v0.2" / "charts"
CHARTS_DIR.mkdir(parents=True, exist_ok=True)

SHORT_LABELS = [
    "Renault\n(Auto)",
    "Prusa\n(E-com)",
    "Cloudflare\nBlog",
    "BBC\nNews",
    "Siemens\nAbout",
    "Apple\nMBA",
    "CF Workers\nDocs",
    "MIT\nOCW",
    "DigitalOcean\nPricing",
    "arXiv\nPDF (33p)",
]


def main() -> int:
    data = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    sites = data["sites"]
    agg = data["aggregate"]

    plt.rcParams.update({
        "font.size": 9.5,
        "axes.titlesize": 11.5,
        "axes.titleweight": "bold",
        "axes.grid": True,
        "grid.alpha": 0.25,
    })

    # Chart 1: Wire Bytes (5x Mean) — Normal Parity vs ARO Cold vs ARO Warm vs ARO 304
    x = np.arange(len(sites))
    w = 0.20
    np_kb = [s["stats"]["normal_parity"]["wire_bytes"]["mean"] / 1024.0 for s in sites]
    ac_kb = [s["stats"]["aro_cold"]["wire_bytes"]["mean"] / 1024.0 for s in sites]
    aw_kb = [s["stats"]["aro_warm"]["wire_bytes"]["mean"] / 1024.0 for s in sites]
    ar_kb = [s["stats"]["aro_revalidate"]["wire_bytes"]["mean"] / 1024.0 for s in sites]

    fig, ax = plt.subplots(figsize=(13, 5.4), dpi=160)
    ax.bar(x - 1.5 * w, np_kb, w, label="Normal Parity (Cold)", color="#64748b")
    ax.bar(x - 0.5 * w, ac_kb, w, label="ARO V0.2 (Cold)", color="#2563eb")
    ax.bar(x + 0.5 * w, aw_kb, w, label="ARO V0.2 (Warm Local Cache)", color="#10b981")
    ax.bar(x + 1.5 * w, ar_kb, w, label="ARO V0.2 (HTTP 304 Revalidate)", color="#f59e0b")
    ax.set_xticks(x)
    ax.set_xticklabels(SHORT_LABELS)
    ax.set_ylabel("Network Wire Transfer (KB, 5-trial mean)")
    ax.set_title(
        "V0.2 Network Wire Transfer Across 10 Sites (5× Trials) — Cold vs. Warm Cache vs. HTTP 304\n"
        f"10-Site Total vs. Normal Parity: Cold -6.3% | Warm -70.7% | 304 Revalidate -60.7%"
    )
    ax.legend(loc="upper left", frameon=True)
    fig.tight_layout()
    fig.savefig(CHARTS_DIR / "01_v02_cold_vs_warm_wire_bytes.png")
    plt.close(fig)

    # Chart 2: Resource Footprint (Pipeline Wall Time, CPU Time, Peak Python Heap Memory)
    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.6), dpi=160)
    t10 = agg["ten_site_totals_across_trials"]

    modes = ["Normal\nParity", "ARO\nCold", "ARO\nWarm"]
    colors = ["#64748b", "#2563eb", "#10b981"]

    # Panel A: Pipeline Wall Time (s)
    wall_vals = [
        t10["normal_parity"]["pipeline_ms"]["mean"] / 1000.0,
        t10["aro_cold"]["pipeline_ms"]["mean"] / 1000.0,
        t10["aro_warm"]["pipeline_ms"]["mean"] / 1000.0,
    ]
    wall_err = [
        [wall_vals[0] - t10["normal_parity"]["pipeline_ms"]["min"] / 1000.0,
         wall_vals[1] - t10["aro_cold"]["pipeline_ms"]["min"] / 1000.0,
         wall_vals[2] - t10["aro_warm"]["pipeline_ms"]["min"] / 1000.0],
        [t10["normal_parity"]["pipeline_ms"]["max"] / 1000.0 - wall_vals[0],
         t10["aro_cold"]["pipeline_ms"]["max"] / 1000.0 - wall_vals[1],
         t10["aro_warm"]["pipeline_ms"]["max"] / 1000.0 - wall_vals[2]],
    ]
    axes[0].bar(modes, wall_vals, color=colors, yerr=wall_err, capsize=5)
    axes[0].set_ylabel("Seconds (10-site total)")
    axes[0].set_title("Pipeline Wall Time\n(mean ± min/max)")
    for i, v in enumerate(wall_vals):
        axes[0].text(i, v + 1.1, f"{v:.1f}s", ha="center", fontweight="bold")
    axes[0].set_ylim(0, max(wall_vals) * 1.32)

    # Panel B: CPU Time (s)
    cpu_vals = [
        t10["normal_parity"]["cpu_time_ms"]["mean"] / 1000.0,
        t10["aro_cold"]["cpu_time_ms"]["mean"] / 1000.0,
        t10["aro_warm"]["cpu_time_ms"]["mean"] / 1000.0,
    ]
    cpu_err = [
        [cpu_vals[0] - t10["normal_parity"]["cpu_time_ms"]["min"] / 1000.0,
         cpu_vals[1] - t10["aro_cold"]["cpu_time_ms"]["min"] / 1000.0,
         cpu_vals[2] - t10["aro_warm"]["cpu_time_ms"]["min"] / 1000.0],
        [t10["normal_parity"]["cpu_time_ms"]["max"] / 1000.0 - cpu_vals[0],
         t10["aro_cold"]["cpu_time_ms"]["max"] / 1000.0 - cpu_vals[1],
         t10["aro_warm"]["cpu_time_ms"]["max"] / 1000.0 - cpu_vals[2]],
    ]
    axes[1].bar(modes, cpu_vals, color=colors, yerr=cpu_err, capsize=5)
    axes[1].set_ylabel("CPU Seconds (10-site total)")
    axes[1].set_title("Python CPU Time\n(process_time, mean ± min/max)")
    for i, v in enumerate(cpu_vals):
        axes[1].text(i, v + 1.0, f"{v:.1f}s", ha="center", fontweight="bold")
    axes[1].set_ylim(0, max(cpu_vals) * 1.32)

    # Panel C: Peak Python Heap Memory (KB, mean per run)
    mem_vals = [
        t10["normal_parity"]["peak_memory_kb_per_run"]["mean"],
        t10["aro_cold"]["peak_memory_kb_per_run"]["mean"],
        t10["aro_warm"]["peak_memory_kb_per_run"]["mean"],
    ]
    axes[2].bar(modes, mem_vals, color=colors)
    axes[2].set_ylabel("Peak Heap KB (mean per site)")
    axes[2].set_title("Peak Python Memory\n(tracemalloc, 50 runs)")
    for i, v in enumerate(mem_vals):
        axes[2].text(i, v + 220, f"{v:,.0f} KB", ha="center", fontweight="bold")
    axes[2].set_ylim(0, max(mem_vals) * 1.25)

    fig.suptitle("V0.2 Local Resource Telemetry (5× Repeated Trials Across 10 Websites)", fontsize=12.5, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(CHARTS_DIR / "02_v02_cpu_memory_latency.png")
    plt.close(fig)

    # Chart 3: Multi-Layer Accuracy & Independent Judge Verdicts
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 4.8), dpi=160)
    llm_acc = agg["llm_and_accuracy"]

    # Left: Rule-based accuracy (75 facts)
    labels_acc = ["Normal Parity\n(V0.2)", "ARO V0.1.0\n(Haiku Ref)", "ARO V0.2\n(Codex)"]
    vals_acc = [
        llm_acc["normal_parity"]["accuracy_pct_v02"],
        agg["v01_reference_aggregate"]["skill_totals"]["accuracy_pct"],
        llm_acc["aro"]["accuracy_pct_v02"],
    ]
    bars = ax1.bar(labels_acc, vals_acc, color=["#64748b", "#60a5fa", "#10b981"], width=0.55)
    ax1.set_ylim(0, 114)
    ax1.set_ylabel("Factual Accuracy (% of 75 facts)")
    ax1.set_title("Rule-Based Factual Accuracy\n(75 Ground-Truth Facts, 10 Sites)")
    for b, v in zip(bars, vals_acc):
        ax1.text(b.get_x() + b.get_width() / 2, v + 2.2, f"{v:.2f}%", ha="center", fontweight="bold")

    # Right: Independent Structured Judge (30 questions)
    cats = ["Correct\n(out of 30)", "Partial\n(out of 30)", "Incorrect\n(out of 30)", "Hallucination /\nError Items"]
    np_j = [
        llm_acc["normal_parity"]["judge_correct"],
        llm_acc["normal_parity"]["judge_partial"],
        llm_acc["normal_parity"]["judge_incorrect"],
        llm_acc["normal_parity"]["judge_hallucination_items"],
    ]
    aro_j = [
        llm_acc["aro"]["judge_correct"],
        llm_acc["aro"]["judge_partial"],
        llm_acc["aro"]["judge_incorrect"],
        llm_acc["aro"]["judge_hallucination_items"],
    ]
    xj = np.arange(len(cats))
    wj = 0.35
    b1 = ax2.bar(xj - wj / 2, np_j, wj, label="Normal Parity", color="#64748b")
    b2 = ax2.bar(xj + wj / 2, aro_j, wj, label="ARO V0.2", color="#10b981")
    ax2.set_xticks(xj)
    ax2.set_xticklabels(cats)
    ax2.set_ylim(0, 34)
    ax2.set_ylabel("Count")
    ax2.set_title("Independent Structured Judge Audit\n(30 Questions, Blind Per-Method)")
    ax2.legend(loc="upper right")
    for b in list(b1) + list(b2):
        h = b.get_height()
        ax2.text(b.get_x() + b.get_width() / 2, h + 0.6, f"{int(h)}", ha="center", fontweight="bold")

    fig.tight_layout()
    fig.savefig(CHARTS_DIR / "03_v02_accuracy_and_judge.png")
    plt.close(fig)

    print(f"Generated 3 V0.2 charts in {CHARTS_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
