# MemFlux

**Research prototype v0.4.0** — local AI session checkpoint scheduling under resource contention.

Inspired by MiniMax MFlashKV, this project investigates a narrower question: when should an idle local inference session be saved to a file, and when should it be replayed? Our scheduler uses historical reuse, observed costs and I/O-pressure signals. It works at whole-session granularity.

## Run in two commands

Requires Python 3.11+; no external dependencies for the simulator.

```bash
python -m unittest discover -s tests -v
python -m memflux bench --out private-runs/pilot
```

Open the generated report.html. Use a fresh output directory each time. The simulator performs real temporary file I/O with prompt-byte proxy checkpoints, but its inference latency comes from equations. It cannot demonstrate LLM speedup, SSD endurance, memory savings or GPU behavior.

```bash
python -m memflux doctor
python -m memflux bench --help
python -m memflux.storage_probe --out private-runs/storage.json --repeats 3
```

The optional storage probe needs a C compiler and an existing parent directory. It measures a small generated compilation workload with and without an 8 MiB write/fsync/read sequence. It does not identify the physical storage medium. The result includes observation delay and may use the OS page cache.

## Live backend (small pretrained CPU model validated)

See [docs/live.md](docs/live.md). A dedicated local llama-server and GGUF model are required. The adapter's HTTP contract has been tested against a mock server and the actual llama.cpp b13368 CPU server. Do not point it at an existing service or production workload. The exclusive owner must control all configured slots.

## Evidence

**Scale experiment:** [Qwen 0.5B/1.5B CPU results](results/scale-qwen/README.md) — 1,152 additional real trace requests, 2,376 cumulative across all pretrained-model experiments. The 0.5B explicit checks passed, but one prompt differed across full-trace cache paths; 1.5B failed strict cold-replay restoration checks for both repeats. Both recorded large latency reductions versus replay, but output divergence prevents unconditional speedup or equivalence claims. Native RAM caching remained fastest; adaptive did not reduce writes on the mixed trace. A dedicated warm-cache diagnostic is being run.

**Scale protocol:** [Qwen 0.5B and 1.5B mixed-session benchmark](docs/scale-protocol.md), including an artifact validator and a local reproduction command. The hosted workflow uses pinned model and engine hashes, a matched no-RAM-cache control and sustained compiler load. See [scale workflow](.github/workflows/scale-research.yml).

**Replication:** [two-model CPU extension](results/live-cpu-extension/README.md) adds 864 live requests and a cache-matched native control. SmolLM2 135M always-checkpoint p95 was 31.29 ms versus 778.87 ms replay (96.0% lower) under concurrent build; native RAM caching was still fastest at 16.24 ms. Adaptive wrote the same logical bytes as always-save on this expanded trace. Total live requests across both experiments: 1,224. No GPU or physical RAM replacement claim.

- [Synthetic report](results/pilot/report.html)
- [Raw events](results/pilot/events.jsonl), [CSV](results/pilot/summary.csv), [manifest](results/pilot/manifest.json)
- [Storage probe](results/storage-probe.json)
- [Tests](results/test-log.txt)
- [Research protocol](docs/research.md)
- [Architecture and limitations](docs/architecture.md)
- [Portfolio case study](docs/portfolio.html)
- [Career and release kit](docs/career.md)

The current result is a feasibility pilot. No peer review or upstream pull request has happened. The initial real pretrained CPU evaluation is described below. See [the upstream project](https://github.com/MiniMax-AI/MFlashKV) for the accelerator-NVMe system that inspired this exploration; this is an independent project.

## Next release gates

1. Validate a pinned llama-server build with save/erase/restore and a licensed small GGUF.
2. Verify actual token reuse, compatibility, deterministic continuation and RSS behavior.
3. Add a genuine native-cache baseline and paired compiler build measurements during real inference.
4. Calibrate on separate traces and evaluate on held-out traces on at least one consumer machine.
5. Publish measured findings, seek independent reproduction, then update portfolio and profile.

License: MIT for original code. Third-party models and engines retain their own licenses.

## v0.2 tensor-level evidence

An optional NumPy probe now performs real causal attention computation with a deterministic, randomly initialized one-layer model. It saves actual key/value tensors and compares restored logits against full replay. Across 180 requests it verified matching top-token choices; a dedicated restore-vs-replay comparison yielded maximum absolute logit error of approximately 1.73e-16. This verifies the numerical checkpoint mechanism on this toy model only. It is not a trained LLM benchmark or evidence of GPU/RAM savings.

```bash
# NumPy is optional for the original simulator.
python -m pip install numpy
OPENBLAS_NUM_THREADS=1 python -m memflux.tensor_probe --out private-runs/tensor.json
```

See [tensor experiment output](results/tensor-probe.json). The project now has 14 automated tests (two require NumPy). The prior pilot and tensor experiment are retained for reproducibility.

## v0.3 measured pretrained-model results

[Real CPU benchmark evidence](results/live-cpu/README.md) · [GitHub Actions run](https://github.com/ANSH-JAIN-0210/memflux/actions/runs/52659140379)

A successful hosted Linux CPU experiment used official llama.cpp b13368 and a pinned pretrained TinyStories Q8_0 GGUF. It ran **360 requests** across five policies, two scenarios and two repeats. Both checkpoint verification trials matched greedy continuation before and after restore. All four session prompts had identical completion hashes across policies.

| Build scenario | p95 resume (ms) | MemFlux logical checkpoint writes |
|---|---:|---:|
| Native automatic cache | 3.49 | 0 (not instrumented as checkpoint files) |
| Replay | 17.07 | 0 |
| Always save | 6.63 | 20,595,616 B |
| Adaptive | 14.50 | 14,802,208 B |
| Adaptive without pressure | 7.18 | 20,595,616 B |

Always-save improved p95 versus replay by about 61%, while adaptive wrote about 28% fewer checkpoint bytes than always-save and had worse p95. Native caching was fastest in both scenarios. Server RSS was sampled, but the native and controlled policies have different cache allocations and this small cloud CPU pilot cannot establish a general memory saving. No GPU measurements, physical SSD wear claim, or statistically reliable compiler speedup.

17 local tests pass. The full raw live trace and machine manifest are permanently archived in the repository. See results/live-cpu/README.md for details.

Remaining research: consumer-machine runs, larger models, equal-budget native comparison, independent reproduction, held-out workload calibration and more paired compiler trials.
