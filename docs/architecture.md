# Architecture

```mermaid
flowchart TD
    A[Replay CLI] --> B[Serialized Controller]
    B --> C[Policy and cost estimates]
    B --> D[Session registry and LRU slots]
    B --> E[Backend adapter]
    E --> F[Local llama-server or synthetic backend]
    E --> G[Dedicated checkpoint directory]
    B --> H[JSONL events and report]
    I[Linux IO pressure] --> C
```

Each logical session has a prompt, assigned slot, last-use counter, eviction and return history and optional snapshot metadata. On a miss, select the least recently used occupied slot, decide whether to persist its state, erase it, allocate it to the requested session, validate any saved file and restore or replay. A lock protects a single dedicated backend; requests are serialized. If a completion or erase fails, the entire controller is marked unusable until the backend is restarted. Restoration errors attempt erase and replay. Checkpoints are temporary and purged at run end.

The adaptive policy compares expected saved replay cost with transfer cost and a pressure term. It uses exponential smoothing and observed return counts. It is a heuristic, not an optimization proof or trained predictor. Prefix comparison uses the exact prompt string; tokenizer-level and live slot continuity need validation.

The quota is an admission estimate. Actual snapshot size may exceed the estimate, so an oversize snapshot is deleted and its bytes still counted. A strict device-write bound is not provided. Logical writes represent payload sizes, not NAND physical writes. Checksum reads and validation are not included in logical restore-byte counters. The live backend should use a dedicated, empty, private directory. Snapshots are not encrypted. No raw devices, root operations or employer data are used.

Current limitations: in-memory metadata only, no crash recovery, no server-wide access controls, no parallel generation, no persistent-session service, no GPU memory measurement, no direct accelerator storage access, no dynamic compression. The synthetic backend stores prompt text, not KV tensors. The measured storage probe uses a local filesystem of unknown physical backing. This is research code intended for isolated testing.

v0.2 adds an optional numerical causal attention backend with seeded random weights. It checkpoints NumPy K/V arrays and token IDs with allow_pickle=False. This verifies real tensor restore and prefix invalidation independently of llama.cpp, but is not a general-purpose model runner.
