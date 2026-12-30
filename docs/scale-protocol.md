# Scale experiment: 0.5B and 1.5B pretrained models

## Research question
Can session checkpoints reduce resume cost relative to replay when the model and prompt workloads grow? Does an adaptive admission policy reduce the logical write budget on a held-out workload? This is not a claim of general RAM replacement.

## Fixed evaluation plan
- Two official Qwen2.5 Instruct Q4_K_M GGUFs: [0.5B](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/blob/main/qwen2.5-0.5b-instruct-q4_k_m.gguf), [1.5B](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/blob/main/qwen2.5-1.5b-instruct-q4_k_m.gguf). File SHA-256 values in the workflow are checked before execution. Official llama.cpp CPU b13368 executable is pinned and hash-checked.
- Two slots, 2,048 total context tokens, two inference threads, two repeats per scenario, two cycles of 12 requests.
- Mixed trace: A is a longer hot session, B/C are recurring sessions, D occurs once per cycle, E/F are cold and unique per cycle. All policies receive identical ordered prompts. The trace was specified before results were viewed, not tuned on Qwen outcomes.
- Six comparisons: native automatic caching, native with optional RAM cache disabled, replay, always-save, adaptive, pressure-blind adaptive. The native-no-ram baseline is a flag-matched control, not an identical physical-memory cap.
- Idle and sustained compile contention. In the latter, a compiler independently repeats a fixed source build until inference finishes. Measure actual overlap fraction and compile times. Do not assume that one short compilation overlaps the entire trace.
- 512 MiB logical checkpoint quota, 2 GiB logical write budget. These limits apply to controlled checkpoint files, not allocator, host page cache, model weights, or actual disk writes. Native policies do not use MemFlux checkpoint files.
- Primary metric: p95 resumed-request time-to-first-token (includes synchronous controller save/restore and integrity work). Secondary: median resume TTFT, logical checkpoint bytes, restore counts, sampled RSS, build overlap.
- Correctness: same-prompt and extended-prompt restoration checks against replay, plus completion hashes across all identical prompts. Report mismatches even when performance looks favorable.

## Analysis procedure

```bash
python -m memflux.scale_report path/to/extracted/artifact --out verified-analysis.json
```

The validator rejects incomplete/duplicate event grids, raw/summary mismatch, altered trace order or timing errors. It reports each paired repeat versus replay and a median descriptive reduction. Do not treat the hundreds of requests as independent observations or invent a confidence interval from two repeats.

## Run on your own Linux machine

Run in a disposable working directory with a dedicated local llama.cpp server binary, verified GGUF, Python 3.11+ and a C compiler available. Use the same official model/engine hashes from the workflow. The probe starts and stops its own loopback server per policy.

```bash
python -m unittest discover -s tests -v
python -m memflux.live_probe \
  --server /path/to/llama-server --model /path/to/qwen.gguf \
  --release b13368 --model-source MODEL_URL \
  --out private-runs/qwen-local --trace mixed --cycles 2 --repeats 2 \
  --context 2048 --prompt-repetitions 6 --threads 2 \
  --quota-mib 512 --budget-mib 2048 --sustained-build \
  --checkpoint-parent /path/to/existing/private/ssd-directory
python -m memflux.scale_report private-runs/qwen-local
```

Run with empty dedicated output and sufficient disk space. The model is read-only; temporary checkpoint directories are removed after each policy. If the checkpoint directory is actually located on an SSD, record `findmnt -T /path/to/existing/private/ssd-directory`, the filesystem, available storage and device model. On Linux inspect `lsblk -o NAME,TYPE,ROTA,SIZE,MODEL`; a virtual device does not prove a physical SSD. Never drop global page caches or alter system-wide memory settings just to run the project.

## Interpretation and remaining gates
- A result can favor native caching, replay or checkpointing. Publish negative findings too.
- Warm filesystem restores may be served from the OS page cache; no physical-NAND-write or physical-RAM-replacement claim.
- This CPU workflow does not use a GPU. A consumer machine with documented hardware and a GPU-enabled inference benchmark remain separate necessary validation.
- Extend to a third trace with append-heavy conversations, more repetitions and different context sizes before any general scheduling claim.

To enforce exact deterministic cold-replay equivalence for a deployment acceptance test, add `--require-cold-equivalence` to the analysis command. The report will still be written, but the process exits nonzero if any observed output differs or an explicit verification fails. Do not configure an exact-output application to reuse a checkpoint for a model which fails its acceptance gate.
