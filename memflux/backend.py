from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen
from urllib.parse import urlparse

@dataclass
class Completion:
    text: str
    ttft_ms: float
    total_ms: float

class Synthetic:
    """Deterministic cost model plus actual filesystem I/O. No model inference."""
    name = "synthetic"
    def __init__(self, root):
        self.root = Path(root)
        self.slots = {}
        self.pressure = 0.0

    def erase(self, slot):
        self.slots.pop(slot, None)

    def complete(self, slot, prompt):
        data = prompt.encode()
        cached = self.slots.get(slot, b"")
        uncached = len(data) - len(cached) if data.startswith(cached) else len(data)
        self.slots[slot] = data
        latency = 5 + uncached * 0.025
        return Completion(hashlib.sha256(data).hexdigest(), latency, latency + 10)

    def save(self, slot, filename):
        data = self.slots[slot]
        with (self.root / filename).open("wb") as f:
            f.write(data)
            # Proxy bytes, not an actual KV tensor.
        return 2 + len(data) / 8000 * (1 + 8 * self.pressure)

    def restore(self, slot, filename):
        data = (self.root / filename).read_bytes()
        self.slots[slot] = data
        return 2 + len(data) / 6000 * (1 + 8 * self.pressure)

class Llama:
    """Adapter to a dedicated local llama-server; test against pinned server build."""
    name = "llama"
    def __init__(self, url, timeout=120):
        p = urlparse(url)
        if p.scheme != "http" or p.hostname not in ("localhost", "127.0.0.1", "::1") or p.username or p.password:
            raise ValueError("Use a dedicated local HTTP llama-server")
        self.url = url.rstrip("/")
        self.timeout = timeout

    def _request(self, path, payload):
        return urlopen(Request(self.url + path, json.dumps(payload).encode(),
                               {"Content-Type": "application/json"}), timeout=self.timeout)

    def _action(self, slot, action, **payload):
        start = time.perf_counter()
        with self._request(f"/slots/{slot}?action={action}", payload) as res:
            result = json.load(res)
        if not isinstance(result, dict) or result.get("error"):
            raise RuntimeError(f"slot action failed: {action}")
        return (time.perf_counter() - start) * 1000

    def erase(self, slot):
        return self._action(slot, "erase")

    def save(self, slot, filename):
        return self._action(slot, "save", filename=filename)

    def restore(self, slot, filename):
        return self._action(slot, "restore", filename=filename)

    def complete(self, slot, prompt):
        start = time.perf_counter()
        first = None
        chunks = []
        stopped = False
        with self._request("/completion", {"prompt": prompt, "id_slot": slot,
                "stream": True, "cache_prompt": True, "temperature": 0, "seed": 42,
                "n_predict": 16}) as res:
            for raw in res:
                if not raw.startswith(b"data:"):
                    continue
                msg = raw[5:].strip()
                if msg == b"[DONE]":
                    break
                event = json.loads(msg)
                if event.get("error"):
                    raise RuntimeError("completion error")
                content = event.get("content", "")
                if content:
                    if first is None:
                        first = (time.perf_counter() - start) * 1000
                    chunks.append(content)
                stopped |= bool(event.get("stop"))
        if first is None or not stopped:
            raise RuntimeError("incomplete or empty generation")
        return Completion("".join(chunks), first, (time.perf_counter() - start) * 1000)
