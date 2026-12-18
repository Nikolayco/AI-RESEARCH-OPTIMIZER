"""Multi-layer accuracy & semantic verification module (V0.3).

Combines three complementary evaluation layers:
1. Rule-based normalized fact & source-URL citation scoring (`score_rule_based`)
2. Position-bias-mitigated blind pairwise LLM-as-a-Judge (`evaluate_blind_pairwise`)
3. Blinded human evaluation rubric CSV export & unblinded summary (`export_human_rubric_csv`, `summarize_human_rubric_csv`)
"""

from __future__ import annotations

import csv
import json
import random
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

BLIND_JUDGE_SYSTEM_PROMPT = (
    "You are an independent, blind factual auditor comparing two anonymous responses "
    "(Response Alpha and Response Beta) strictly against the provided Source Evidence. "
    "Do NOT favor response length or formatting; judge solely on factual completeness, "
    "faithfulness (zero hallucination), and exact source URL citation. "
    "Return ONLY valid JSON with no markdown fences."
)


@dataclass
class RuleScore:
    total_facts: int
    facts_found: int
    facts_missing: int
    found_ids: list[str]
    missing_ids: list[str]
    accuracy_pct: float
    source_accuracy_pct: float
    exact_url_cited: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BlindPairwiseResult:
    ok: bool
    order_mapping: dict[str, str]  # e.g. {"alpha": "normal", "beta": "aro"}
    winner: str  # "a" | "b" | "tie" | "error"
    a_completeness: int = 0  # 0-2
    b_completeness: int = 0  # 0-2
    a_faithfulness: int = 0  # 0-2
    b_faithfulness: int = 0  # 0-2
    a_missing_info: list[str] = field(default_factory=list)
    b_missing_info: list[str] = field(default_factory=list)
    a_incorrect_info: list[str] = field(default_factory=list)
    b_incorrect_info: list[str] = field(default_factory=list)
    a_source_accuracy: str = "missing_or_wrong"
    b_source_accuracy: str = "missing_or_wrong"
    rationale: str = ""
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def score_rule_based(
    answer: str,
    facts: list[dict[str, Any]],
    expected_url: str,
) -> RuleScore:
    """Layer 1: Deterministic normalized rule-based fact & citation scorer."""
    ans_l = answer.lower()
    ans_clean = re.sub(r"[*_`]", "", ans_l)
    ans_clean = re.sub(r"\bvcpus\b", "vcpu", ans_clean)
    ans_norm = re.sub(r"[\u2010-\u2015\u2212]", "-", ans_clean).replace(",", "")
    ans_compact = re.sub(
        r"(\d)\s+(gb|tb|mb|mib|kb|kg|ms|nm|cc|hp|kw|w|vcpu|gbps|nits)\b",
        r"\1\2",
        ans_norm,
    )

    found_ids: list[str] = []
    missing_ids: list[str] = []
    for f in facts:
        patterns = f.get("patterns", [])
        norm_pats = [
            re.sub(
                r"(\d)\s+(gb|tb|mb|mib|kb|kg|ms|nm|cc|hp|kw|w|vcpu|gbps|nits)\b",
                r"\1\2",
                p.lower().replace(",", ""),
            )
            for p in patterns
        ]
        fid = f.get("id", "")
        if f.get("match_any") or fid in ("boot_max", "drive", "stock", "html_tokens", "md_tokens", "term", "cni"):
            matched = any(p in ans_compact for p in norm_pats)
        elif fid == "cpu_gpu":
            matched = (
                "10-core" in ans_compact
                and "cpu" in ans_compact
                and "16-core" in ans_compact
                and "neural engine" in ans_compact
            )
        elif fid == "method":
            matched = (
                "reason" in ans_compact
                and "act" in ans_compact
                and any(w in ans_compact for w in ("interleav", "combin", "synerg", "thought"))
            )
        else:
            matched = all(p in ans_compact for p in norm_pats)
        if matched:
            found_ids.append(fid)
        else:
            missing_ids.append(fid)

    total = len(facts)
    acc = round((len(found_ids) / max(total, 1)) * 100.0, 1)
    domain = expected_url.split("//", 1)[-1].split("/", 1)[0].lower()
    url_exact = expected_url.lower() in ans_l
    domain_cited = domain in ans_l
    src_acc = 100.0 if url_exact else (50.0 if domain_cited else 0.0)
    return RuleScore(
        total_facts=total,
        facts_found=len(found_ids),
        facts_missing=len(missing_ids),
        found_ids=found_ids,
        missing_ids=missing_ids,
        accuracy_pct=acc,
        source_accuracy_pct=src_acc,
        exact_url_cited=url_exact,
    )


def build_blind_pairwise_prompt(
    target_url: str,
    questions: list[str],
    source_evidence: str,
    answer_a: str,
    answer_b: str,
    seed: int = 42,
    label_a: str = "a",
    label_b: str = "b",
) -> tuple[str, dict[str, str]]:
    """Build a position-bias-mitigated blind prompt with deterministic seeded randomization."""
    rng = random.Random(seed)
    swap = rng.choice([False, True])
    if swap:
        alpha_text, beta_text = answer_b, answer_a
        mapping = {"alpha": label_b, "beta": label_a}
    else:
        alpha_text, beta_text = answer_a, answer_b
        mapping = {"alpha": label_a, "beta": label_b}

    q_block = "\n".join(f"{i}. {q}" for i, q in enumerate(questions, start=1))
    prompt = (
        f"Target URL: {target_url}\n\n"
        f"Questions:\n{q_block}\n\n"
        f"Source Evidence (excerpt):\n{source_evidence[:14000]}\n\n"
        f"=== Response Alpha ===\n{alpha_text}\n\n"
        f"=== Response Beta ===\n{beta_text}\n\n"
        "Score each response on completeness (0=poor, 1=partial, 2=complete) and faithfulness "
        "(0=hallucinated, 1=minor error, 2=fully grounded). Return strictly this JSON:\n"
        '{"alpha": {"completeness": 0, "faithfulness": 0, "source_accuracy": "exact_url|domain_only|missing_or_wrong", '
        '"missing_info": [], "incorrect_info": []}, '
        '"beta": {"completeness": 0, "faithfulness": 0, "source_accuracy": "exact_url|domain_only|missing_or_wrong", '
        '"missing_info": [], "incorrect_info": []}, '
        '"winner": "alpha|beta|tie", "rationale": "..."}'
    )
    return prompt, mapping


def parse_blind_pairwise_verdict(
    raw_json_text: str,
    order_mapping: dict[str, str],
    label_a: str = "a",
    label_b: str = "b",
) -> BlindPairwiseResult:
    """Parse raw judge JSON and unblind Alpha/Beta back to candidate A and B."""
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw_json_text.strip())
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
    except Exception as exc:
        return BlindPairwiseResult(
            ok=False,
            order_mapping=order_mapping,
            winner="error",
            error=f"Invalid judge JSON: {exc}",
        )

    alpha = data.get("alpha", {}) or {}
    beta = data.get("beta", {}) or {}
    raw_winner = str(data.get("winner", "tie")).strip().lower()

    a_slot = alpha if order_mapping.get("alpha") == label_a else beta
    b_slot = beta if order_mapping.get("beta") == label_b else alpha

    if raw_winner in ("alpha", "beta"):
        mapped = order_mapping.get(raw_winner, "tie")
        winner = "a" if mapped == label_a else ("b" if mapped == label_b else "tie")
    elif raw_winner == "tie":
        winner = "tie"
    else:
        winner = "tie"

    return BlindPairwiseResult(
        ok=True,
        order_mapping=order_mapping,
        winner=winner,
        a_completeness=int(a_slot.get("completeness", 0)),
        b_completeness=int(b_slot.get("completeness", 0)),
        a_faithfulness=int(a_slot.get("faithfulness", 0)),
        b_faithfulness=int(b_slot.get("faithfulness", 0)),
        a_missing_info=list(a_slot.get("missing_info") or []),
        b_missing_info=list(b_slot.get("missing_info") or []),
        a_incorrect_info=list(a_slot.get("incorrect_info") or []),
        b_incorrect_info=list(b_slot.get("incorrect_info") or []),
        a_source_accuracy=str(a_slot.get("source_accuracy", "missing_or_wrong")),
        b_source_accuracy=str(b_slot.get("source_accuracy", "missing_or_wrong")),
        rationale=str(data.get("rationale", "")),
    )


def evaluate_blind_pairwise(
    target_url: str,
    questions: list[str],
    source_evidence: str,
    answer_a: str,
    answer_b: str,
    judge_fn: Callable[[str, str], str],
    seed: int = 42,
    label_a: str = "a",
    label_b: str = "b",
) -> BlindPairwiseResult:
    """Layer 2: Execute a blind pairwise judge call and unblind deterministically."""
    prompt, mapping = build_blind_pairwise_prompt(
        target_url=target_url,
        questions=questions,
        source_evidence=source_evidence,
        answer_a=answer_a,
        answer_b=answer_b,
        seed=seed,
        label_a=label_a,
        label_b=label_b,
    )
    raw = judge_fn(prompt, BLIND_JUDGE_SYSTEM_PROMPT)
    return parse_blind_pairwise_verdict(raw, mapping, label_a=label_a, label_b=label_b)


def export_human_rubric_csv(
    items: list[dict[str, Any]],
    csv_path: str | Path,
    mapping_path: str | Path,
    seed: int = 42,
) -> dict[str, Any]:
    """Layer 3a: Export a blinded human evaluation CSV with blank scoring columns (never fabricated)."""
    rng = random.Random(seed)
    csv_p = Path(csv_path)
    map_p = Path(mapping_path)
    csv_p.parent.mkdir(parents=True, exist_ok=True)
    map_p.parent.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    mapping: dict[str, dict[str, str]] = {}

    for idx, item in enumerate(items, start=1):
        item_id = str(item.get("id", f"item_{idx}"))
        swap = rng.choice([False, True])
        if swap:
            alpha_ans, beta_ans = item["answer_b"], item["answer_a"]
            mapping[item_id] = {"alpha": "b", "beta": "a"}
        else:
            alpha_ans, beta_ans = item["answer_a"], item["answer_b"]
            mapping[item_id] = {"alpha": "a", "beta": "b"}

        rows.append(
            {
                "item_id": item_id,
                "url": item.get("url", ""),
                "question": item.get("question", ""),
                "ground_truth_checklist": item.get("ground_truth", ""),
                "response_alpha": alpha_ans.replace("\n", " "),
                "response_beta": beta_ans.replace("\n", " "),
                "human_alpha_completeness_0_2": "",
                "human_alpha_faithfulness_0_2": "",
                "human_beta_completeness_0_2": "",
                "human_beta_faithfulness_0_2": "",
                "human_winner_alpha_beta_tie": "",
                "human_notes": "",
            }
        )

    fieldnames = list(rows[0].keys()) if rows else []
    with csv_p.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    map_p.write_text(json.dumps({"seed": seed, "mapping": mapping}, indent=2), encoding="utf-8")
    return {"rows_exported": len(rows), "csv_path": str(csv_p), "mapping_path": str(map_p)}


def summarize_human_rubric_csv(
    csv_path: str | Path,
    mapping_path: str | Path,
) -> dict[str, Any]:
    """Layer 3b: Unblind and aggregate completed human scores from a filled rubric CSV."""
    csv_p = Path(csv_path)
    map_data = json.loads(Path(mapping_path).read_text(encoding="utf-8"))
    mapping = map_data.get("mapping", {})

    total_rows = 0
    scored_rows = 0
    wins = {"a": 0, "b": 0, "tie": 0}
    comp_a: list[int] = []
    comp_b: list[int] = []
    faith_a: list[int] = []
    faith_b: list[int] = []

    with csv_p.open("r", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            total_rows += 1
            item_id = row.get("item_id", "")
            m = mapping.get(item_id)
            if not m:
                continue
            raw_w = (row.get("human_winner_alpha_beta_tie") or "").strip().lower()
            ac = (row.get("human_alpha_completeness_0_2") or "").strip()
            af = (row.get("human_alpha_faithfulness_0_2") or "").strip()
            bc = (row.get("human_beta_completeness_0_2") or "").strip()
            bf = (row.get("human_beta_faithfulness_0_2") or "").strip()
            if not (ac and af and bc and bf):
                continue
            scored_rows += 1
            if m["alpha"] == "a":
                comp_a.append(int(ac))
                faith_a.append(int(af))
                comp_b.append(int(bc))
                faith_b.append(int(bf))
            else:
                comp_b.append(int(ac))
                faith_b.append(int(af))
                comp_a.append(int(bc))
                faith_a.append(int(bf))

            if raw_w in ("alpha", "beta"):
                wins[m[raw_w]] += 1
            elif raw_w == "tie":
                wins["tie"] += 1

    return {
        "total_rows": total_rows,
        "scored_rows": scored_rows,
        "wins": wins,
        "a_completeness_avg": round(sum(comp_a) / len(comp_a), 2) if comp_a else None,
        "b_completeness_avg": round(sum(comp_b) / len(comp_b), 2) if comp_b else None,
        "a_faithfulness_avg": round(sum(faith_a) / len(faith_a), 2) if faith_a else None,
        "b_faithfulness_avg": round(sum(faith_b) / len(faith_b), 2) if faith_b else None,
    }
