"""Controlled resident/warm vs restored vs cold completion comparisons.

The cold and warm code paths may produce different greedy tokens in quantized
models. This probe never treats a warm/cold difference as checkpoint corruption.
"""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

from .core import file_digest
from .live_probe import prompt_for, server

def h(text):
    return hashlib.sha256(text.encode()).hexdigest()

def compare(backend, root, prompt, continuation):
    # Each comparison restores the identical saved state, not the state after warm completion.
    backend.erase(0)
    backend.erase(1)
    cold = backend.complete(0, prompt).text
    backend.save(0, "same.kv")
    same_size=(root/"same.kv").stat().st_size
    resident=backend.complete(0,prompt).text
    backend.erase(0)
    backend.restore(0,"same.kv")
    restored_same_slot=backend.complete(0,prompt).text
    backend.erase(0)
    backend.restore(1,"same.kv")
    restored_cross_slot=backend.complete(1,prompt).text
    (root/"same.kv").unlink()
    backend.erase(0)
    backend.erase(1)
    fresh_prefix=backend.complete(0,prompt).text
    backend.save(0,"extended.kv")
    resident_extended=backend.complete(0,continuation).text
    backend.erase(0)
    backend.restore(1,"extended.kv")
    restored_extended=backend.complete(1,continuation).text
    backend.erase(0)
    cold_extended=backend.complete(0,continuation).text
    (root/"extended.kv").unlink()
    backend.erase(0)
    backend.erase(1)
    return {"prompt_sha256":h(prompt),"continuation_sha256":h(continuation),
            "checkpoint_bytes":same_size,"cold_prefix_replay_match":cold==fresh_prefix,
            "resident_vs_cold":resident==cold,
            "restored_same_slot_vs_resident":restored_same_slot==resident,
            "restored_cross_slot_vs_resident":restored_cross_slot==resident,
            "restored_extended_vs_resident":restored_extended==resident_extended,
            "resident_extended_vs_cold":resident_extended==cold_extended,
            "hashes":{key:h(value) for key,value in (
                ("cold",cold),("resident",resident),("restored_same_slot",restored_same_slot),
                ("restored_cross_slot",restored_cross_slot),("resident_extended",resident_extended),
                ("restored_extended",restored_extended),("cold_extended",cold_extended))}}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--server",required=True)
    p.add_argument("--model",required=True)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--model-source",required=True)
    p.add_argument("--release",required=True)
    args=p.parse_args()
    out=args.out
    out.mkdir(parents=True,exist_ok=False)
    model=str(Path(args.model).resolve())
    binary=str(Path(args.server).resolve())
    rows=[]
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        with server(binary,model,root,"always",out/"server.log",2,2048) as (backend,_,_):
            for topic in "ABCD":
                for n in (6,12):
                    prompt=prompt_for(topic,n)
                    rows.append({"topic":topic,"repetitions":n,**compare(backend,root,prompt,prompt+" she")})
                    (out/"events.json").write_text(json.dumps(rows,indent=2))
    keys=("restored_same_slot_vs_resident","restored_cross_slot_vs_resident","restored_extended_vs_resident")
    result={"model_source":args.model_source,"model_sha256":file_digest(Path(model)),
            "server_sha256":file_digest(Path(binary)),"release":args.release,"cases":len(rows),
            "warm_restore_checks":sum(r[k] for r in rows for k in keys),
            "warm_restore_checks_total":len(rows)*len(keys),
            "cold_prefix_replay_matches":sum(r["cold_prefix_replay_match"] for r in rows),
            "warm_cold_same_matches":sum(r["resident_vs_cold"] for r in rows),
            "warm_cold_extended_matches":sum(r["resident_extended_vs_cold"] for r in rows)}
    (out/"summary.json").write_text(json.dumps(result,indent=2))
    print("MEMFLUX_DIAGNOSTIC "+json.dumps(result))
    if result["warm_restore_checks"] != result["warm_restore_checks_total"]:
        raise RuntimeError("restored output differs from resident cache state")

if __name__=="__main__":
    main()
