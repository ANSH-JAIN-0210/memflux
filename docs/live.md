# Live backend integration

The local development environment has no llama-server or GGUF. The automated GitHub CPU experiment succeeded using b13368 and a pinned model; see results/live-cpu. The following manual integration procedure is for independent reproduction.

1. Build llama.cpp from a chosen commit and record its SHA, compiler flags and version. Read the server flags for that revision at https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md.
2. Download a licensed small instruction GGUF through its official model publisher. Record the URL and SHA256. Choose sufficient context for each slot; the public trace includes prompts up to about 13k characters.
3. Create an empty private directory shared by server and controller, and launch a dedicated local-only instance with two slots. Disable additional autonomous RAM/disk caching if the pinned build permits it. Confirm options with --help.

```bash
mkdir -m 700 -p "$HOME/memflux-cache"
llama-server -m /path/to/model.gguf --host 127.0.0.1 --port 8080 -np 2 -c 16384 --slots --slot-save-path "$HOME/memflux-cache"
```

Use a fingerprint containing the model digest, backend commit, context/cache settings and template identity.

```bash
python -m memflux bench --backend llama --snapshot-dir "$HOME/memflux-cache" \
  --fingerprint MODEL_SHA-BACKEND_SHA-CONFIG --slots 2 --cycles 1 --repeats 1 \
  --scenario idle --policy always --out private-runs/live-smoke
```

Before larger runs, inspect server logs for actual slot assignment and cached token counts. Verify restore against uncached replay across prompts and context modifications. The controller currently serializes calls and cannot provide concurrent generation. Its live metrics include TTFT from streaming plus synchronous checkpoint actions and queueing. The benchmark samples Linux I/O PSI; it does not start a real build during inference. Native baseline, measured build interference, actual hardware counters, external end-to-end test, and statistical inference remain release gates. Do not compare pilot model milliseconds to real milliseconds.

## Automated real CPU evaluation (v0.3 research work)

The live-research GitHub Actions workflow downloads an official Linux x64 llama.cpp release and a pinned TinyStories GGUF (pretrained, tiny model). It records model and executable digests and runs isolated native, replay, always-save, adaptive and pressure-blind sessions with two slots. The tiny model is suitable for integration validation, not representative of larger production LLMs. The workflow captures streamed first-token latency, checkpoint bytes, server RSS/PSS and process I/O counters, compiler wall time, verification of greedy checkpoint continuation, and raw events. The native policy delegates slot selection to the server; controller variants request explicit slots and disable the optional RAM cache if supported.

Run locally using an existing dedicated CPU binary and a model with context at least 256 per slot:

```bash
python -m memflux.live_probe --server /path/to/llama-server --model /path/to/stories15M.gguf \
  --release RELEASE --model-source MODEL_URL --out private-runs/live-test --repeats 2 --cycles 3
```

The first automated run is exploratory. It does not certify memory reduction or generality. Compare paired observations, validate correctness, and inspect manifest before making claims. Physical SSD wear and VRAM are not measured. The hosted CPU runner is not a consumer laptop.

## Larger models and local reproduction

See [scale-protocol.md](scale-protocol.md) for the two-Qwen mixed trace, sustained compiler load, bounded checkpoint directory on a chosen storage device, and strict raw-result validator. The GPU and actual SSD device remain unverified on hosted workers.
