# Measured pretrained-model CPU experiment

**Run:** [GitHub Actions live-research #2](https://github.com/ANSH-JAIN-0210/memflux/actions/runs/52659140379), source commit `33cb39f872ddb7275efcda275b12673b1f9f3a52`. Completed successfully 2026-12-30. Original artifact SHA256: `3cd6e9c47dfae5933ed395cfa944059625c5f4e3cf73bf5e2de0fa6d85d3cee4`.

**Hardware and model:** GitHub-hosted Linux x86-64, four logical CPUs, two llama.cpp threads, CPU only. Official llama.cpp b13368 and pinned pretrained TinyStories stories15M Q8_0, 512 total context, two slots. Exact digests and per-run memory and process I/O observations are in manifest.json. This tiny model validates the interface and policy behavior; it does not represent large instruction models.

360 requests across five policies and two scenarios, two repeats each. 28 resumed requests per policy/scenario. The build scenario launches a C compiler while inference requests execute. All compiler runs exited zero. The initial solo build took 5.09 s, the second 4.03 s, indicating substantial variation; this experiment is too small to claim improved foreground performance.

## Correctness

Both checkpoint verification trials saved 755,352 bytes and matched greedy output for same-prompt and extended-prompt comparisons. In the 360 trace requests, all completion hashes agreed within each of the four session prompts across policies. This validates the tested continuations, not general equivalence across models or GPU hardware.

## Idle and concurrent-build result

| Policy | Idle p95 resume ms | Build p95 resume ms | Build checkpoint writes MiB | Build max sampled RSS MiB |
|---|---:|---:|---:|---:|
| Native | 2.41 | 3.49 | 0* | 66.50 |
| Replay | 14.81 | 17.07 | 0 | 63.28 |
| Always save | 5.84 | 6.63 | 19.64 | 63.26 |
| Adaptive | 9.44 | 14.50 | 14.12 | 63.20 |
| Adaptive without pressure | 5.75 | 7.18 | 19.64 | 63.27 |

* Native zero denotes no MemFlux checkpoint writes. Process I/O counters are separately captured and are not a measure of NAND writes.

- Always saving reduced measured p95 resume latency by 61.1% versus replay in the build scenario.
- Adaptive reduced logical checkpoint writes by 28.1% versus always saving during the build scenario, with substantially higher p95 resume latency (14.50 vs 6.63 ms).
- Native llama.cpp automatic caching was fastest in both scenarios. Its additional RAM caching was not constrained to the same physical allocation as the MemFlux policies, so observed RSS differences are descriptive.
- Sampled server RSS for always-save was 63.26 MiB versus 66.50 MiB for native in the build scenario, roughly 4.9% lower. RSS includes model and allocator, and this is not evidence of freed GPU buffers, nor a robust memory reduction claim.

The results establish a real prototype and a useful negative finding. Do not claim a speedup over native or physical SSD savings. Workload length, cache capacity, model size and real consumer hardware remain separate experimental factors.

## Reproduce

Use the exact model revision and engine release in [the manifest](manifest.json). See [live setup](../../docs/live.md) and the [workflow](../../.github/workflows/live-research.yml).
- [Raw events](events.jsonl)
- [Summary](summary.json)
- [Manifest](manifest.json)
- [Original workflow run and temporary artifact](https://github.com/ANSH-JAIN-0210/memflux/actions/runs/52659140379)
