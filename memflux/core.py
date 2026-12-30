"""Serial session controller, deliberately one owner per backend."""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import threading
import time
import uuid

POLICIES = ("replay", "always", "threshold", "adaptive", "adaptive-no-pressure")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def file_digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()

@dataclass
class Checkpoint:
    filename: str
    size: int
    checksum: str
    prefix: str
    fingerprint: str

@dataclass
class Session:
    prompt: str = ""
    slot: int | None = None
    last: int = 0
    evictions: int = 0
    returns: int = 0
    snapshot: Checkpoint | None = None

class Controller:
    def __init__(self, backend, root, slots=2, policy="adaptive", quota=128*1024**2,
                 budget=256*1024**2, fingerprint="synthetic-v1"):
        if slots < 1 or policy not in POLICIES or min(quota, budget) < 0:
            raise ValueError("invalid configuration")
        self.backend, self.root, self.policy = backend, Path(root), policy
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if any(self.root.iterdir()):
            raise ValueError("checkpoint directory must be empty and dedicated")
        self.root.chmod(0o700)
        self.quota, self.budget, self.written = quota, budget, 0
        self.fingerprint = fingerprint
        self.sessions = {}
        self.owners = [None] * slots
        self.clock = 0
        self.lock = threading.Lock()
        self.cost = {"replay": .025, "save": .000125, "restore": .000167}
        self.snapshot_ratio = 1.0
        self.broken = False

    def _drop(self, s):
        if s.snapshot:
            (self.root / s.snapshot.filename).unlink(missing_ok=True)
            s.snapshot = None

    def _observe(self, key, ms, length):
        rate = ms / max(1, length)
        self.cost[key] = .75*self.cost[key] + .25*rate

    def _decision(self, s, pressure):
        n = len(s.prompt.encode())
        p = (s.returns + 1) / (s.evictions + 2)
        p = min(1, p)
        pressure = 0 if self.policy == "adaptive-no-pressure" else pressure
        score = p*(self.cost["replay"]-self.cost["restore"]*(1+pressure))*n - self.cost["save"]*n*(1+4*pressure) - 30*pressure
        if self.policy == "replay":
            return False, "replay-policy"
        if self.policy == "threshold":
            return n >= 4096, "size-threshold"
        if self.policy == "always":
            return True, "always-save"
        return score > 0, f"benefit-ms={score:.2f}"

    def _save(self, s, pressure):
        keep, reason = self._decision(s, pressure)
        n = len(s.prompt.encode())
        predicted = max(1, int(n*self.snapshot_ratio))
        occupied = sum(x.snapshot.size for x in self.sessions.values() if x.snapshot)
        if not keep or predicted > min(self.quota-occupied, self.budget-self.written):
            return 0., 0, reason if not keep else "estimated-quota"
        filename = uuid.uuid4().hex + ".kv"
        path = self.root / filename
        size = 0
        start = time.perf_counter()
        try:
            ms = self.backend.save(s.slot, filename)
            size = path.stat().st_size
            self.written += size
            self.snapshot_ratio = max(1, size/max(1,n))
            if size > self.quota-occupied or self.written > self.budget:
                path.unlink(missing_ok=True)
                return ms, size, "actual-quota-exceeded"
            path.chmod(0o600)
            s.snapshot = Checkpoint(filename, size, file_digest(path), digest(s.prompt.encode()), self.fingerprint)
            self._observe("save", ms, n)
            return ms, size, reason
        except Exception:
            if path.exists():
                size = path.stat().st_size
                self.written += size
                path.unlink(missing_ok=True)
            return (time.perf_counter()-start)*1000, size, "save-failed"

    def request(self, key, prompt, pressure=0.0):
        if not key or not prompt or not 0 <= pressure <= 1:
            raise ValueError("invalid request")
        start = time.perf_counter()
        with self.lock:
            if self.broken:
                raise RuntimeError("backend state uncertain, restart dedicated server")
            try:
                return self._request(key, prompt, pressure, start)
            except Exception:
                self.broken = True
                raise

    def _request(self, key, prompt, pressure, start):
        self.clock += 1
        s = self.sessions.setdefault(key, Session())
        resumed = bool(s.prompt)
        prefix_ok = prompt.startswith(s.prompt)
        written = read = 0
        overhead = 0.
        reason = "none"
        action = "resident"
        if hasattr(self.backend, "pressure"):
            self.backend.pressure = pressure
        if not prefix_ok:
            self._drop(s)
            if s.slot is not None:
                self.backend.erase(s.slot)
            s.prompt = ""
        if s.slot is None:
            if resumed:
                s.returns += 1
            if None in self.owners:
                slot = self.owners.index(None)
            else:
                victim_key = min(self.owners, key=lambda k: self.sessions[k].last)
                victim = self.sessions[victim_key]
                slot = victim.slot
                self._drop(victim)
                ms, written, reason = self._save(victim, pressure)
                overhead += ms
                self.backend.erase(slot)
                victim.slot = None
                victim.evictions += 1
            self.owners[slot] = key
            s.slot = slot
            action = "replay" if resumed else "new"
            cp = s.snapshot
            if cp:
                path = self.root / cp.filename
                restore_preferred = self.policy not in ("adaptive","adaptive-no-pressure") or (
                    self.cost["restore"]*(1+(pressure if self.policy=="adaptive" else 0)) < self.cost["replay"])
                t = time.perf_counter()
                try:
                    if restore_preferred and prefix_ok and cp.fingerprint == self.fingerprint and cp.prefix == digest(s.prompt.encode()) and path.stat().st_size == cp.size and file_digest(path) == cp.checksum:
                        ms = self.backend.restore(slot, cp.filename)
                        overhead += ms
                        read = cp.size
                        self._observe("restore",ms,len(s.prompt.encode()))
                        action = "restore"
                except Exception:
                    self.backend.erase(slot)
                    overhead += (time.perf_counter()-t)*1000
                    action = "replay-fallback"
                finally:
                    self._drop(s)
        before = time.perf_counter()
        result = self.backend.complete(s.slot,prompt)
        if action in ("new","replay","replay-fallback"):
            self._observe("replay",result.ttft_ms,len(prompt.encode()))
        measured = (before-start)*1000 + result.ttft_ms
        ttft = overhead + result.ttft_ms if self.backend.name == "synthetic" else measured
        s.prompt, s.last = prompt, self.clock
        return {"session":key,"resumed":resumed,"action":action,"eviction_reason":reason,
                "pressure":pressure,"ttft_ms":round(ttft,4),"completion_ms":round(ttft-result.ttft_ms+result.total_ms,4),
                "logical_write_bytes":written,"logical_restore_bytes":read,"checkpoint_bytes":sum(x.snapshot.size for x in self.sessions.values() if x.snapshot),
                "wall_ms":round((time.perf_counter()-start)*1000,4),"output":result.text}

    def purge(self):
        with self.lock:
            for s in self.sessions.values():
                self._drop(s)
