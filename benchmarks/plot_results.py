#!/usr/bin/env python3
"""Generate publication-quality comparative benchmark charts from real JSON results."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT / "benchmarks" / "results"
CHARTS_DIR = RESULTS_DIR / "charts"
CHARTS_DIR.mkdir(parents=True, exist_ok=True)

SHORT_LABELS = {
    "01_automotive_renault": "1. Renault\n(Auto)",
    "02_ecommerce_prusa": "2. Prusa\n(E-com)",
    "03_tech_cloudflare_blog": "3. CF Blog\n(Tech/MD)",
    "04_news_bbc": "4. BBC\n(News)",
    "05_corporate_siemens": "5. Siemens\n(Corp/MD)",
    "06_catalog_apple_mba": "6. Apple\n(Catalog)",
    "07_docs_cloudflare_workers": "7. CF Docs\n(Docs/MD)",
    "08_education_mit_ocw": "8. MIT OCW\n(Edu)",
    "09_service_digitalocean": "9. DigitalOcean\n(Service)",
    "10_pdf_arxiv_react": "10. arXiv\n(PDF 33p)",
}

COLOR_NORMAL = "#D9534F"
COLOR_SKILL = "#2E86AB"
COLOR_ACCENT = "#28A745"
COLOR_WARN = "#F0AD4E"


def _style_ax(ax: plt.Axes) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle="--", alpha=0.35, zorder=0)
    ax.set_axisbelow(True)


def generate_charts() -> list[str]:
    ab = json.loads((RESULTS_DIR / "ab_benchmark_results.json").read_text(encoding="utf-8"))
    adv = json.loads((RESULTS_DIR / "advanced_tests_results.json").read_text(encoding="utf-8"))

    rows = ab["results"]
    agg = ab["aggregate"]
    labels = [SHORT_LABELS.get(r["id"], r["site_name"][:14]) for r in rows]
    x = np.arange(len(labels))
    w = 0.38
    saved_paths: list[str] = []

    # ---- CHART 1: Token Consumption (Payload tiktoken + Real API Prompt Tokens) ----
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13, 9), dpi=160)
    fig.patch.set_facecolor("white")

    norm_ptok = [r["normal"]["payload_tokens_tiktoken"] for r in rows]
    skill_ptok = [r["skill"]["payload_tokens_tiktoken"] for r in rows]

    b1 = ax1.bar(x - w / 2, norm_ptok, w, label="Test A: Normal Fetch", color=COLOR_NORMAL, zorder=3)
    b2 = ax1.bar(x + w / 2, skill_ptok, w, label="Test B: AI Research Optimizer", color=COLOR_SKILL, zorder=3)
    ax1.set_title("Research Payload Tokens Sent to LLM (tiktoken cl100k_base) — Lower is Better", fontsize=13, fontweight="bold", pad=10)
    ax1.set_ylabel("Tokens")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=9)
    ax1.legend(frameon=False)
    _style_ax(ax1)
    for idx, (n_v, s_v) in enumerate(zip(norm_ptok, skill_ptok)):
        sav = (1.0 - s_v / max(n_v, 1)) * 100.0
        ax1.text(idx + w / 2, s_v + max(norm_ptok) * 0.015, f"{sav:+.0f}%", ha="center", va="bottom", fontsize=8, fontweight="bold", color="#1B5E20" if sav > 0 else "#B71C1C")

    norm_api = [r["normal"]["api_prompt_tokens"] for r in rows]
    skill_api = [r["skill"]["api_prompt_tokens"] for r in rows]
    ax2.bar(x - w / 2, norm_api, w, label="Test A: Normal (Real Claude Haiku API)", color=COLOR_NORMAL, zorder=3)
    ax2.bar(x + w / 2, skill_api, w, label="Test B: AI Research Optimizer (Real Claude Haiku API)", color=COLOR_SKILL, zorder=3)
    ax2.set_title("Ground-Truth LLM API Prompt Tokens (Real Claude API Usage Records) — Lower is Better", fontsize=13, fontweight="bold", pad=10)
    ax2.set_ylabel("API Prompt Tokens")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=9)
    ax2.legend(frameon=False)
    _style_ax(ax2)
    for idx, (n_v, s_v) in enumerate(zip(norm_api, skill_api)):
        sav = (1.0 - s_v / max(n_v, 1)) * 100.0
        ax2.text(idx + w / 2, s_v + max(norm_api) * 0.015, f"{sav:+.0f}%", ha="center", va="bottom", fontsize=8, fontweight="bold", color="#1B5E20" if sav > 0 else "#B71C1C")

    plt.tight_layout(pad=2.0)
    p1 = CHARTS_DIR / "01_token_comparison.png"
    plt.savefig(p1)
    plt.close()
    saved_paths.append(str(p1))

    # ---- CHART 2: Network Data Transfer (Wire & Decoded KB) + Cache 304 Impact ----
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5.5), dpi=160, gridspec_kw={"width_ratios": [2.2, 1.0]})
    fig.patch.set_facecolor("white")

    norm_kb = [r["normal"]["decoded_bytes"] / 1024.0 for r in rows]
    skill_kb = [r["skill"]["decoded_bytes"] / 1024.0 for r in rows]
    ax1.bar(x - w / 2, norm_kb, w, label="Test A: Normal (Decoded KB)", color=COLOR_NORMAL, zorder=3)
    ax1.bar(x + w / 2, skill_kb, w, label="Test B: AI Research Optimizer (Decoded KB)", color=COLOR_SKILL, zorder=3)
    ax1.set_title("Decoded Payload Transferred per Site (KB) — Cold Cache", fontsize=12, fontweight="bold")
    ax1.set_ylabel("Kilobytes (KB)")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=8, rotation=15)
    ax1.legend(frameon=False)
    _style_ax(ax1)

    # Right panel: Repeat-visit cache & HTTP 304 on live MIT OCW
    c_scen = next((s for s in adv["scenarios"] if s["id"] == "adv_01_repeat_visit_cache_and_304"), None)
    if c_scen:
        m = c_scen["metrics"]
        c_labels = ["1st Visit\n(Cold Fetch)", "2nd Visit\n(Local Cache)", "Revalidate\n(HTTP 304)"]
        c_bytes = [m["cold_wire_bytes"] / 1024.0, m["warm_local_wire_bytes"] / 1024.0, m["revalidate_wire_bytes"] / 1024.0]
        c_colors = [COLOR_NORMAL, COLOR_ACCENT, COLOR_SKILL]
        bars = ax2.bar(c_labels, c_bytes, color=c_colors, width=0.55, zorder=3)
        ax2.set_title("Smart Cache Wire Bytes\n(Live MIT OCW)", fontsize=12, fontweight="bold")
        ax2.set_ylabel("Wire Bytes (KB)")
        _style_ax(ax2)
        for b, val in zip(bars, c_bytes):
            ax2.text(b.get_x() + b.get_width() / 2, val + max(c_bytes) * 0.03, f"{val:.2f} KB", ha="center", va="bottom", fontsize=9, fontweight="bold")

    plt.tight_layout(pad=2.0)
    p2 = CHARTS_DIR / "02_bytes_and_cache.png"
    plt.savefig(p2)
    plt.close()
    saved_paths.append(str(p2))

    # ---- CHART 3: Factual Accuracy (%) & End-to-End Research Latency (s) ----
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13, 8.5), dpi=160)
    fig.patch.set_facecolor("white")

    norm_acc = [r["normal"]["score"]["accuracy_pct"] for r in rows]
    skill_acc = [r["skill"]["score"]["accuracy_pct"] for r in rows]
    ax1.bar(x - w / 2, norm_acc, w, label="Test A: Normal Fetch", color=COLOR_NORMAL, zorder=3)
    ax1.bar(x + w / 2, skill_acc, w, label="Test B: AI Research Optimizer", color=COLOR_ACCENT, zorder=3)
    ax1.set_title("Independent Factual Accuracy Across 30 Pre-Defined Questions (%) — Higher is Better", fontsize=13, fontweight="bold")
    ax1.set_ylabel("Accuracy (%)")
    ax1.set_ylim(0, 126)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=9)
    ax1.legend(frameon=False, loc="upper center", ncol=2)
    _style_ax(ax1)
    for idx, (nv, sv) in enumerate(zip(norm_acc, skill_acc)):
        ax1.text(idx - w / 2, nv + 2, f"{nv:.0f}%", ha="center", va="bottom", fontsize=8)
        ax1.text(idx + w / 2, sv + 2, f"{sv:.0f}%", ha="center", va="bottom", fontsize=8, fontweight="bold")

    norm_sec = [r["normal"]["total_ms"] / 1000.0 for r in rows]
    skill_sec = [r["skill"]["total_ms"] / 1000.0 for r in rows]
    ax2.bar(x - w / 2, norm_sec, w, label="Test A: Normal (Fetch + LLM)", color=COLOR_NORMAL, zorder=3)
    ax2.bar(x + w / 2, skill_sec, w, label="Test B: AI Research Optimizer (Pipeline + LLM)", color=COLOR_SKILL, zorder=3)
    ax2.set_title("Total End-to-End Research Latency (Seconds) — Lower is Better", fontsize=13, fontweight="bold")
    ax2.set_ylabel("Seconds")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=9)
    ax2.legend(frameon=False)
    _style_ax(ax2)

    plt.tight_layout(pad=2.0)
    p3 = CHARTS_DIR / "03_accuracy_and_latency.png"
    plt.savefig(p3)
    plt.close()
    saved_paths.append(str(p3))

    # ---- CHART 4: Overall Aggregate Savings Dashboard ----
    fig, ax = plt.subplots(figsize=(10, 5.2), dpi=160)
    fig.patch.set_facecolor("white")

    sav = agg["overall_savings"]
    metrics_names = [
        "Payload Tokens\n(tiktoken)",
        "Real API Prompt\nTokens (Haiku)",
        "Decoded Data\nTransferred",
        "Wire Data\nTransferred",
        "Total Research\nTime",
        "Factual Accuracy\nDelta (pp)",
    ]
    vals = [
        sav["payload_tokens_saving_pct"],
        sav["api_prompt_tokens_saving_pct"],
        sav["decoded_bytes_saving_pct"],
        sav["wire_bytes_saving_pct"],
        sav["time_saving_pct"],
        sav["accuracy_delta_pp"],
    ]
    colors = [COLOR_ACCENT if v >= 0 else COLOR_NORMAL for v in vals]
    bars = ax.bar(metrics_names, vals, color=colors, width=0.58, zorder=3)
    ax.axhline(0, color="#333333", linewidth=0.9)
    ax.set_title("AI Research Optimizer — Overall 10-Site Cold-Cache Impact vs Normal Research", fontsize=13, fontweight="bold", pad=12)
    ax.set_ylabel("Improvement (% / percentage points)")
    _style_ax(ax)
    for b, v in zip(bars, vals):
        offset = 2.0 if v >= 0 else -4.5
        suffix = " pp" if b == bars[-1] else "%"
        ax.text(b.get_x() + b.get_width() / 2, v + offset, f"{v:+.1f}{suffix}", ha="center", va="bottom", fontsize=10, fontweight="bold")

    plt.tight_layout(pad=1.8)
    p4 = CHARTS_DIR / "04_overall_savings_summary.png"
    plt.savefig(p4)
    plt.close()
    saved_paths.append(str(p4))

    print("Generated charts:", json.dumps(saved_paths, indent=2))
    return saved_paths


if __name__ == "__main__":
    generate_charts()
