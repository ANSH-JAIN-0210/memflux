"""Real numerical causal attention and KV checkpoint probe.

Random weights, byte tokens, one attention layer. This validates tensor-state
reuse and measured CPU/storage behavior, not pretrained language-model quality.
Requires NumPy. No external model or network access.
"""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import time
import numpy as np
from .backend import Completion
from .core import Controller

class TinyAttention:
    name = "tiny-attention"
    def __init__(self, root, seed=42, dim=32):
        self.root = Path(root)
        rng = np.random.default_rng(seed)
        self.embed = rng.normal(0,.1,(256,dim))
        self.q,self.k,self.v = [rng.normal(0,1/np.sqrt(dim),(dim,dim)) for _ in range(3)]
        self.out = rng.normal(0,.1,(dim,256))
        self.dim = dim
        self.slots = {}

    def erase(self, slot):
        self.slots.pop(slot,None)

    def forward(self,slot,prompt):
        tokens=np.frombuffer(prompt.encode(),dtype=np.uint8)
        old,k,v=self.slots.get(slot,(np.empty(0,dtype=np.uint8),np.empty((0,self.dim)),np.empty((0,self.dim))))
        # Recompute at least the final token so we can return its logits.
        prefix=min(len(old),len(tokens)-1)
        while prefix and not np.array_equal(old[:prefix],tokens[:prefix]): prefix-=1
        x=self.embed[tokens[prefix:]]
        k=np.concatenate([k[:prefix],x@self.k])
        v=np.concatenate([v[:prefix],x@self.v])
        scores=(x@self.q)@k.T/np.sqrt(self.dim)
        mask=np.arange(len(tokens))[None,:]>np.arange(prefix,len(tokens))[:,None]
        scores[mask]=-np.inf
        weights=np.exp(scores-scores.max(axis=1,keepdims=True))
        weights/=weights.sum(axis=1,keepdims=True)
        logits=(weights@v)[-1]@self.out
        self.slots[slot]=(tokens.copy(),k,v)
        return logits

    def complete(self,slot,prompt):
        start=time.perf_counter()
        logits=self.forward(slot,prompt)
        ms=(time.perf_counter()-start)*1000
        # Hash rounded logits only for readable diagnostics; tests use allclose.
        return Completion(str(int(logits.argmax())),ms,ms)

    def save(self,slot,filename):
        start=time.perf_counter()
        tokens,k,v=self.slots[slot]
        with (self.root/filename).open("wb") as f: np.savez(f,tokens=tokens,k=k,v=v)
        return (time.perf_counter()-start)*1000

    def restore(self,slot,filename):
        start=time.perf_counter()
        with np.load(self.root/filename,allow_pickle=False) as obj:
            tokens,k,v=obj["tokens"],obj["k"],obj["v"]
        if tokens.ndim!=1 or tokens.dtype!=np.uint8 or k.shape!=(len(tokens),self.dim) or v.shape!=k.shape or not np.isfinite(k).all() or not np.isfinite(v).all():
            raise ValueError("invalid tensor snapshot")
        self.slots[slot]=(tokens,k,v)
        return (time.perf_counter()-start)*1000

def probe(out):
    rows=[]
    # Verify restored K/V tensors against full replay of identical tokens.
    with tempfile.TemporaryDirectory() as d:
        b=TinyAttention(d)
        b.forward(0,"alpha "*64)
        b.save(0,"tensor.kv")
        b.erase(0)
        b.restore(0,"tensor.kv")
        restored=b.forward(0,"alpha "*64+"beta")
        fresh=b.forward(1,"alpha "*64+"beta")
        np.testing.assert_allclose(restored,fresh,rtol=1e-12,atol=1e-12)
        max_error=float(np.max(np.abs(restored-fresh)))
        checkpoint_size=(Path(d)/"tensor.kv").stat().st_size
    for repeat in range(3):
        for policy in (("always","replay") if repeat%2 else ("replay","always")):
            with tempfile.TemporaryDirectory() as d:
                b=TinyAttention(d)
                c=Controller(b,d,slots=2,policy=policy,fingerprint="tiny-attention-seed42")
                for key in "ABCADB"*5:
                    prompt=(key+" local inference cache test ")*12
                    row=c.request(key,prompt)
                    # Same top-token result from a completely uncached reference.
                    reference=TinyAttention(d).complete(0,prompt)
                    assert row["output"]==reference.text
                    row.update(policy=policy,repeat=repeat)
                    rows.append(row)
                c.purge()
    result={"type":"measured CPU tensor experiment with random weights, not a pretrained LLM",
            "checkpoint_bytes":checkpoint_size,"max_absolute_logit_error":max_error,
            "requests":len(rows),"rows":rows}
    Path(out).write_text(json.dumps(result,indent=2))
    print(f"{len(rows)} actual tiny-attention requests; max restore logit error {max_error:.3g}; checkpoint {checkpoint_size} bytes")
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",required=True)
    a=p.parse_args()
    probe(a.out)
