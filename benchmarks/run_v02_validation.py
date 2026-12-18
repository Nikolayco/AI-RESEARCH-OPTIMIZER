#!/usr/bin/env python3
"""V0.2 Independent Validation Suite for AI Research Optimizer.

Implements:
1. Same 10 websites & 30 questions (75 ground-truth facts) from benchmarks/sites.json.
2. Equal-scope parity baseline when ARO fetches follow-up sub-pages.
3. 5x independent repeated trials per site reporting Cold Cache, Warm Local Cache,
   and Forced Conditional Revalidation (HTTP 304) separately with mean, median, min, max.
4. Separate measurement of network transfer, token usage, API cost, CPU time, peak Python
   memory (tracemalloc), and wall-clock duration (honestly reporting hardware RAPL energy
   sensor availability without fabricating Watt/Joule figures).
5. Multi-layer accuracy evaluation:
   - Preserved V0.1.0 rule-based scorer + V0.2 markdown-normalized rule-based scorer
   - Independent blind structured LLM judge per question (source_evidence, model_answer,
     missing_info, incorrect_info, source_accuracy, verdict)
   - Blank human evaluation rubric CSV for independent human review (never fabricated)
6. Raw JSON and CSV artifacts saved under benchmarks/results/v0.2/ plus V0.1.0 vs V0.2 comparison.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from bs4 import BeautifulSoup
from markdownify import markdownify as html_to_md
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aro import __version__ as ARO_VERSION  # noqa: E402
from aro.pipeline import ResearchPipeline  # noqa: E402
from aro.telemetry import count_tokens, estimate_cost_usd  # noqa: E402

RESULTS_DIR = ROOT / "benchmarks" / "results" / "v0.2"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)
V01_RESULTS_PATH = ROOT / "benchmarks" / "results" / "ab_benchmark_results.json"

LLM_MODEL_FLAG = "haiku"
JUDGE_MODEL_FLAG = "haiku"
NORMAL_MAX_CHARS = 120_000

SYSTEM_PROMPT = (
    "You are a precise research analyst. Answer each numbered question strictly using ONLY the "
    "provided source content. Include exact numbers, units, names, and cite the exact source URL. "
    "If a detail is absent from the provided text, explicitly write 'Not found in provided source'."
)

JUDGE_SYSTEM_PROMPT = (
    "You are an independent, strict factual auditor evaluating a model's answers against a source excerpt. "
    "Return ONLY valid JSON with no markdown fences or commentary. "
    "For each numbered question, inspect: source_evidence (brief exact facts/numbers found in source), "
    "model_answer (brief summary of what the model answered), missing_info (list of strings of key facts "
    "present in source or required by the question that the model omitted), incorrect_info (list of strings "
    "of any factually wrong or hallucinated claims), source_accuracy ('exact_url' | 'domain_only' | 'missing_or_wrong'), "
    "and verdict ('correct' | 'partial' | 'incorrect')."
)


def check_rapl_availability() -> dict[str, Any]:
    """Honestly check whether Linux Intel RAPL energy counters are readable without elevating privileges."""
    rapl_path = Path("/sys/class/powercap/intel-rapl/intel-rapl:0/energy_uj")
    if not rapl_path.exists():
        return {"available": False, "path": str(rapl_path), "reason": "RAPL sysfs interface not present on host"}
    try:
        rapl_path.read_text(encoding="utf-8")
        return {"available": True, "path": str(rapl_path), "reason": "readable"}
    except PermissionError:
        return {
            "available": False,
            "path": str(rapl_path),
            "reason": "Permission denied for non-root user; hardware energy is NOT measured or fabricated",
        }
    except OSError as exc:
        return {"available": False, "path": str(rapl_path), "reason": str(exc)}


def summarize_stats(values: list[float]) -> dict[str, float]:
    if not values:
        return {"mean": 0.0, "median": 0.0, "min": 0.0, "max": 0.0}
    return {
        "mean": round(statistics.mean(values), 2),
        "median": round(statistics.median(values), 2),
        "min": round(min(values), 2),
        "max": round(max(values), 2),
    }


def _fetch_one_normal(client: httpx.Client, url: str) -> dict[str, Any]:
    t0 = time.perf_counter()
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

    return {
        "url": url,
        "final_url": final_url,
        "status_code": resp.status_code,
        "content_type": ct,
        "wire_bytes": wire_bytes,
        "decoded_bytes": decoded_bytes,
        "network_ms": net_ms,
        "extraction_ms": ex_ms,
        "raw_tokens_estimated": raw_tokens,
        "full_text": full_text,
    }


def normal_fetch_baseline(url: str, extra_urls: list[str] | None = None) -> dict[str, Any]:
    """Normal browser-like HTML/PDF GET with CPU time and peak Python heap measurement.

    When extra_urls is provided, fetches those exact follow-up pages too for equal-scope parity.
    """
    t_start = time.perf_counter()
    t_cpu_start = time.process_time()
    started = not tracemalloc.is_tracing()
    if started:
        tracemalloc.start()
    try:
        pages: list[dict[str, Any]] = []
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
            pages.append(_fetch_one_normal(client, url))
            for eu in extra_urls or []:
                if eu and eu != url and eu != pages[0]["final_url"]:
                    try:
                        pages.append(_fetch_one_normal(client, eu))
                    except Exception:
                        continue

        combined_parts = []
        for idx, p in enumerate(pages):
            header = f"\n\n--- Source Page {idx + 1}: {p['final_url']} ---\n\n" if len(pages) > 1 else ""
            combined_parts.append(header + p["full_text"])
        full_text = "".join(combined_parts).strip()

        truncated = len(full_text) > NORMAL_MAX_CHARS
        payload_text = full_text[:NORMAL_MAX_CHARS]
        if truncated:
            payload_text += "\n\n[Truncated at 120,000 characters due to prompt size cap]"
        payload_tokens = count_tokens(payload_text)

        _, peak_bytes = tracemalloc.get_traced_memory()
        total_ms = (time.perf_counter() - t_start) * 1000.0
        cpu_ms = (time.process_time() - t_cpu_start) * 1000.0
    finally:
        if started:
            tracemalloc.stop()

    return {
        "final_url": pages[0]["final_url"],
        "urls_fetched": [p["final_url"] for p in pages],
        "status_code": pages[0]["status_code"],
        "wire_bytes": sum(p["wire_bytes"] for p in pages),
        "decoded_bytes": sum(p["decoded_bytes"] for p in pages),
        "http_requests": len(pages),
        "pages_fetched": len(pages),
        "network_ms": round(sum(p["network_ms"] for p in pages), 2),
        "extraction_ms": round(sum(p["extraction_ms"] for p in pages), 2),
        "pipeline_ms": round(total_ms, 2),
        "cpu_time_ms": round(cpu_ms, 2),
        "peak_memory_kb": round(peak_bytes / 1024.0, 2),
        "raw_tokens_estimated": sum(p["raw_tokens_estimated"] for p in pages),
        "payload_text": payload_text,
        "payload_tokens_estimated": payload_tokens,
        "truncated": truncated,
    }


def call_codex(prompt_text: str, system_prompt: str = SYSTEM_PROMPT, model: str = "") -> dict[str, Any]:
    """Invoke OpenAI Codex CLI non-interactively via stdin and return ground-truth API token usage."""
    t0 = time.perf_counter()
    combined_prompt = f"{system_prompt}\n\n---\n\n{prompt_text}"
    cmd = [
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
    ]
    if model:
        cmd.extend(["--model", model])
    proc = subprocess.run(cmd, input=combined_prompt, capture_output=True, text=True, timeout=180)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or proc.stdout)[:400], "wall_ms": round(elapsed_ms, 2)}

    messages: list[str] = []
    usage: dict[str, Any] = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        item = ev.get("item", {})
        if item.get("type") == "agent_message" and item.get("text"):
            messages.append(item["text"])
        if ev.get("type") == "turn.completed" and isinstance(ev.get("usage"), dict):
            usage = ev["usage"]

    answer = "\n".join(messages).strip()
    api_input = int(usage.get("input_tokens", 0))
    cache_read = int(usage.get("cached_input_tokens", 0))
    cache_create = int(usage.get("cache_write_input_tokens", 0))
    api_output = int(usage.get("output_tokens", 0))
    return {
        "ok": bool(answer) and api_input > 0,
        "model": model or "codex-default",
        "answer": answer,
        "api_prompt_tokens_total": api_input,
        "api_input_tokens": api_input,
        "api_cache_creation_tokens": cache_create,
        "api_cache_read_tokens": cache_read,
        "api_output_tokens": api_output,
        "api_cost_usd": None,
        "wall_ms": round(elapsed_ms, 2),
    }


def call_llm(
    prompt_text: str,
    system_prompt: str = SYSTEM_PROMPT,
    backend: str = "codex",
    model: str = "",
) -> dict[str, Any]:
    if backend == "codex":
        return call_codex(prompt_text, system_prompt=system_prompt, model=model)
    res = call_claude(prompt_text, system_prompt=system_prompt, model=model or LLM_MODEL_FLAG)
    if backend == "auto" and not res.get("ok"):
        return call_codex(prompt_text, system_prompt=system_prompt, model="")
    return res


def call_claude(prompt_text: str, system_prompt: str = SYSTEM_PROMPT, model: str = LLM_MODEL_FLAG) -> dict[str, Any]:
    t0 = time.perf_counter()
    cmd = [
        "claude",
        "-p",
        "--model",
        model,
        "--output-format",
        "json",
        "--system-prompt",
        system_prompt,
        "--strict-mcp-config",
        "--mcp-config",
        '{"mcpServers":{}}',
        "--tools",
        "",
        "--no-session-persistence",
        "--max-turns",
        "1",
    ]
    proc = subprocess.run(cmd, input=prompt_text, capture_output=True, text=True, timeout=120)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or proc.stdout)[:400], "wall_ms": round(elapsed_ms, 2)}

    data = json.loads(proc.stdout)
    usage = data.get("usage", {})
    model_usage = data.get("modelUsage", {})
    model_name = next(iter(model_usage.keys()), model)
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
        "wall_ms": round(elapsed_ms, 2),
    }


def score_answer(answer: str, facts: list[dict[str, Any]], expected_url: str, v02_normalize: bool = True) -> dict[str, Any]:
    """Objective ground-truth fact scorer + source URL citation verifier (applied identically to A & B)."""
    ans_l = answer.lower()
    if v02_normalize:
        # Strip markdown emphasis so "**64 vCPUs**" matches "64 vcpu" identically for A and B
        ans_clean = re.sub(r"[*_`]", "", ans_l)
        ans_clean = re.sub(r"\bvcpus\b", "vcpu", ans_clean)
    else:
        ans_clean = ans_l

    ans_norm = re.sub(r"[\u2010-\u2015\u2212]", "-", ans_clean).replace(",", "")
    ans_compact = re.sub(r"(\d)\s+(gb|tb|mb|mib|kb|kg|ms|nm|cc|hp|kw|w|vcpu|gbps|nits)\b", r"\1\2", ans_norm)
    found_facts: list[str] = []
    missing_facts: list[str] = []

    for f in facts:
        patterns = f["patterns"]
        norm_pats = [
            re.sub(r"(\d)\s+(gb|tb|mb|mib|kb|kg|ms|nm|cc|hp|kw|w|vcpu|gbps|nits)\b", r"\1\2", p.lower().replace(",", ""))
            for p in patterns
        ]
        if f["id"] in ("boot_max", "drive", "stock", "html_tokens", "md_tokens", "term", "cni"):
            matched = any(p in ans_compact for p in norm_pats)
        elif f["id"] == "cpu_gpu":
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


def judge_answers_structured(
    site: dict[str, Any],
    source_excerpt: str,
    model_answer: str,
    llm_backend: str = "codex",
) -> dict[str, Any]:
    """Independent structured evaluation layer checking source evidence, model answer, missing info,
    incorrect info, and source accuracy per question."""
    q_block = "\n".join(f"{i}. {q}" for i, q in enumerate(site["questions"], start=1))
    fact_labels = "\n".join(f"- {f['id']}: {f['label']}" for f in site["ground_truth_facts"])
    prompt = (
        f"Target URL: {site['url']}\n\n"
        f"Questions:\n{q_block}\n\n"
        f"Reference Ground-Truth Checklist:\n{fact_labels}\n\n"
        f"Source Excerpt (truncated to 14,000 chars if longer):\n{source_excerpt[:14000]}\n\n"
        f"Candidate Model Answer:\n{model_answer}\n\n"
        f"Return a JSON object with schema:\n"
        f'{{"questions": [{{"question_number": 1, "source_evidence": "...", "model_answer": "...", '
        f'"missing_info": ["..."], "incorrect_info": ["..."], '
        f'"source_accuracy": "exact_url|domain_only|missing_or_wrong", "verdict": "correct|partial|incorrect"}}]}}'
    )
    res = call_llm(prompt, system_prompt=JUDGE_SYSTEM_PROMPT, backend=llm_backend)
    if not res.get("ok"):
        return {"ok": False, "error": res.get("error", "judge call failed"), "questions": []}

    raw_text = res.get("answer", "").strip()
    # Strip accidental markdown JSON fences if present
    raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
    raw_text = re.sub(r"\s*```$", "", raw_text)
    try:
        parsed = json.loads(raw_text)
        q_list = parsed.get("questions", [])
        correct = sum(1 for q in q_list if q.get("verdict") == "correct")
        partial = sum(1 for q in q_list if q.get("verdict") == "partial")
        incorrect = sum(1 for q in q_list if q.get("verdict") == "incorrect")
        hallucinations = sum(len(q.get("incorrect_info") or []) for q in q_list)
        return {
            "ok": True,
            "questions": q_list,
            "correct_count": correct,
            "partial_count": partial,
            "incorrect_count": incorrect,
            "hallucination_items": hallucinations,
        }
    except Exception as exc:
        return {"ok": False, "error": f"JSON parse error: {exc}", "raw": raw_text[:400], "questions": []}


def build_llm_prompt(url: str, questions: list[str], context_text: str) -> str:
    q_block = "\n".join(f"{i}. {q}" for i, q in enumerate(questions, start=1))
    return (
        f"Target URL: {url}\n\n"
        f"Questions:\n{q_block}\n\n"
        f"Source Content:\n{context_text}\n\n"
        f"Provide concise, factual answers to all {len(questions)} questions with the exact source URL."
    )


def run_validation(trials: int = 5, skip_judge: bool = False, llm_backend: str = "auto", reuse_trials: bool = False) -> dict[str, Any]:
    sites = json.loads((ROOT / "benchmarks" / "sites.json").read_text(encoding="utf-8"))
    rapl_info = check_rapl_availability()

    existing_trials_by_site: dict[str, list[dict[str, Any]]] = {}
    if reuse_trials and (RESULTS_DIR / "v02_trials_raw.json").exists():
        raw_prev = json.loads((RESULTS_DIR / "v02_trials_raw.json").read_text(encoding="utf-8"))
        for row in raw_prev:
            existing_trials_by_site.setdefault(row["site_id"], []).append(row)
        print(f"Reusing {len(raw_prev)} completed trial records from v02_trials_raw.json", flush=True)

    all_trial_rows: list[dict[str, Any]] = []
    site_summaries: list[dict[str, Any]] = []
    human_rubric_rows: list[dict[str, Any]] = []

    print(f"=== AI Research Optimizer V{ARO_VERSION} Independent Validation ({trials}x trials x {len(sites)} sites, llm={llm_backend}) ===", flush=True)
    print(f"RAPL hardware energy sensor: {rapl_info['reason']}", flush=True)

    with tempfile.TemporaryDirectory(prefix="aro_v02_bench_") as tmp:
        for idx, site in enumerate(sites, start=1):
            url = site["url"]
            questions = site["questions"]
            query = " ".join(questions)
            facets = site["facets"]
            print(f"\n[{idx}/{len(sites)}] {site['site_name']} ({site['sector']})...", flush=True)

            site_trials: list[dict[str, Any]] = []
            # Keep trial 1 contexts for LLM evaluation & judge
            t1_aro_md = ""
            t1_aro_hash = ""
            t1_norm_single_payload = ""
            t1_norm_single_url = url
            t1_norm_parity_payload = ""
            t1_norm_parity_url = url
            t1_followups: list[str] = []
            t1_strategy = ""
            t1_format = ""
            t1_conflicts = 0
            t1_warnings: list[str] = []
            warm_context_identical_count = 0

            if reuse_trials and site["id"] in existing_trials_by_site:
                site_trials = existing_trials_by_site[site["id"]]
                all_trial_rows.extend(site_trials)
                warm_context_identical_count = sum(1 for t in site_trials if t["aro_warm"].get("context_identical_to_cold"))
                # Fetch single context pair for LLM evaluation & judge
                trial_cache = Path(tmp) / f"{site['id']}_ctx.sqlite3"
                pipe = ResearchPipeline(cache_path=trial_cache, use_cache=True, max_tokens=2600, max_followups=1, timeout=20.0, model_for_pricing="claude-haiku-4-5")
                r_cold = pipe.research(url=url, query=query, required_facets=facets)
                cold_followups = list(r_cold.completeness.followup_urls_tried)
                norm_single = normal_fetch_baseline(url)
                norm_parity = normal_fetch_baseline(url, extra_urls=cold_followups) if cold_followups else norm_single
                t1_aro_md = r_cold.optimized_context.markdown
                t1_norm_single_payload = norm_single["payload_text"]
                t1_norm_single_url = norm_single["final_url"]
                t1_norm_parity_payload = norm_parity["payload_text"]
                t1_norm_parity_url = norm_parity["final_url"]
                t1_followups = cold_followups
                t1_strategy = r_cold.discovery.preferred_strategy
                t1_format = r_cold.pages_processed[0]["format_used"] if r_cold.pages_processed else "error"
                t1_conflicts = len(r_cold.optimized_context.conflicts)
                t1_warnings = list(r_cold.warnings)
            else:
                for trial_num in range(1, trials + 1):
                    trial_cache = Path(tmp) / f"{site['id']}_t{trial_num}.sqlite3"

                    # 1. ARO Cold Cache
                    pipe = ResearchPipeline(
                        cache_path=trial_cache,
                        use_cache=True,
                        max_tokens=2600,
                        max_followups=1,
                        timeout=20.0,
                        model_for_pricing="claude-haiku-4-5",
                    )
                    r_cold = pipe.research(url=url, query=query, required_facets=facets)
                    cold_followups = list(r_cold.completeness.followup_urls_tried)
                    cold_hash = hashlib.sha256(r_cold.optimized_context.markdown.encode("utf-8")).hexdigest()
                    cold_prompt_tok = count_tokens(build_llm_prompt(url, questions, r_cold.optimized_context.markdown))

                    # 2. ARO Warm Local Cache (immediately reusing populated SQLite cache)
                    r_warm = pipe.research(url=url, query=query, required_facets=facets)
                    warm_hash = hashlib.sha256(r_warm.optimized_context.markdown.encode("utf-8")).hexdigest()
                    if warm_hash == cold_hash:
                        warm_context_identical_count += 1
                    warm_prompt_tok = count_tokens(build_llm_prompt(url, questions, r_warm.optimized_context.markdown))

                    # 3. ARO Forced Conditional Revalidation (HTTP 304 / If-None-Match)
                    r_reval = pipe.research(url=url, query=query, required_facets=facets, force_revalidate=True)
                    reval_prompt_tok = count_tokens(build_llm_prompt(url, questions, r_reval.optimized_context.markdown))

                    # 4. Normal Single-Page Baseline (cold)
                    norm_single = normal_fetch_baseline(url)
                    norm_single_prompt_tok = count_tokens(build_llm_prompt(norm_single["final_url"], questions, norm_single["payload_text"]))

                    # 5. Equal-Scope Parity Baseline (fetches exact same follow-ups ARO fetched, if any)
                    if cold_followups:
                        norm_parity = normal_fetch_baseline(url, extra_urls=cold_followups)
                        norm_parity_prompt_tok = count_tokens(
                            build_llm_prompt(norm_parity["final_url"], questions, norm_parity["payload_text"])
                        )
                    else:
                        norm_parity = norm_single
                        norm_parity_prompt_tok = norm_single_prompt_tok

                    if trial_num == 1:
                        t1_aro_md = r_cold.optimized_context.markdown
                        t1_aro_hash = cold_hash
                        t1_norm_single_payload = norm_single["payload_text"]
                        t1_norm_single_url = norm_single["final_url"]
                        t1_norm_parity_payload = norm_parity["payload_text"]
                        t1_norm_parity_url = norm_parity["final_url"]
                        t1_followups = cold_followups
                        t1_strategy = r_cold.discovery.preferred_strategy
                        t1_format = r_cold.pages_processed[0]["format_used"] if r_cold.pages_processed else "error"
                        t1_conflicts = len(r_cold.optimized_context.conflicts)
                        t1_warnings = list(r_cold.warnings)

                    t_row = {
                        "site_id": site["id"],
                        "site_name": site["site_name"],
                        "sector": site["sector"],
                        "trial": trial_num,
                        "followups_count": len(cold_followups),
                        "followups_urls": cold_followups,
                        "normal_single": {
                            "wire_bytes": norm_single["wire_bytes"],
                            "decoded_bytes": norm_single["decoded_bytes"],
                            "http_requests": norm_single["http_requests"],
                            "pages_fetched": norm_single["pages_fetched"],
                            "network_ms": norm_single["network_ms"],
                            "extraction_ms": norm_single["extraction_ms"],
                            "pipeline_ms": norm_single["pipeline_ms"],
                            "cpu_time_ms": norm_single["cpu_time_ms"],
                            "peak_memory_kb": norm_single["peak_memory_kb"],
                            "payload_tokens_tiktoken": norm_single_prompt_tok,
                        },
                        "normal_parity": {
                            "wire_bytes": norm_parity["wire_bytes"],
                            "decoded_bytes": norm_parity["decoded_bytes"],
                            "http_requests": norm_parity["http_requests"],
                            "pages_fetched": norm_parity["pages_fetched"],
                            "network_ms": norm_parity["network_ms"],
                            "extraction_ms": norm_parity["extraction_ms"],
                            "pipeline_ms": norm_parity["pipeline_ms"],
                            "cpu_time_ms": norm_parity["cpu_time_ms"],
                            "peak_memory_kb": norm_parity["peak_memory_kb"],
                            "payload_tokens_tiktoken": norm_parity_prompt_tok,
                        },
                        "aro_cold": {
                            "wire_bytes": r_cold.telemetry.wire_bytes,
                            "decoded_bytes": r_cold.telemetry.decoded_bytes,
                            "http_requests": r_cold.telemetry.http_requests,
                            "pages_fetched": r_cold.telemetry.pages_fetched,
                            "network_ms": r_cold.telemetry.network_ms,
                            "extraction_ms": r_cold.telemetry.extraction_ms,
                            "optimization_ms": r_cold.telemetry.optimization_ms,
                            "pipeline_ms": r_cold.telemetry.total_ms,
                            "cpu_time_ms": r_cold.telemetry.cpu_time_ms,
                            "peak_memory_kb": r_cold.telemetry.peak_memory_kb,
                            "payload_tokens_tiktoken": cold_prompt_tok,
                            "completeness_ratio": r_cold.completeness.coverage_ratio,
                            "conflicts_count": len(r_cold.optimized_context.conflicts),
                        },
                        "aro_warm": {
                            "wire_bytes": r_warm.telemetry.wire_bytes,
                            "decoded_bytes": r_warm.telemetry.decoded_bytes,
                            "http_requests": r_warm.telemetry.http_requests,
                            "local_cache_hits": r_warm.telemetry.local_cache_hits,
                            "pipeline_ms": r_warm.telemetry.total_ms,
                            "cpu_time_ms": r_warm.telemetry.cpu_time_ms,
                            "peak_memory_kb": r_warm.telemetry.peak_memory_kb,
                            "payload_tokens_tiktoken": warm_prompt_tok,
                            "context_identical_to_cold": warm_hash == cold_hash,
                        },
                        "aro_revalidate": {
                            "wire_bytes": r_reval.telemetry.wire_bytes,
                            "decoded_bytes": r_reval.telemetry.decoded_bytes,
                            "http_requests": r_reval.telemetry.http_requests,
                            "http_304_hits": r_reval.telemetry.http_304_hits,
                            "local_cache_hits": r_reval.telemetry.local_cache_hits,
                            "pipeline_ms": r_reval.telemetry.total_ms,
                            "cpu_time_ms": r_reval.telemetry.cpu_time_ms,
                            "peak_memory_kb": r_reval.telemetry.peak_memory_kb,
                            "payload_tokens_tiktoken": reval_prompt_tok,
                        },
                    }
                    site_trials.append(t_row)
                    all_trial_rows.append(t_row)

            # LLM evaluation (Trial 1 contexts)
            print(f"   Running LLM evaluation via {llm_backend} (Normal, Parity, ARO)...", flush=True)
            norm_s_llm = call_llm(build_llm_prompt(t1_norm_single_url, questions, t1_norm_single_payload), backend=llm_backend)
            if t1_followups:
                norm_p_llm = call_llm(build_llm_prompt(t1_norm_parity_url, questions, t1_norm_parity_payload), backend=llm_backend)
            else:
                norm_p_llm = norm_s_llm
            aro_llm = call_llm(build_llm_prompt(url, questions, t1_aro_md), backend=llm_backend)

            norm_s_v01 = score_answer(norm_s_llm.get("answer", ""), site["ground_truth_facts"], t1_norm_single_url, v02_normalize=False)
            norm_s_v02 = score_answer(norm_s_llm.get("answer", ""), site["ground_truth_facts"], t1_norm_single_url, v02_normalize=True)
            norm_p_v02 = score_answer(norm_p_llm.get("answer", ""), site["ground_truth_facts"], t1_norm_parity_url, v02_normalize=True)
            aro_v01 = score_answer(aro_llm.get("answer", ""), site["ground_truth_facts"], url, v02_normalize=False)
            aro_v02 = score_answer(aro_llm.get("answer", ""), site["ground_truth_facts"], url, v02_normalize=True)

            # Independent structured judge (blind per method)
            if not skip_judge:
                print(f"   Running independent structured judge via {llm_backend}...", flush=True)
                judge_norm = judge_answers_structured(site, t1_norm_parity_payload, norm_p_llm.get("answer", ""), llm_backend=llm_backend)
                judge_aro = judge_answers_structured(site, t1_aro_md, aro_llm.get("answer", ""), llm_backend=llm_backend)
            else:
                judge_norm = {"ok": False, "skipped": True, "questions": []}
                judge_aro = {"ok": False, "skipped": True, "questions": []}

            # Populate human evaluation rubric CSV rows (blank human scores — never fabricated)
            for q_idx, q_text in enumerate(questions, start=1):
                human_rubric_rows.append(
                    {
                        "site_id": site["id"],
                        "site_name": site["site_name"],
                        "url": url,
                        "question_number": q_idx,
                        "question": q_text,
                        "ground_truth_facts": "; ".join(f["label"] for f in site["ground_truth_facts"]),
                        "normal_parity_answer": norm_p_llm.get("answer", "").replace("\n", " "),
                        "aro_answer": aro_llm.get("answer", "").replace("\n", " "),
                        "human_score_normal_0_to_2": "",
                        "human_score_aro_0_to_2": "",
                        "human_incorrect_info_normal": "",
                        "human_incorrect_info_aro": "",
                        "human_reviewer_notes": "",
                    }
                )

            def _agg_mode(mode_key: str, fields: list[str]) -> dict[str, Any]:
                return {f: summarize_stats([t[mode_key][f] for t in site_trials]) for f in fields}

            ns_stats = _agg_mode("normal_single", ["wire_bytes", "decoded_bytes", "pipeline_ms", "cpu_time_ms", "peak_memory_kb", "payload_tokens_tiktoken"])
            np_stats = _agg_mode("normal_parity", ["wire_bytes", "decoded_bytes", "pipeline_ms", "cpu_time_ms", "peak_memory_kb", "payload_tokens_tiktoken"])
            ac_stats = _agg_mode("aro_cold", ["wire_bytes", "decoded_bytes", "pipeline_ms", "cpu_time_ms", "peak_memory_kb", "payload_tokens_tiktoken"])
            aw_stats = _agg_mode("aro_warm", ["wire_bytes", "decoded_bytes", "pipeline_ms", "cpu_time_ms", "peak_memory_kb", "payload_tokens_tiktoken", "local_cache_hits"])
            ar_stats = _agg_mode("aro_revalidate", ["wire_bytes", "decoded_bytes", "pipeline_ms", "cpu_time_ms", "peak_memory_kb", "http_304_hits"])

            site_summary = {
                "id": site["id"],
                "sector": site["sector"],
                "site_name": site["site_name"],
                "url": url,
                "trials": trials,
                "strategy": t1_strategy,
                "format_used": t1_format,
                "followups_fetched": t1_followups,
                "parity_distinct_from_single": bool(t1_followups),
                "warm_context_identical_trials": warm_context_identical_count,
                "aro_conflicts_count": t1_conflicts,
                "aro_warnings": t1_warnings,
                "stats": {
                    "normal_single": ns_stats,
                    "normal_parity": np_stats,
                    "aro_cold": ac_stats,
                    "aro_warm": aw_stats,
                    "aro_revalidate": ar_stats,
                },
                "llm": {
                    "normal_single": {
                        "api_prompt_tokens": norm_s_llm.get("api_prompt_tokens_total", 0),
                        "api_completion_tokens": norm_s_llm.get("api_output_tokens", 0),
                        "api_cost_usd": norm_s_llm.get("api_cost_usd"),
                        "list_price_cost_usd": estimate_cost_usd(
                            norm_s_llm.get("api_prompt_tokens_total", 0),
                            norm_s_llm.get("api_output_tokens", 0),
                            "claude-haiku-4-5",
                        ),
                        "llm_ms": norm_s_llm.get("wall_ms", 0.0),
                        "score_v01": norm_s_v01,
                        "score_v02": norm_s_v02,
                        "answer": norm_s_llm.get("answer", ""),
                    },
                    "normal_parity": {
                        "api_prompt_tokens": norm_p_llm.get("api_prompt_tokens_total", 0),
                        "api_completion_tokens": norm_p_llm.get("api_output_tokens", 0),
                        "api_cost_usd": norm_p_llm.get("api_cost_usd"),
                        "list_price_cost_usd": estimate_cost_usd(
                            norm_p_llm.get("api_prompt_tokens_total", 0),
                            norm_p_llm.get("api_output_tokens", 0),
                            "claude-haiku-4-5",
                        ),
                        "llm_ms": norm_p_llm.get("wall_ms", 0.0),
                        "score_v02": norm_p_v02,
                        "judge": judge_norm,
                        "answer": norm_p_llm.get("answer", ""),
                    },
                    "aro": {
                        "api_prompt_tokens": aro_llm.get("api_prompt_tokens_total", 0),
                        "api_completion_tokens": aro_llm.get("api_output_tokens", 0),
                        "api_cost_usd": aro_llm.get("api_cost_usd"),
                        "list_price_cost_usd": estimate_cost_usd(
                            aro_llm.get("api_prompt_tokens_total", 0),
                            aro_llm.get("api_output_tokens", 0),
                            "claude-haiku-4-5",
                        ),
                        "llm_ms": aro_llm.get("wall_ms", 0.0),
                        "score_v01": aro_v01,
                        "score_v02": aro_v02,
                        "judge": judge_aro,
                        "answer": aro_llm.get("answer", ""),
                    },
                },
            }
            site_summaries.append(site_summary)

            print(
                f"   Normal Parity (mean): wire={np_stats['wire_bytes']['mean']:,.0f}B, "
                f"pipe={np_stats['pipeline_ms']['mean']:.0f}ms, cpu={np_stats['cpu_time_ms']['mean']:.0f}ms, "
                f"mem={np_stats['peak_memory_kb']['mean']:.0f}KB, api_tok={norm_p_llm.get('api_prompt_tokens_total',0):,}, "
                f"acc={norm_p_v02['accuracy_pct']}%\n"
                f"   ARO Cold      (mean): wire={ac_stats['wire_bytes']['mean']:,.0f}B, "
                f"pipe={ac_stats['pipeline_ms']['mean']:.0f}ms, cpu={ac_stats['cpu_time_ms']['mean']:.0f}ms, "
                f"mem={ac_stats['peak_memory_kb']['mean']:.0f}KB, api_tok={aro_llm.get('api_prompt_tokens_total',0):,}, "
                f"acc={aro_v02['accuracy_pct']}%, conflicts={t1_conflicts}\n"
                f"   ARO Warm      (mean): wire={aw_stats['wire_bytes']['mean']:,.0f}B, "
                f"pipe={aw_stats['pipeline_ms']['mean']:.0f}ms, 304_reval_wire={ar_stats['wire_bytes']['mean']:,.0f}B "
                f"(304 hits mean={ar_stats['http_304_hits']['mean']:.1f})",
                flush=True,
            )

    # Aggregate across 10 sites (trial-level sums for each trial 1..trials -> mean/median/min/max of 10-site totals)
    def _agg_total_across_trials(mode_key: str, field: str) -> dict[str, float]:
        per_trial_totals = []
        for t_idx in range(1, trials + 1):
            per_trial_totals.append(
                sum(r[mode_key][field] for r in all_trial_rows if r["trial"] == t_idx)
            )
        return summarize_stats(per_trial_totals)

    tot_facts = sum(s["llm"]["aro"]["score_v02"]["total_facts"] for s in site_summaries)
    ns_api_prompt = sum(s["llm"]["normal_single"]["api_prompt_tokens"] for s in site_summaries)
    np_api_prompt = sum(s["llm"]["normal_parity"]["api_prompt_tokens"] for s in site_summaries)
    aro_api_prompt = sum(s["llm"]["aro"]["api_prompt_tokens"] for s in site_summaries)
    ns_api_comp = sum(s["llm"]["normal_single"]["api_completion_tokens"] for s in site_summaries)
    np_api_comp = sum(s["llm"]["normal_parity"]["api_completion_tokens"] for s in site_summaries)
    aro_api_comp = sum(s["llm"]["aro"]["api_completion_tokens"] for s in site_summaries)

    ns_facts_v02 = sum(s["llm"]["normal_single"]["score_v02"]["facts_found"] for s in site_summaries)
    np_facts_v02 = sum(s["llm"]["normal_parity"]["score_v02"]["facts_found"] for s in site_summaries)
    aro_facts_v02 = sum(s["llm"]["aro"]["score_v02"]["facts_found"] for s in site_summaries)
    aro_facts_v01 = sum(s["llm"]["aro"]["score_v01"]["facts_found"] for s in site_summaries)

    judge_np_correct = sum(s["llm"]["normal_parity"]["judge"].get("correct_count", 0) for s in site_summaries)
    judge_np_partial = sum(s["llm"]["normal_parity"]["judge"].get("partial_count", 0) for s in site_summaries)
    judge_np_incorrect = sum(s["llm"]["normal_parity"]["judge"].get("incorrect_count", 0) for s in site_summaries)
    judge_np_halluc = sum(s["llm"]["normal_parity"]["judge"].get("hallucination_items", 0) for s in site_summaries)

    judge_aro_correct = sum(s["llm"]["aro"]["judge"].get("correct_count", 0) for s in site_summaries)
    judge_aro_partial = sum(s["llm"]["aro"]["judge"].get("partial_count", 0) for s in site_summaries)
    judge_aro_incorrect = sum(s["llm"]["aro"]["judge"].get("incorrect_count", 0) for s in site_summaries)
    judge_aro_halluc = sum(s["llm"]["aro"]["judge"].get("hallucination_items", 0) for s in site_summaries)

    # Load V0.1.0 baseline for direct comparison
    v01_ref = None
    if V01_RESULTS_PATH.exists():
        v01_data = json.loads(V01_RESULTS_PATH.read_text(encoding="utf-8"))
        v01_ref = v01_data.get("aggregate")

    ns_wire_tot = _agg_total_across_trials("normal_single", "wire_bytes")
    np_wire_tot = _agg_total_across_trials("normal_parity", "wire_bytes")
    ac_wire_tot = _agg_total_across_trials("aro_cold", "wire_bytes")
    aw_wire_tot = _agg_total_across_trials("aro_warm", "wire_bytes")
    ar_wire_tot = _agg_total_across_trials("aro_revalidate", "wire_bytes")

    ns_ptok_tot = _agg_total_across_trials("normal_single", "payload_tokens_tiktoken")
    np_ptok_tot = _agg_total_across_trials("normal_parity", "payload_tokens_tiktoken")
    ac_ptok_tot = _agg_total_across_trials("aro_cold", "payload_tokens_tiktoken")

    ns_pipe_tot = _agg_total_across_trials("normal_single", "pipeline_ms")
    np_pipe_tot = _agg_total_across_trials("normal_parity", "pipeline_ms")
    ac_pipe_tot = _agg_total_across_trials("aro_cold", "pipeline_ms")
    aw_pipe_tot = _agg_total_across_trials("aro_warm", "pipeline_ms")
    ar_pipe_tot = _agg_total_across_trials("aro_revalidate", "pipeline_ms")

    ns_cpu_tot = _agg_total_across_trials("normal_single", "cpu_time_ms")
    np_cpu_tot = _agg_total_across_trials("normal_parity", "cpu_time_ms")
    ac_cpu_tot = _agg_total_across_trials("aro_cold", "cpu_time_ms")
    aw_cpu_tot = _agg_total_across_trials("aro_warm", "cpu_time_ms")

    ns_mem_peak = summarize_stats([r["normal_single"]["peak_memory_kb"] for r in all_trial_rows])
    np_mem_peak = summarize_stats([r["normal_parity"]["peak_memory_kb"] for r in all_trial_rows])
    ac_mem_peak = summarize_stats([r["aro_cold"]["peak_memory_kb"] for r in all_trial_rows])
    aw_mem_peak = summarize_stats([r["aro_warm"]["peak_memory_kb"] for r in all_trial_rows])

    np_llm_ms_tot = round(sum(s["llm"]["normal_parity"]["llm_ms"] for s in site_summaries), 2)
    aro_llm_ms_tot = round(sum(s["llm"]["aro"]["llm_ms"] for s in site_summaries), 2)

    aggregate = {
        "aro_version": ARO_VERSION,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "environment": {
            "python": platform.python_version(),
            "os": f"{platform.system()} {platform.release()}",
            "machine": platform.machine(),
            "llm_backend": llm_backend,
            "llm_model_flag": "codex (gpt-5.6-luna, reasoning=low)" if llm_backend == "codex" else LLM_MODEL_FLAG,
            "judge_model_flag": "codex (gpt-5.6-luna, reasoning=low)" if llm_backend == "codex" else JUDGE_MODEL_FLAG,
            "hardware_energy_rapl": rapl_info,
        },
        "sites_tested": len(sites),
        "questions_tested": sum(len(s["questions"]) for s in sites),
        "trials_per_site": trials,
        "total_facts_evaluated": tot_facts,
        "ten_site_totals_across_trials": {
            "normal_single": {
                "wire_bytes": ns_wire_tot,
                "payload_tokens_tiktoken": ns_ptok_tot,
                "pipeline_ms": ns_pipe_tot,
                "cpu_time_ms": ns_cpu_tot,
                "peak_memory_kb_per_run": ns_mem_peak,
            },
            "normal_parity": {
                "wire_bytes": np_wire_tot,
                "payload_tokens_tiktoken": np_ptok_tot,
                "pipeline_ms": np_pipe_tot,
                "cpu_time_ms": np_cpu_tot,
                "peak_memory_kb_per_run": np_mem_peak,
                "llm_ms_total": np_llm_ms_tot,
                "end_to_end_ms_mean": round(np_pipe_tot["mean"] + np_llm_ms_tot, 2),
            },
            "aro_cold": {
                "wire_bytes": ac_wire_tot,
                "payload_tokens_tiktoken": ac_ptok_tot,
                "pipeline_ms": ac_pipe_tot,
                "cpu_time_ms": ac_cpu_tot,
                "peak_memory_kb_per_run": ac_mem_peak,
                "llm_ms_total": aro_llm_ms_tot,
                "end_to_end_ms_mean": round(ac_pipe_tot["mean"] + aro_llm_ms_tot, 2),
            },
            "aro_warm": {
                "wire_bytes": aw_wire_tot,
                "pipeline_ms": aw_pipe_tot,
                "cpu_time_ms": aw_cpu_tot,
                "peak_memory_kb_per_run": aw_mem_peak,
                "end_to_end_ms_mean": round(aw_pipe_tot["mean"] + aro_llm_ms_tot, 2),
            },
            "aro_revalidate_304": {
                "wire_bytes": ar_wire_tot,
                "pipeline_ms": ar_pipe_tot,
            },
        },
        "llm_and_accuracy": {
            "normal_single": {
                "api_prompt_tokens": ns_api_prompt,
                "api_completion_tokens": ns_api_comp,
                "list_price_cost_usd": estimate_cost_usd(ns_api_prompt, ns_api_comp, "claude-haiku-4-5"),
                "facts_found_v02": ns_facts_v02,
                "accuracy_pct_v02": round(ns_facts_v02 / max(tot_facts, 1) * 100.0, 2),
            },
            "normal_parity": {
                "api_prompt_tokens": np_api_prompt,
                "api_completion_tokens": np_api_comp,
                "list_price_cost_usd": estimate_cost_usd(np_api_prompt, np_api_comp, "claude-haiku-4-5"),
                "facts_found_v02": np_facts_v02,
                "accuracy_pct_v02": round(np_facts_v02 / max(tot_facts, 1) * 100.0, 2),
                "judge_correct": judge_np_correct,
                "judge_partial": judge_np_partial,
                "judge_incorrect": judge_np_incorrect,
                "judge_hallucination_items": judge_np_halluc,
            },
            "aro": {
                "api_prompt_tokens": aro_api_prompt,
                "api_completion_tokens": aro_api_comp,
                "list_price_cost_usd": estimate_cost_usd(aro_api_prompt, aro_api_comp, "claude-haiku-4-5"),
                "facts_found_v01_rules": aro_facts_v01,
                "accuracy_pct_v01_rules": round(aro_facts_v01 / max(tot_facts, 1) * 100.0, 2),
                "facts_found_v02": aro_facts_v02,
                "accuracy_pct_v02": round(aro_facts_v02 / max(tot_facts, 1) * 100.0, 2),
                "judge_correct": judge_aro_correct,
                "judge_partial": judge_aro_partial,
                "judge_incorrect": judge_aro_incorrect,
                "judge_hallucination_items": judge_aro_halluc,
            },
        },
        "savings_vs_normal_parity": {
            "cold_wire_bytes_saving_pct": round((1.0 - ac_wire_tot["mean"] / max(np_wire_tot["mean"], 1.0)) * 100.0, 2),
            "warm_wire_bytes_saving_pct": round((1.0 - aw_wire_tot["mean"] / max(np_wire_tot["mean"], 1.0)) * 100.0, 2),
            "revalidate_wire_bytes_saving_pct": round((1.0 - ar_wire_tot["mean"] / max(np_wire_tot["mean"], 1.0)) * 100.0, 2),
            "payload_tokens_saving_pct": round((1.0 - ac_ptok_tot["mean"] / max(np_ptok_tot["mean"], 1.0)) * 100.0, 2),
            "api_prompt_tokens_saving_pct": round((1.0 - aro_api_prompt / max(np_api_prompt, 1)) * 100.0, 2),
            "list_price_cost_saving_pct": round(
                (1.0 - estimate_cost_usd(aro_api_prompt, aro_api_comp, "claude-haiku-4-5")
                 / max(estimate_cost_usd(np_api_prompt, np_api_comp, "claude-haiku-4-5"), 1e-9)) * 100.0,
                2,
            ),
            "cold_pipeline_time_saving_pct": round((1.0 - ac_pipe_tot["mean"] / max(np_pipe_tot["mean"], 1.0)) * 100.0, 2),
            "warm_pipeline_time_saving_pct": round((1.0 - aw_pipe_tot["mean"] / max(np_pipe_tot["mean"], 1.0)) * 100.0, 2),
            "accuracy_delta_pp_v02": round((aro_facts_v02 - np_facts_v02) / max(tot_facts, 1) * 100.0, 2),
        },
        "v01_reference_aggregate": v01_ref,
    }

    # Save raw JSON artifacts
    (RESULTS_DIR / "v02_trials_raw.json").write_text(
        json.dumps(all_trial_rows, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (RESULTS_DIR / "v02_summary.json").write_text(
        json.dumps({"aggregate": aggregate, "sites": site_summaries}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # Save raw trials CSV
    trial_csv_path = RESULTS_DIR / "v02_trials_raw.csv"
    with trial_csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow([
            "site_id", "sector", "trial", "followups_count",
            "norm_single_wire_b", "norm_single_pipe_ms", "norm_single_cpu_ms", "norm_single_mem_kb", "norm_single_tok",
            "norm_parity_wire_b", "norm_parity_pipe_ms", "norm_parity_cpu_ms", "norm_parity_mem_kb", "norm_parity_tok",
            "aro_cold_wire_b", "aro_cold_pipe_ms", "aro_cold_cpu_ms", "aro_cold_mem_kb", "aro_cold_tok", "aro_cold_conflicts",
            "aro_warm_wire_b", "aro_warm_pipe_ms", "aro_warm_cpu_ms", "aro_warm_mem_kb", "aro_warm_cache_hits",
            "aro_reval_wire_b", "aro_reval_pipe_ms", "aro_reval_304_hits",
        ])
        for r in all_trial_rows:
            writer.writerow([
                r["site_id"], r["sector"], r["trial"], r["followups_count"],
                r["normal_single"]["wire_bytes"], r["normal_single"]["pipeline_ms"], r["normal_single"]["cpu_time_ms"], r["normal_single"]["peak_memory_kb"], r["normal_single"]["payload_tokens_tiktoken"],
                r["normal_parity"]["wire_bytes"], r["normal_parity"]["pipeline_ms"], r["normal_parity"]["cpu_time_ms"], r["normal_parity"]["peak_memory_kb"], r["normal_parity"]["payload_tokens_tiktoken"],
                r["aro_cold"]["wire_bytes"], r["aro_cold"]["pipeline_ms"], r["aro_cold"]["cpu_time_ms"], r["aro_cold"]["peak_memory_kb"], r["aro_cold"]["payload_tokens_tiktoken"], r["aro_cold"]["conflicts_count"],
                r["aro_warm"]["wire_bytes"], r["aro_warm"]["pipeline_ms"], r["aro_warm"]["cpu_time_ms"], r["aro_warm"]["peak_memory_kb"], r["aro_warm"]["local_cache_hits"],
                r["aro_revalidate"]["wire_bytes"], r["aro_revalidate"]["pipeline_ms"], r["aro_revalidate"]["http_304_hits"],
            ])

    # Save per-site summary CSV
    summary_csv_path = RESULTS_DIR / "v02_summary.csv"
    with summary_csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow([
            "site_id", "site_name", "strategy", "followups",
            "np_wire_mean", "np_wire_med", "ac_wire_mean", "ac_wire_med", "aw_wire_mean", "ar_wire_mean",
            "np_pipe_ms_mean", "ac_pipe_ms_mean", "aw_pipe_ms_mean",
            "np_cpu_ms_mean", "ac_cpu_ms_mean", "aw_cpu_ms_mean",
            "np_mem_kb_mean", "ac_mem_kb_mean", "aw_mem_kb_mean",
            "np_api_tok", "aro_api_tok", "np_acc_v02", "aro_acc_v02", "aro_conflicts",
        ])
        for s in site_summaries:
            st = s["stats"]
            writer.writerow([
                s["id"], s["site_name"], s["strategy"], len(s["followups_fetched"]),
                st["normal_parity"]["wire_bytes"]["mean"], st["normal_parity"]["wire_bytes"]["median"],
                st["aro_cold"]["wire_bytes"]["mean"], st["aro_cold"]["wire_bytes"]["median"],
                st["aro_warm"]["wire_bytes"]["mean"], st["aro_revalidate"]["wire_bytes"]["mean"],
                st["normal_parity"]["pipeline_ms"]["mean"], st["aro_cold"]["pipeline_ms"]["mean"], st["aro_warm"]["pipeline_ms"]["mean"],
                st["normal_parity"]["cpu_time_ms"]["mean"], st["aro_cold"]["cpu_time_ms"]["mean"], st["aro_warm"]["cpu_time_ms"]["mean"],
                st["normal_parity"]["peak_memory_kb"]["mean"], st["aro_cold"]["peak_memory_kb"]["mean"], st["aro_warm"]["peak_memory_kb"]["mean"],
                s["llm"]["normal_parity"]["api_prompt_tokens"], s["llm"]["aro"]["api_prompt_tokens"],
                s["llm"]["normal_parity"]["score_v02"]["accuracy_pct"], s["llm"]["aro"]["score_v02"]["accuracy_pct"],
                s["aro_conflicts_count"],
            ])

    # Save blank human evaluation rubric CSV
    rubric_csv_path = RESULTS_DIR / "human_eval_rubric.csv"
    with rubric_csv_path.open("w", newline="", encoding="utf-8") as fh:
        fieldnames = list(human_rubric_rows[0].keys()) if human_rubric_rows else []
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(human_rubric_rows)

    print("\n=== V0.2 AGGREGATE SUMMARY ===")
    print(json.dumps(aggregate["savings_vs_normal_parity"], indent=2))
    print(json.dumps(aggregate["llm_and_accuracy"], indent=2))
    print(f"\nSaved raw JSON & CSV artifacts to {RESULTS_DIR}")
    return {"aggregate": aggregate, "sites": site_summaries}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run V0.2 repeated validation benchmark suite")
    parser.add_argument("--trials", type=int, default=5, help="Independent trials per site (default: 5)")
    parser.add_argument("--skip-judge", action="store_true", help="Skip LLM structured judge layer")
    parser.add_argument("--llm-backend", choices=["auto", "claude", "codex"], default="auto", help="LLM CLI backend")
    parser.add_argument("--reuse-trials", action="store_true", help="Reuse existing v02_trials_raw.json trial telemetry")
    args = parser.parse_args()
    run_validation(trials=args.trials, skip_judge=args.skip_judge, llm_backend=args.llm_backend, reuse_trials=args.reuse_trials)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
