# MemFlux

**Research prototype v0.1.0** — local AI session checkpoint scheduling under resource contention.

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

## Live backend (experimental; not validated against a real model)

See [docs/live.md](docs/live.md). A dedicated local llama-server and GGUF model are required. The adapter's HTTP contract has been tested against a mock server. Do not point it at an existing service or production workload. The exclusive owner must control all configured slots.

## Evidence

- [Synthetic report](results/pilot/report.html)
- [Raw events](results/pilot/events.jsonl), [CSV](results/pilot/summary.csv), [manifest](results/pilot/manifest.json)
- [Storage probe](results/storage-probe.json)
- [Tests](results/test-log.txt)
- [Research protocol](docs/research.md)
- [Architecture and limitations](docs/architecture.md)
- [Portfolio case study](docs/portfolio.html)
- [Career and release kit](docs/career.md)

The current result is a feasibility pilot. No peer review, upstream pull request or real LLM comparative evaluation has happened. See [the upstream project](https://github.com/MiniMax-AI/MFlashKV) for the accelerator-NVMe system that inspired this exploration; this is an independent project.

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

See [tensor experiment output](results/tensor-probe.json). The project now has 14 automated tests (two require NumPy). The previously published LinkedIn post refers to v0.1 evidence.
