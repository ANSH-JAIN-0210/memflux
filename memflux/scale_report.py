"""Verify and summarize completed scale experiments without requiring a model.

The unit of replication is a run (repeat), not a token or request. Report
descriptive per-repeat deltas and avoid pretend confidence intervals for n=2.
"""
from __future__ import annotations
import argparse
import gzip
import json
from pathlib import Path
import statistics
from collections import defaultdict

from .live_probe import aggregate, output_consistency, percentile


def read_events(directory: Path) -> list[dict]:
    raw = directory / "events.jsonl"
    if raw.exists():
        return [json.loads(line) for line in raw.read_text().splitlines()]
    with gzip.open(directory / "events.jsonl.gz", "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def validate(directory: Path) -> dict:
    manifest = json.loads((directory / "manifest.json").read_text())
    summary = json.loads((directory / "summary.json").read_text())
    rows = read_events(directory)
    policies = manifest["policies"]
    repeats = manifest["repeats"]
    count = manifest["trace_requests"]
    expected = {(scenario, repeat, policy, i)
                for scenario in ("idle", "build")
                for repeat in range(repeats)
                for policy in policies
                for i in range(count)}
    by_key = {}
    for r in rows:
        key = (r["scenario"], r["repeat"], r["policy"], r["request_index"])
        if key in by_key:
            raise ValueError(f"duplicate row: {key}")
        if r["ttft_ms"] < 0 or r["completion_ms"] < r["ttft_ms"]:
            raise ValueError(f"invalid timing: {key}")
        by_key[key] = r
    if set(by_key) != expected or len(rows) != summary["requests"]:
        raise ValueError("incomplete or unexpected event grid")
    for scenario, repeat, policy, index in expected:
        item = by_key[scenario, repeat, policy, index]
        reference = by_key["idle", 0, policies[0], index]
        if (item["session"], item["prompt_sha256"], item["resumed"]) != (
                reference["session"], reference["prompt_sha256"], reference["resumed"]):
            raise ValueError("trace differs between policies/repeats")
    if aggregate(rows) != summary["policies"]:
        raise ValueError("aggregates do not match original summary")
    output = output_consistency(rows)
    if output != summary["output_consistency"]:
        raise ValueError("output consistency differs from original summary")
    verifications = summary["verification"]
    if len(verifications) != repeats or {v["repeat"] for v in verifications} != set(range(repeats)):
        raise ValueError("missing restoration verification")
    all_verified = all(v["same_prompt_match"] and v["extended_prompt_match"] for v in verifications)
    groups = defaultdict(list)
    for row in rows:
        groups[row["scenario"], row["repeat"], row["policy"]].append(row)
    paired = []
    for scenario in ("idle", "build"):
        for policy in policies:
            if policy == "replay":
                continue
            values = []
            for repeat in range(repeats):
                a = groups[scenario, repeat, policy]
                b = groups[scenario, repeat, "replay"]
                ap = percentile([r["ttft_ms"] for r in a if r["resumed"]], .95)
                bp = percentile([r["ttft_ms"] for r in b if r["resumed"]], .95)
                if ap is None or bp is None or bp <= 0:
                    continue
                values.append({"repeat":repeat,"policy_p95_ms":ap,"replay_p95_ms":bp,
                               "reduction_pct":100*(bp-ap)/bp})
            paired.append({"scenario":scenario,"policy":policy,
                           "per_repeat":values,
                           "median_reduction_pct":statistics.median(v["reduction_pct"] for v in values) if values else None})
    totals=[]
    for scenario in ("idle","build"):
        for policy in policies:
            group=[r for r in rows if r["scenario"]==scenario and r["policy"]==policy]
            written=sum(r["logical_write_bytes"] for r in group)
            restored=sum(r.get("logical_restore_bytes",0) for r in group)
            totals.append({"scenario":scenario,"policy":policy,
                "p95_all_requests_ms":percentile([r["ttft_ms"] for r in group],.95),
                "logical_write_bytes":written,"logical_restore_bytes":restored,
                "restore_to_write_byte_ratio":restored/written if written else None,
                "resumes_restored":sum(r["resumed"] and r["action"]=="restore" for r in group),
                "resumes_replayed":sum(r["resumed"] and r["action"] in ("replay","replay-fallback") for r in group)})
    builds = [b for b in summary["builds"] if b["policy"] != "solo"]
    return {
        "model_source":manifest["model_source"],"model_sha256":manifest["model_sha256"],
        "server_sha256":manifest["server_sha256"],"platform":manifest["platform"],
        "requests":len(rows),"repeats":repeats,"trace":manifest["trace"],
        "restoration_verified":all_verified,"output_consistency":output,
        "paired_vs_replay":paired,"policies":summary["policies"],"checkpoint_utilization":totals,
        "min_build_overlap_fraction":min((b["overlap_fraction"] for b in builds),default=None),
        "max_build_overlap_fraction":max((b["overlap_fraction"] for b in builds),default=None),
        "limitations":["descriptive paired repeats, not independent request samples",
            "warm filesystem; actual physical device and NAND writes not established",
            "server RSS sampled, not global memory or GPU VRAM",
            "native-no-ram matches cache flag, not a strict equal-byte memory cap"],
    }


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory",type=Path)
    p.add_argument("--out",type=Path)
    p.add_argument("--require-cold-equivalence",action="store_true",help="fail after writing analysis if any output differs")
    args=p.parse_args()
    result=validate(args.directory)
    rendered=json.dumps(result,indent=2)+"\n"
    if args.out:
        args.out.write_text(rendered)
    else:
        print(rendered,end="")
    if args.require_cold_equivalence and (not result["restoration_verified"] or result["output_consistency"]["mismatch_count"]):
        raise SystemExit("Strict cold-replay equivalence gate failed")


if __name__=="__main__":
    main()
