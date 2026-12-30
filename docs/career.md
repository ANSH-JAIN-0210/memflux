# Career and communication kit — prototype stage

## LinkedIn kickoff (draft)
My coding assistant and compiler can end up competing for the same memory and storage.

I’m building MemFlux, an independent systems research prototype inspired by MiniMax’s MFlashKV. The question is simple: when a local AI conversation goes idle, should we preserve its state or rebuild it when the user switches back?

The initial controller and deterministic benchmark now work. Across 4,800 simulated requests, my pressure-aware policy cut proxy writes slightly during the modeled build-load scenario but increased tail latency versus saving every eviction.

That trade-off is exactly what I want to investigate with an actual local model and compiler workload. The numbers so far come from a cost model; they do not demonstrate a real-world LLM speedup.

If you run local AI while building software, what workload would you include?

## LinkedIn sequence (draft topics)
1. Kickoff and question.
2. KV cache and why whole-session snapshots differ from MFlashKV.
3. Controller architecture and integrity test.
4. Deterministic benchmark and the pressure-aware counterexample.
5. Measured filesystem probe and its limitations.
6. Live model integration only after verification.
7. Native baseline and reproducibility after verified experiments.
8. Final report and independent replication invitation.

## Featured plan
Until the repository is public, keep these as drafts. When released, feature the project case study, a recorded demo with actual metrics, and the GitHub reproduction instructions. Do not claim an upstream contribution until it exists.

## Résumé draft
**MemFlux | Independent AI Systems Research | Python, Linux, llama.cpp (experimental adapter)**
- Implemented a session checkpoint scheduling prototype with LRU slot allocation, integrity validation, replay fallback and configurable storage limits.
- Built a deterministic benchmark comparing five policies over 4,800 simulated requests, with raw events, reproducible manifests and policy trade-off visualizations.
- Added automated tests for concurrent callers, checkpoint corruption, isolation and an HTTP adapter contract.

Keep the word simulated. Do not add performance percentages or claim GPU/RAM reduction without live evidence.

## Portfolio
See portfolio.html, a standalone preview. Host it after linking the public source and verified release. This is a draft, not deployed to Ansh's existing portfolio.

## Demo storyboard
- 0–10s: show two physical slots and four logical conversations.
- 10–25s: trigger an eviction, explain the save/replay decision.
- 25–40s: demonstrate a corrupted snapshot falling back to replay.
- 40–55s: display the actual pilot comparison and explicit simulation watermark.
- 55–60s: show reproduction command and next live test.
Record the real application when ready; avoid footage implying that GPU memory or SSD endurance was measured.

## GitHub / upstream
Repository is initialized locally. Public publication and profile edits are pending. When a dedicated repo is created, upload the tagged source and verify CI. For an upstream proposal, first reproduce a real compatibility issue and ask the maintainer whether the test is useful. No PR is claimed.

## v0.3 verified résumé entry

**MemFlux — Independent AI systems research | Python, Linux, llama.cpp**

- Built a session checkpoint controller with integrity validation, replay fallback, resource budgets, and six benchmark configurations (including native-cache controls).
- Validated real KV restoration using a pinned pretrained TinyStories GGUF and llama.cpp; measured 360 actual inference requests across idle and compiler workloads.
- Observed 61% lower p95 resume latency versus replay with always-save in the small CPU pilot; adaptive admission reduced logical checkpoint bytes by 28% relative to always-save while increasing tail latency. Native was fastest.
- Published raw experiment events, machine/model manifest, reproducible GitHub Actions workflow, and a technical case study; 17 local tests passed.

Repository: https://github.com/ANSH-JAIN-0210/memflux. Use these scoped claims, without implying large-model or VRAM savings.

## v0.4 portfolio research milestone

- Extended the experiment to Qwen2.5-0.5B and 1.5B with a deterministic mixed trace, sustained concurrent compiler load, and 1,152 additional live CPU requests (2,376 total across pretrained-model experiments).
- Built a raw-artifact validator, paired-repeat analysis, and explicit cold-replay output-equivalence gate; documented failed correctness checks instead of suppressing them.
- Published the full Qwen comparison, including the 1.5B failure and absence of adaptive write savings on the held-out trace. Keep the earlier SmolLM2 result for résumé speedup claims; do not present Qwen latencies as an unqualified validated speedup.
