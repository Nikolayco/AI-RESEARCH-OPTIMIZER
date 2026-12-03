#!/usr/bin/env python3
"""Fair, reproducible comparative A/B benchmark:
TEST A (Normal Web Research) vs TEST B (AI Research Optimizer Skill)
across 10 real websites using REAL LLM API usage (Claude Haiku) + tiktoken payload metrics
+ independent factual accuracy verification.
"""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx
from bs4 import BeautifulSoup
from markdownify import markdownify as html_to_md
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aro.pipeline import ResearchPipeline  # noqa: E402
from aro.telemetry import count_tokens, estimate_cost_usd  # noqa: E402

RESULTS_DIR = ROOT / "benchmarks" / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

LLM_MODEL_FLAG = "haiku"
SYSTEM_PROMPT = (
    "You are a precise research analyst. Answer each numbered question strictly using ONLY the "
    "provided source content. Include exact numbers, units, names, and cite the exact source URL. "
    "If a detail is absent from the provided text, explicitly write 'Not found in provided source'."
)

# Realistic context cap for Normal baseline so giant 500k-token pages do not exceed model API error limits
NORMAL_MAX_CHARS = 120_000


def call_claude_haiku(prompt_text: str) -> dict[str, Any]:
    """Invoke Claude Haiku non-interactively via CLI and return ground-truth API token usage."""
    t0 = time.perf_counter()
    cmd = [
        "claude",
        "-p",
        "--model",
        LLM_MODEL_FLAG,
        "--output-format",
        "json",
        "--system-prompt",
        SYSTEM_PROMPT,
        "--strict-mcp-config",
        "--mcp-config",
        '{"mcpServers":{}}',
        "--tools",
        "",
        "--no-session-persistence",
        "--max-turns",
        "1",
    ]
    proc = subprocess.run(
        cmd,
        input=prompt_text,
        capture_output=True,
        text=True,
        timeout=120,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if proc.returncode != 0:
        return {
            "ok": False,
            "error": (proc.stderr or proc.stdout)[:400],
            "elapsed_ms": round(elapsed_ms, 2),
        }

    data = json.loads(proc.stdout)
    usage = data.get("usage", {})
    model_usage = data.get("modelUsage", {})
    model_name = next(iter(model_usage.keys()), LLM_MODEL_FLAG)
    api_input = int(usage.get("input_tokens", 0))
    cache_create = int(usage.get("cache_creation_input_tokens", 0))
    cache_read = int(usage.get("cache_read_input_tokens", 0))
    api_output = int(usage.get("output_tokens", 0))

    return {
        "ok": not data.get("is_error", False),
        "model": model_name,
        "answer": data.get("result", ""),
        "api_prompt_tokens_total": api_input + cache_create + cache_read,
        "api_input_tokens": api_input,
        "api_cache_creation_tokens": cache_create,
        "api_cache_read_tokens": cache_read,
        "api_output_tokens": api_output,
        "api_cost_usd": data.get("total_cost_usd"),
        "api_duration_ms": data.get("duration_ms", round(elapsed_ms, 2)),
        "wall_ms": round(elapsed_ms, 2),
    }


def normal_fetch_baseline(url: str) -> dict[str, Any]:
    """TEST A — Normal Research baseline (no AI Research Optimizer):
    Standard browser-like HTML GET (no Accept: text/markdown, no llms.txt/API shortcut,
    no ETag/304 cache, no boilerplate removal, no JSON-LD extraction, no query-aware pruning,
    no selective PDF paging, no completeness follow-ups).
    Converts full body via naive markdownify (or full PDF dump) — equivalent to standard mcp-server-fetch.
    """
    t0 = time.perf_counter()
    with httpx.Client(
        http2=True,
        follow_redirects=True,
        timeout=20.0,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Encoding": "br, gzip, deflate",
        },
    ) as client:
        resp = client.get(url)
        wire_bytes = resp.num_bytes_downloaded or len(resp.content)
        decoded_bytes = len(resp.content)
        ct = resp.headers.get("content-type", "")
        final_url = str(resp.url)
        net_ms = (time.perf_counter() - t0) * 1000.0

    t_ex = time.perf_counter()
    if "pdf" in ct.lower() or resp.content[:5] == b"%PDF-":
        reader = PdfReader(io.BytesIO(resp.content))
        full_text = "\n\n".join((p.extract_text() or "") for p in reader.pages)
        raw_tokens = count_tokens(full_text)
    else:
        raw_html = resp.text
        raw_tokens = count_tokens(raw_html)
        soup = BeautifulSoup(raw_html, "lxml")
        for tag in soup.find_all(["script", "style", "noscript", "svg"]):
            tag.decompose()
        body = soup.body or soup
        full_text = html_to_md(str(body), strip=["img"])
        full_text = re.sub(r"\n{3,}", "\n\n", full_text).strip()

    ex_ms = (time.perf_counter() - t_ex) * 1000.0
    truncated = len(full_text) > NORMAL_MAX_CHARS
    payload_text = full_text[:NORMAL_MAX_CHARS]
    if truncated:
        payload_text += "\n\n[Truncated at 120,000 characters due to prompt size cap]"

    return {
        "final_url": final_url,
        "status_code": resp.status_code,
        "content_type": ct,
        "wire_bytes": wire_bytes,
        "decoded_bytes": decoded_bytes,
        "http_requests": 1,
        "pages_fetched": 1,
        "network_ms": round(net_ms, 2),
        "extraction_ms": round(ex_ms, 2),
        "raw_tokens_estimated": raw_tokens,
        "payload_text": payload_text,
        "payload_tokens_estimated": count_tokens(payload_text),
        "truncated": truncated,
    }


def score_answer(answer: str, facts: list[dict[str, Any]], expected_url: str) -> dict[str, Any]:
    """Objective ground-truth fact scorer + source URL citation verifier (applied identically to A & B)."""
    ans_l = answer.lower()
    # Normalize unicode hyphens, commas in numbers, and spaces between digits and units (e.g. "512 GB" == "512gb")
    ans_norm = re.sub(r"[\u2010-\u2015\u2212]", "-", ans_l).replace(",", "")
    ans_compact = re.sub(r"(\d)\s+(gb|tb|mb|mib|kb|kg|ms|nm|cc|hp|kw|w|vcpu|gbps|nits)\b", r"\1\2", ans_norm)
    found_facts: list[str] = []
    missing_facts: list[str] = []

    for f in facts:
        patterns = f["patterns"]
        norm_pats = [
            re.sub(r"(\d)\s+(gb|tb|mb|mib|kb|kg|ms|nm|cc|hp|kw|w|vcpu|gbps|nits)\b", r"\1\2", p.lower().replace(",", ""))
            for p in patterns
        ]
        # Alternative synonyms vs conjunctive multi-part facts
        if f["id"] in ("boot_max", "drive", "stock", "html_tokens", "md_tokens", "term", "cni"):
            matched = any(p in ans_compact for p in norm_pats)
        elif f["id"] == "cpu_gpu":
            # Allow either "10-core cpu" or "cpu: 10-core" formatting identically for both A and B
            matched = ("10-core" in ans_compact and "cpu" in ans_compact and "16-core" in ans_compact and "neural engine" in ans_compact)
        elif f["id"] == "method":
            matched = ("reason" in ans_compact and "act" in ans_compact and any(w in ans_compact for w in ("interleav", "combin", "synerg", "thought")))
        else:
            matched = all(p in ans_compact for p in norm_pats)
        if matched:
            found_facts.append(f["id"])
        else:
            missing_facts.append(f["id"])

    total = len(facts)
    accuracy_pct = round((len(found_facts) / max(total, 1)) * 100.0, 1)

    # Check source URL accuracy (exact domain/path cited)
    domain = expected_url.split("//", 1)[-1].split("/", 1)[0].lower()
    url_exact = expected_url.lower() in ans_l
    domain_cited = domain in ans_l
    source_accuracy = 100.0 if url_exact else (50.0 if domain_cited else 0.0)

    return {
        "total_facts": total,
        "facts_found": len(found_facts),
        "facts_missing": len(missing_facts),
        "found_ids": found_facts,
        "missing_ids": missing_facts,
        "accuracy_pct": accuracy_pct,
        "source_accuracy_pct": source_accuracy,
        "exact_url_cited": url_exact,
    }


def build_llm_prompt(url: str, questions: list[str], context_text: str) -> str:
    q_block = "\n".join(f"{i}. {q}" for i, q in enumerate(questions, start=1))
    return (
        f"Target URL: {url}\n\n"
        f"Questions:\n{q_block}\n\n"
        f"Source Content:\n{context_text}\n\n"
        f"Provide concise, factual answers to all {len(questions)} questions with the exact source URL."
    )


def run_all() -> dict[str, Any]:
    sites = json.loads((ROOT / "benchmarks" / "sites.json").read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="aro_bench_cache_") as tmp:
        for idx, site in enumerate(sites, start=1):
            url = site["url"]
            questions = site["questions"]
            query = " ".join(questions)
            facets = site["facets"]
            print(f"[{idx}/10] Benchmarking {site['site_name']} ({site['sector']})...", flush=True)

            # ---- TEST A: NORMAL RESEARCH (cold, no cache) ----
            norm = normal_fetch_baseline(url)
            norm_prompt = build_llm_prompt(norm["final_url"], questions, norm["payload_text"])
            norm_prompt_tokens_est = count_tokens(norm_prompt)
            norm_llm = call_claude_haiku(norm_prompt)
            norm_score = score_answer(norm_llm.get("answer", ""), site["ground_truth_facts"], norm["final_url"])
            norm_total_ms = round(norm["network_ms"] + norm["extraction_ms"] + norm_llm.get("wall_ms", 0.0), 2)

            # ---- TEST B: AI RESEARCH OPTIMIZER SKILL (cold, equal cache condition: empty cache) ----
            # Fresh cache dir per site guarantees 100% equal cold-cache conditions against Test A!
            cold_cache = Path(tmp) / f"cache_{site['id']}.sqlite3"
            pipe = ResearchPipeline(
                cache_path=cold_cache,
                use_cache=True,
                max_tokens=2600,
                max_followups=1,
                timeout=20.0,
                model_for_pricing="claude-haiku-4-5",
            )
            t_skill_fetch = time.perf_counter()
            report = pipe.research(url=url, query=query, required_facets=facets)
            skill_pipeline_ms = (time.perf_counter() - t_skill_fetch) * 1000.0
            skill_prompt = build_llm_prompt(url, questions, report.optimized_context.markdown)
            skill_prompt_tokens_est = count_tokens(skill_prompt)
            skill_llm = call_claude_haiku(skill_prompt)
            skill_score = score_answer(skill_llm.get("answer", ""), site["ground_truth_facts"], url)
            skill_total_ms = round(skill_pipeline_ms + skill_llm.get("wall_ms", 0.0), 2)

            # Compute deltas
            wire_saving_pct = round(
                (1.0 - (report.telemetry.wire_bytes / max(norm["wire_bytes"], 1))) * 100.0, 2
            )
            decoded_saving_pct = round(
                (1.0 - (report.telemetry.decoded_bytes / max(norm["decoded_bytes"], 1))) * 100.0, 2
            )
            payload_tok_saving_pct = round(
                (1.0 - (skill_prompt_tokens_est / max(norm_prompt_tokens_est, 1))) * 100.0, 2
            )
            api_prompt_norm = norm_llm.get("api_prompt_tokens_total", 0)
            api_prompt_skill = skill_llm.get("api_prompt_tokens_total", 0)
            api_tok_saving_pct = round(
                (1.0 - (api_prompt_skill / max(api_prompt_norm, 1))) * 100.0, 2
            ) if api_prompt_norm > 0 else 0.0
            time_saving_pct = round(
                (1.0 - (skill_total_ms / max(norm_total_ms, 1))) * 100.0, 2
            )

            row = {
                "id": site["id"],
                "sector": site["sector"],
                "site_name": site["site_name"],
                "url": url,
                "questions": questions,
                "normal": {
                    "wire_bytes": norm["wire_bytes"],
                    "decoded_bytes": norm["decoded_bytes"],
                    "http_requests": norm["http_requests"],
                    "pages_fetched": norm["pages_fetched"],
                    "network_ms": norm["network_ms"],
                    "extraction_ms": norm["extraction_ms"],
                    "llm_ms": norm_llm.get("wall_ms", 0.0),
                    "total_ms": norm_total_ms,
                    "raw_tokens_estimated": norm["raw_tokens_estimated"],
                    "payload_tokens_tiktoken": norm_prompt_tokens_est,
                    "api_prompt_tokens": api_prompt_norm,
                    "api_completion_tokens": norm_llm.get("api_output_tokens", 0),
                    "api_cost_usd": norm_llm.get("api_cost_usd"),
                    "payload_cost_est_usd": estimate_cost_usd(norm_prompt_tokens_est, norm_llm.get("api_output_tokens", 0), "claude-haiku-4-5"),
                    "truncated": norm["truncated"],
                    "score": norm_score,
                    "answer": norm_llm.get("answer", ""),
                },
                "skill": {
                    "strategy": report.discovery.preferred_strategy,
                    "format_used": report.pages_processed[0]["format_used"] if report.pages_processed else "error",
                    "wire_bytes": report.telemetry.wire_bytes,
                    "decoded_bytes": report.telemetry.decoded_bytes,
                    "http_requests": report.telemetry.http_requests,
                    "pages_fetched": report.telemetry.pages_fetched,
                    "network_ms": report.telemetry.network_ms,
                    "extraction_ms": report.telemetry.extraction_ms,
                    "optimization_ms": report.telemetry.optimization_ms,
                    "pipeline_ms": round(skill_pipeline_ms, 2),
                    "llm_ms": skill_llm.get("wall_ms", 0.0),
                    "total_ms": skill_total_ms,
                    "payload_tokens_tiktoken": skill_prompt_tokens_est,
                    "api_prompt_tokens": api_prompt_skill,
                    "api_completion_tokens": skill_llm.get("api_output_tokens", 0),
                    "api_cost_usd": skill_llm.get("api_cost_usd"),
                    "payload_cost_est_usd": estimate_cost_usd(skill_prompt_tokens_est, skill_llm.get("api_output_tokens", 0), "claude-haiku-4-5"),
                    "completeness_ratio": report.completeness.coverage_ratio,
                    "followups_tried": report.completeness.followup_urls_tried,
                    "warnings": report.warnings,
                    "score": skill_score,
                    "answer": skill_llm.get("answer", ""),
                },
                "deltas": {
                    "wire_bytes_saving_pct": wire_saving_pct,
                    "decoded_bytes_saving_pct": decoded_saving_pct,
                    "payload_tokens_saving_pct": payload_tok_saving_pct,
                    "api_prompt_tokens_saving_pct": api_tok_saving_pct,
                    "time_saving_pct": time_saving_pct,
                    "accuracy_delta_pp": round(skill_score["accuracy_pct"] - norm_score["accuracy_pct"], 1),
                },
            }
            results.append(row)
            print(
                f"   Normal: wire={norm['wire_bytes']:,}B, payload_tok={norm_prompt_tokens_est:,}, "
                f"api_tok={api_prompt_norm:,}, acc={norm_score['accuracy_pct']}%, time={norm_total_ms:.0f}ms\n"
                f"   Skill : wire={report.telemetry.wire_bytes:,}B ({wire_saving_pct:+.1f}%), "
                f"payload_tok={skill_prompt_tokens_est:,} ({payload_tok_saving_pct:+.1f}%), "
                f"api_tok={api_prompt_skill:,} ({api_tok_saving_pct:+.1f}%), "
                f"acc={skill_score['accuracy_pct']}%, time={skill_total_ms:.0f}ms ({time_saving_pct:+.1f}%)",
                flush=True,
            )

    # Aggregate summary
    n = len(results)
    tot_norm_wire = sum(r["normal"]["wire_bytes"] for r in results)
    tot_skill_wire = sum(r["skill"]["wire_bytes"] for r in results)
    tot_norm_dec = sum(r["normal"]["decoded_bytes"] for r in results)
    tot_skill_dec = sum(r["skill"]["decoded_bytes"] for r in results)
    tot_norm_ptok = sum(r["normal"]["payload_tokens_tiktoken"] for r in results)
    tot_skill_ptok = sum(r["skill"]["payload_tokens_tiktoken"] for r in results)
    tot_norm_apitok = sum(r["normal"]["api_prompt_tokens"] for r in results)
    tot_skill_apitok = sum(r["skill"]["api_prompt_tokens"] for r in results)
    tot_norm_ctok = sum(r["normal"]["api_completion_tokens"] for r in results)
    tot_skill_ctok = sum(r["skill"]["api_completion_tokens"] for r in results)
    tot_norm_ms = sum(r["normal"]["total_ms"] for r in results)
    tot_skill_ms = sum(r["skill"]["total_ms"] for r in results)
    tot_norm_facts = sum(r["normal"]["score"]["facts_found"] for r in results)
    tot_skill_facts = sum(r["skill"]["score"]["facts_found"] for r in results)
    tot_facts = sum(r["normal"]["score"]["total_facts"] for r in results)
    avg_norm_src = round(sum(r["normal"]["score"]["source_accuracy_pct"] for r in results) / n, 1)
    avg_skill_src = round(sum(r["skill"]["score"]["source_accuracy_pct"] for r in results) / n, 1)

    aggregate = {
        "sites_tested": n,
        "model": results[0]["normal"].get("model", LLM_MODEL_FLAG) if results else LLM_MODEL_FLAG,
        "total_facts_evaluated": tot_facts,
        "normal_totals": {
            "wire_bytes": tot_norm_wire,
            "decoded_bytes": tot_norm_dec,
            "http_requests": sum(r["normal"]["http_requests"] for r in results),
            "payload_tokens_tiktoken": tot_norm_ptok,
            "api_prompt_tokens": tot_norm_apitok,
            "api_completion_tokens": tot_norm_ctok,
            "total_ms": round(tot_norm_ms, 2),
            "facts_found": tot_norm_facts,
            "facts_missing": tot_facts - tot_norm_facts,
            "accuracy_pct": round(tot_norm_facts / max(tot_facts, 1) * 100.0, 2),
            "avg_source_accuracy_pct": avg_norm_src,
            "api_cost_usd": round(sum((r["normal"]["api_cost_usd"] or 0.0) for r in results), 6),
            "list_price_cost_usd": estimate_cost_usd(tot_norm_apitok, tot_norm_ctok, "claude-haiku-4-5"),
        },
        "skill_totals": {
            "wire_bytes": tot_skill_wire,
            "decoded_bytes": tot_skill_dec,
            "http_requests": sum(r["skill"]["http_requests"] for r in results),
            "payload_tokens_tiktoken": tot_skill_ptok,
            "api_prompt_tokens": tot_skill_apitok,
            "api_completion_tokens": tot_skill_ctok,
            "total_ms": round(tot_skill_ms, 2),
            "facts_found": tot_skill_facts,
            "facts_missing": tot_facts - tot_skill_facts,
            "accuracy_pct": round(tot_skill_facts / max(tot_facts, 1) * 100.0, 2),
            "avg_source_accuracy_pct": avg_skill_src,
            "api_cost_usd": round(sum((r["skill"]["api_cost_usd"] or 0.0) for r in results), 6),
            "list_price_cost_usd": estimate_cost_usd(tot_skill_apitok, tot_skill_ctok, "claude-haiku-4-5"),
        },
        "overall_savings": {
            "wire_bytes_saving_pct": round((1.0 - tot_skill_wire / max(tot_norm_wire, 1)) * 100.0, 2),
            "decoded_bytes_saving_pct": round((1.0 - tot_skill_dec / max(tot_norm_dec, 1)) * 100.0, 2),
            "payload_tokens_saving_pct": round((1.0 - tot_skill_ptok / max(tot_norm_ptok, 1)) * 100.0, 2),
            "api_prompt_tokens_saving_pct": round((1.0 - tot_skill_apitok / max(tot_norm_apitok, 1)) * 100.0, 2),
            "time_saving_pct": round((1.0 - tot_skill_ms / max(tot_norm_ms, 1)) * 100.0, 2),
            "accuracy_delta_pp": round((tot_skill_facts - tot_norm_facts) / max(tot_facts, 1) * 100.0, 2),
        },
    }

    payload = {"aggregate": aggregate, "results": results}
    out_path = RESULTS_DIR / "ab_benchmark_results.json"
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== AGGREGATE SUMMARY ===")
    print(json.dumps(aggregate, indent=2, ensure_ascii=False))
    print(f"\nSaved to {out_path}")
    return payload


if __name__ == "__main__":
    run_all()
