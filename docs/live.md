# Live backend integration

The current environment has no llama-server or GGUF. The following is a provisional integration procedure, not an executed experiment.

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
