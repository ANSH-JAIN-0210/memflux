# Two-model CPU replication with cache-matched control

Source: [successful GitHub Actions run 52660300674](https://github.com/ANSH-JAIN-0210/memflux/actions/runs/52660300674), commit 28df9fa878edc11d2ed7b6acded8337220ffd296. The original artifact ZIP was verified against the published SHA-256 digest `88e7a3cced76eabbe0c1866ba730b1dfa6118baf6e8b400e13a0f387ca6d314c`. Each folder contains the original summary and manifest plus losslessly gzipped raw events.

Two pretrained models, 432 trace requests per model, two repeats, two slots, CPU only. This extends the first 360-request pilot, for a total of 1,224 trace requests. Native-no-ram disables optional native RAM caching using the same flags as MemFlux; this is a configuration control, not exactly matched physical memory.

| Model and build scenario | Native p95 | Native-no-ram p95 | Replay p95 | Always p95 | Adaptive p95 |
|---|---:|---:|---:|---:|---:|
| TinyStories 15M | 3.89 ms | 20.96 ms | 20.98 ms | 7.18 ms | 7.78 ms |
| SmolLM2 135M | 16.24 ms | 779.43 ms | 778.87 ms | 31.29 ms | 32.71 ms |

For SmolLM2, always-checkpointing reduced p95 resume TTFT by 96.0% compared with replay, and was 1.93x slower than native RAM caching. Native-no-ram and replay were essentially equivalent. Adaptive wrote the same logical bytes as always-save on both expanded workloads; the first pilot's write reduction therefore did not generalize. Always-save wrote 159,892,032 logical bytes during the larger-model build scenario. Both restoration checks passed in both repeats for both models.

Peak sampled RSS for SmolLM2 native was 237,792 KiB; always-save 215,012 KiB (9.6% lower descriptively), but native-no-ram was 215,008 KiB. The savings are consistent with disabling the native optional RAM cache, not proof of additional scheduler-caused RAM reduction. Warm filesystem, host file sizes rather than NAND writes, two repeats, no physical GPU or SSD endurance measurement. Native RAM caching remained fastest.
