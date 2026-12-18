#!/usr/bin/env python3
"""V0.3 Multi-Layer Semantic Verification Runner.

Runs all 3 layers of `aro.evaluator` over the 10-site benchmark corpus:
  1. Rule-based normalized factual & URL citation scoring (`score_rule_based`)
  2. Position-bias-mitigated blind pairwise LLM-as-a-Judge (`evaluate_blind_pairwise`)
  3. Blinded human evaluation rubric CSV export (`export_human_rubric_csv`) — blank scores, never fabricated
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aro.evaluator import (  # noqa: E402
    evaluate_blind_pairwise,
    export_human_rubric_csv,
    score_rule_based,
)

V02_SUMMARY = ROOT / "benchmarks" / "results" / "v0.2" / "v02_summary.json"
SITES_JSON = ROOT / "benchmarks" / "sites.json"
OUT_DIR = ROOT / "benchmarks" / "results" / "v0.3"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def make_codex_judge() -> Any:
    def _judge(prompt: str, system_prompt: str) -> str:
        combined = f"{system_prompt}\n\n---\n\n{prompt}"
        proc = subprocess.run(
            [
                "codex",
                "exec",
                "--skip-git-repo-check",
                "--ephemeral",
                "--sandbox",
                "read-only",
                "-c",
                'model_reasoning_effort="low"',
                "--json",
                "-",
            ],
            input=combined,
            capture_output=True,
            text=True,
            timeout=150,
        )
        msgs: list[str] = []
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
                item = ev.get("item", {})
                if item.get("type") == "agent_message" and item.get("text"):
                    msgs.append(item["text"])
            except Exception:
                continue
        return "\n".join(msgs).strip()

    return _judge


def main() -> int:
    parser = argparse.ArgumentParser(description="Run V0.3 blind multi-layer semantic evaluation")
    parser.add_argument("--seed", type=int, default=2026, help="Deterministic randomization seed for blind order")
    parser.add_argument("--skip-llm-judge", action="store_true", help="Skip live LLM pairwise judge calls")
    args = parser.parse_args()

    v02 = json.loads(V02_SUMMARY.read_text(encoding="utf-8"))
    sites_by_id = {s["id"]: s for s in json.loads(SITES_JSON.read_text(encoding="utf-8"))}

    judge_fn = make_codex_judge()
    site_evals: list[dict[str, Any]] = []
    human_items: list[dict[str, Any]] = []

    wins = {"normal_parity": 0, "aro": 0, "tie": 0, "error": 0}
    np_comp_scores: list[int] = []
    aro_comp_scores: list[int] = []
    np_faith_scores: list[int] = []
    aro_faith_scores: list[int] = []

    print(f"=== V0.3 Multi-Layer Blind Evaluation (seed={args.seed}) ===", flush=True)
    for idx, s in enumerate(v02["sites"], start=1):
        site_def = sites_by_id[s["id"]]
        ans_np = s["llm"]["normal_parity"]["answer"]
        ans_aro = s["llm"]["aro"]["answer"]
        url = s["url"]
        questions = site_def["questions"]
        facts = site_def["ground_truth_facts"]
        checklist = "; ".join(f["label"] for f in facts)

        # Layer 1: Rule-based normalized scoring
        r_np = score_rule_based(ans_np, facts, url)
        r_aro = score_rule_based(ans_aro, facts, url)

        # Layer 2: Position-bias-mitigated blind pairwise LLM-as-a-Judge
        if not args.skip_llm_judge:
            print(f"[{idx}/10] Blind pairwise judge: {s['site_name']}...", flush=True)
            # Ground judge on the objective ground-truth checklist + both answers
            evidence = f"Verified Ground-Truth Checklist for {url}:\n" + "\n".join(
                f"- {f['id']}: {f['label']}" for f in facts
            )
            pw = evaluate_blind_pairwise(
                target_url=url,
                questions=questions,
                source_evidence=evidence,
                answer_a=ans_np,
                answer_b=ans_aro,
                judge_fn=judge_fn,
                seed=args.seed + idx,
                label_a="normal_parity",
                label_b="aro",
            )
            pw_dict = pw.to_dict()
            if pw.ok:
                if pw.winner == "a":
                    wins["normal_parity"] += 1
                elif pw.winner == "b":
                    wins["aro"] += 1
                else:
                    wins["tie"] += 1
                np_comp_scores.append(pw.a_completeness)
                aro_comp_scores.append(pw.b_completeness)
                np_faith_scores.append(pw.a_faithfulness)
                aro_faith_scores.append(pw.b_faithfulness)
            else:
                wins["error"] += 1
            print(
                f"   -> winner={pw.winner} (order={pw.order_mapping}) | "
                f"NP comp={pw.a_completeness}/2 faith={pw.a_faithfulness}/2 | "
                f"ARO comp={pw.b_completeness}/2 faith={pw.b_faithfulness}/2",
                flush=True,
            )
        else:
            pw_dict = {"ok": False, "skipped": True}

        site_evals.append(
            {
                "site_id": s["id"],
                "site_name": s["site_name"],
                "url": url,
                "layer1_rule_normal_parity": r_np.to_dict(),
                "layer1_rule_aro": r_aro.to_dict(),
                "layer2_blind_pairwise": pw_dict,
            }
        )

        human_items.append(
            {
                "id": s["id"],
                "url": url,
                "question": " | ".join(questions),
                "ground_truth": checklist,
                "answer_a": ans_np,
                "answer_b": ans_aro,
            }
        )

    # Layer 3: Blinded human rubric CSV export
    rubric_info = export_human_rubric_csv(
        items=human_items,
        csv_path=OUT_DIR / "human_eval_blind_rubric.csv",
        mapping_path=OUT_DIR / "human_eval_blind_mapping.json",
        seed=args.seed,
    )

    summary = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seed": args.seed,
        "sites_evaluated": len(site_evals),
        "layer1_rule_totals": {
            "normal_parity_facts": sum(e["layer1_rule_normal_parity"]["facts_found"] for e in site_evals),
            "aro_facts": sum(e["layer1_rule_aro"]["facts_found"] for e in site_evals),
            "total_facts": sum(e["layer1_rule_aro"]["total_facts"] for e in site_evals),
        },
        "layer2_blind_pairwise_summary": {
            "wins": wins,
            "normal_parity_completeness_avg": round(sum(np_comp_scores) / len(np_comp_scores), 2) if np_comp_scores else None,
            "aro_completeness_avg": round(sum(aro_comp_scores) / len(aro_comp_scores), 2) if aro_comp_scores else None,
            "normal_parity_faithfulness_avg": round(sum(np_faith_scores) / len(np_faith_scores), 2) if np_faith_scores else None,
            "aro_faithfulness_avg": round(sum(aro_faith_scores) / len(aro_faith_scores), 2) if aro_faith_scores else None,
        },
        "layer3_human_rubric_export": rubric_info,
        "sites": site_evals,
    }
    out_json = OUT_DIR / "v03_blind_eval_summary.json"
    out_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== V0.3 BLIND EVALUATION SUMMARY ===")
    print(json.dumps(summary["layer2_blind_pairwise_summary"], indent=2))
    print(f"Saved to {out_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
