# Research protocol

**Question:** Can whole-session checkpoint admission reduce resumed-request tail latency without harming foreground developer workloads and while limiting write traffic?

**Hypotheses:** Reuse-based admission may reduce redundant checkpoints. An I/O pressure signal may reduce interference, at the possible cost of more replay or storage stalls. These hypotheses are open.

## Pilot
Two slots, five policies (replay, always-save, fixed threshold, adaptive, adaptive without pressure), three traces (idle, scripted build-pressure proxy, lower reuse), five deterministic seeds per trace/policy. Requests are serial. The synthetic backend assumes uncached latency proportional to prompt bytes, and transfer cost proportional to bytes and scripted pressure. The number of requests and durations are model outputs, not real inference. The approach checks mechanics and exposes counterexamples. See results/pilot.

A separate bounded filesystem probe measures actual local write/fsync and cached read timing while a small C fixture compiles. It is also not an inference experiment.

## Pre-register before main study
Use a pinned server, model digest, native cache flags, two slots, identical request schedules and hardware. Select training and held-out traces separately. Add a true native cache baseline and a solo-build control. Run at least five paired trials and aim for at least 100 resumed requests per policy/scenario. Record first-token latency, elapsed trace time, build completion, errors, RSS/VRAM, CPU and filesystem/device traffic. Record warm and cold states separately; do not flush global caches on shared hosts. Report paired confidence intervals by resampling runs and show individual results.

Provisional criterion: at least 15% lower p95 resume latency versus native caching, at most 10% build slowdown against solo, no increased logical writes versus native, and no correctness leaks. If it fails, publish why. A freed slot is not evidence of released physical RAM.

## Related work
- MiniMax MFlashKV: https://github.com/MiniMax-AI/MFlashKV — direct accelerator storage I/O. This project does not implement it.
- llama.cpp server: https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md
- SARIA: https://arxiv.org/abs/2610.31169
- BraidKV: https://arxiv.org/abs/2612.16196
- ToolKV: https://arxiv.org/abs/2612.27994

Novelty requires a closer literature review. No claim of priority or publication.
