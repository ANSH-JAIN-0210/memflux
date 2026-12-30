# MemFlux: Workload-aware local AI session checkpoint scheduling

**Living technical report — historical simulation and measured pretrained CPU experiments**

## Abstract
Local inference sessions may compete with foreground development tools for memory and storage. MemFlux implements a serialized session controller and compares checkpoint policies in a deterministic cost model. A pressure-aware admission policy trades lower proxy writes for higher simulated resume latency on the modeled contention workload. No live inference performance or physical storage savings are established.

## Method
The simulator executes 4,800 requests across three scenarios, five policies and five repeat seeds using two logical cache slots. It stores prompt-byte proxies in real temporary files; simulated TTFT depends on cached prefix length and assumed transfer costs. The CLI exports complete events, manifest and tables. A separate filesystem experiment performs an 8 MiB write followed by fsync and warm read during a generated C compile, with three paired trials. The parent-observed elapsed time may include observation delay.

## Initial observations
In the scripted build-pressure scenario, always-save yields a simulated 34.0363 ms p95 resume and 2,147,645 logical written bytes. Adaptive yields 38.8163 ms and 2,107,110 bytes. This is a 14.0% **increase** in modeled p95 and a 1.9% **decrease** in proxy writes. The simplest always-save policy wins on latency in that scenario under these assumptions. Neither result establishes a real LLM result.

The separate local filesystem probe measured median write+fsync of 5.425 ms across three 8 MiB writes. Solo compiler elapsed and simultaneous I/O elapsed are noisy, so no benefit or slowdown claim follows. Physical backing, caching and CPU contention are uncontrolled.

## Correctness and limitations
Twelve automated tests pass, including corruption, changed prompt, replay fallback, concurrent callers and a mock llama-server contract. Synthetic output equality checks a hash of the input, not model logits. The live HTTP adapter is unverified against an installed model. There is no native-cache baseline, actual simultaneous build and inference evaluation, token reuse verification, physical memory measurement or external replication yet.

## Conclusion
The pilot supports testing the central trade-off but does not support a performance claim. A real native-cache comparison with a pinned model, held-out traces and paired build timing is the next milestone.

## Reproducibility
Run python -m unittest discover -s tests -v and python -m memflux bench --out private-runs/pilot. See results/pilot for all raw events and docs/research.md for the planned experimental protocol.

## v0.2 addendum — measured causal-attention checkpoint verification

A single-layer, byte-token, randomly initialized causal-attention implementation with dimension 32 was evaluated using NumPy. The experiment stores real K/V arrays. A restored prefix continued with an identical suffix produced logits that matched full replay within floating-point tolerance (maximum absolute error 1.73e-16). The checkpoint size for this check was 197,726 bytes. A second test changed the prefix and verified correct fallback to fresh computation. The replay versus always-save experiment performed 180 requests across three pairs with matching top-token outputs, and 14 tests passed. The full per-request results are in results/tensor-probe.json. The model is not trained, and these actual CPU timings cannot establish performance on a pretrained model or GPU.

## v0.3 actual pretrained model experiment

The GitHub Actions run [52659140379](https://github.com/ANSH-JAIN-0210/memflux/actions/runs/52659140379) passed using llama.cpp b13368 and a pretrained TinyStories Q8_0 GGUF on CPU. See [full measured results](../results/live-cpu/README.md), [events](../results/live-cpu/events.jsonl), [summary](../results/live-cpu/summary.json) and [manifest](../results/live-cpu/manifest.json). Always-save improved p95 versus replay during the compiler workload, but native cache was fastest overall; adaptive reduced logical checkpoint writes at the expense of tail latency. This is an exploratory two-repeat pilot on a cloud CPU with a tiny model, not evidence of a universal speedup or memory savings.

## Qwen scale experiment

See [validated scale evidence](../results/scale-qwen/README.md). Two official Qwen2.5 Instruct models completed 576 trace requests each, for 2,376 cumulative actual pretrained requests. The new mixed trace and sustained compiler workload improve the breadth of the original pilot; cache-path output divergence limits the interpretation. Native RAM caching was fastest, and adaptive did not reduce logical writes relative to always-save. The strict 1.5B cold-restoration gate failed; no validated same-output speedup is claimed for it.
