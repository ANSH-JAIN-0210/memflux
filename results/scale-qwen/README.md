# Qwen scale experiment: performance measurements and correctness caveat

Executed [workflow 52777341686](https://github.com/ANSH-JAIN-0210/memflux/actions/runs/52777341686) from commit `78e64f9e1a2de41a3821e0d418c82df69e9ef46d` against official Qwen2.5 0.5B and 1.5B Instruct Q4_K_M on hosted CPU. See [protocol](../../docs/scale-protocol.md).

Both jobs completed 576 trace requests each. The 0.5B job passed its explicit same/extended prompt checks but exhibited an output hash discrepancy for one of eight prompts across the full trace. The 1.5B job completed all requests but failed the strict same-prompt and extended-prompt cold-replay checks in both repeats; four of eight prompt groups had divergent output hashes. **Neither model should be called universally output-equivalent to cold replay.** The 1.5B performance numbers are exploratory, not a validated same-output speedup.

## Build-load results

All times are p95 resume TTFT in ms (32 resumed requests per policy per model across two repeats). Lower is better. These are measured latencies, not a certification of output equivalence.

| Model | Native | Native-no-ram | Replay | Always | Adaptive | Adaptive-no-pressure |
|---|---:|---:|---:|---:|---:|---:|
| Qwen 0.5B | 35.19 | 2633.06 | 2644.83 | 44.86 | 45.94 | 44.46 |
| Qwen 1.5B | 63.31 | 5696.30 | 5626.93 | 73.46 | 70.45 | 75.68 |

The always policy's observed p95 was 98.30% and 98.69% lower than replay respectively, but the correctness caveats apply; native RAM was faster than all disk policies. Per-repeat always-vs-replay p95 reductions were 98.29% and 98.30% (0.5B), 98.72% and 98.49% (1.5B). Build intervals overlapped virtually all inference trace execution (minimum fraction 0.9999986); no compiler speedup assertion follows.

All three checkpoint policies wrote the same number of logical bytes: 74.70 MiB (0.5B) and 174.14 MiB (1.5B), each with 26 restores and restored/written byte ratio 0.715. Adaptive did not demonstrate reduced write traffic on this held-out mixed trace.

Native vs always peak sampled server RSS was 628.02 vs 614.30 MiB on 0.5B; 1859.68 vs 1828.00 MiB on 1.5B. Native-no-ram was 614.35 and 1828.03 MiB respectively, so these observations do not establish additional physical RAM savings from MemFlux. The server's weights and KV allocation are not replaced by SSD.

## Correctness investigation

The archived per-request hashes show a specific pattern. For the divergent prompts, warm resident completions and restored completions produced the same hash, while cold replay produced another; native automatic cache exhibited the same warm hash, and replay produced it for resident hits. This is evidence that the strict cold-vs-warm comparison can conflate numerical path differences with snapshot corruption. It is not proof of the root cause. A dedicated diagnostic re-creates the exact saved warm cache state on the same and different slots, plus extended prompts, and compares with cold replay separately. See [diagnostic workflow](../../.github/workflows/checkpoint-diagnostics.yml). Until that runs, report these observations as a hypothesis.

## Evidence

Both source ZIP archives were downloaded and verified against GitHub's artifact digest:
- 0.5B: `ca7d4b33d4b366b66e6a7473ce763cd1464e5c0adcbb847967fa04273f266d92`
- 1.5B: `36acc260a3f2039b562eeed3ec0afd7fd53e25db083b77d08499a0ffc88099ea`

Each subdirectory contains the original manifest and summary, losslessly compressed raw events and the independently validated analysis. Reproduce using `python -m memflux.scale_report results/scale-qwen/qwen-0.5b` and the same command for qwen-1.5b. Both artifact grids and their aggregates validated. The 1.5B correctness failure remains explicitly recorded.

The original cloud-runner artifacts (including logs) are temporarily retained by GitHub. The durable raw data in this repository is sufficient to recompute every reported event-based statistic. No GPU results, consumer SSD measurement, peer review, production claims or hardware replacement claim.

### Trace-level forensic result

A direct hash-set comparison in each model’s `cache-path-analysis.json` confirms that all four restored prompt groups match the native repeated-request outputs. Both groups with an observed controller resident hit match restored outputs as well. In the 0.5B run three of four restored prompt groups matched cold output; in the 1.5B run zero of four did. Hence the issue appears cache-path dependent, not unique to disk checkpoints. This is a trace observation, not proof of a numerical or engine-level cause. Native repeated requests are not independently instrumented cache hits. The strict output-equivalence gate still fails.
