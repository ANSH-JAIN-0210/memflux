"""Paired, real llama-server experiment on a small pretrained GGUF.

Starts exclusive localhost-only CPU servers; never modifies global caches.
Outputs explicit hardware/environment data, native/controlled comparisons and
correctness checks. Model weights and server binary are supplied by operator.
"""
import argparse
import contextlib
from collections import defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import random
import re
import shutil
import socket
import statistics
import subprocess
import tempfile
import threading
import time
from urllib.request import urlopen

from .backend import Llama
from .core import Controller, file_digest
from .telemetry import io_pressure

POLICIES = ("native", "native-no-ram", "replay", "always", "adaptive", "adaptive-no-pressure")

def mem_kib(pid):
    values = {}
    for path in (f"/proc/{pid}/status", f"/proc/{pid}/smaps_rollup"):
        try:
            for line in Path(path).read_text().splitlines():
                key, _, rest = line.partition(":")
                if key in ("VmRSS", "VmHWM", "Rss", "Pss", "Private_Dirty"):
                    values[key + "_kib"] = int(rest.split()[0])
        except (OSError, ValueError, IndexError):
            pass
    return values

def io_counts(pid):
    result = {}
    try:
        for line in Path(f"/proc/{pid}/io").read_text().splitlines():
            key, _, val = line.partition(":")
            if key in ("read_bytes", "write_bytes", "rchar", "wchar"):
                result[key] = int(val)
    except (OSError, ValueError):
        pass
    return result

def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]

@contextlib.contextmanager
def server(binary, model, root, policy, log_path, threads, context):
    endpoint = port()
    help_text = subprocess.run([binary, "--help"], capture_output=True, text=True, timeout=30)
    help_text = help_text.stdout + help_text.stderr
    args = [binary, "-m", model, "--host", "127.0.0.1", "--port", str(endpoint),
            "-np", "2", "-c", str(context), "-t", str(threads), "-ngl", "0", "--slots",
            "--slot-save-path", str(root)]
    if policy != "native" and "--cache-ram" in help_text:
        args += ["--cache-ram", "0"]
    if policy != "native" and "--cache-disk" in help_text:
        # Native disk cache is deliberately left disabled (no path supplied).
        pass
    with log_path.open("w") as log:
        proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 90
            url = f"http://127.0.0.1:{endpoint}"
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(f"server exited {proc.returncode}; see {log_path}")
                try:
                    with urlopen(url + "/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(.15)
            else:
                raise TimeoutError(f"server health timeout; see {log_path}")
            yield Llama(url), proc.pid, args
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

def prompt_for(k, repetitions=4):
    topics = {
        "A": "Lily found a bright green frog beside a quiet pond. She wondered where the frog lived. ",
        "B": "Tom made a paper boat and carried it to the blue river. He wanted to see where it would sail. ",
        "C": "Mia walked through the forest and heard the birds. A small rabbit hid behind a tree. ",
        "D": "Ben baked a cake for his sister. He put a candle on top and waited for her to arrive. ",
    }
    return topics[k] * repetitions + "Then"

def trace_requests(trace, cycles, repetitions):
    """Return a deterministic held-out workload, including one-use sessions and
    mixed prefix sizes. The same request sequence is used for every policy."""
    if trace == "legacy":
        return [(key, prompt_for(key, repetitions)) for key in "ABCADB"*cycles]
    if trace != "mixed":
        raise ValueError("unknown trace")
    result = []
    for cycle in range(cycles):
        sequence = ("A", "B", "A", "C", "D", "A", "B", "E", "A", "C", "F", "B")
        for key in sequence:
            # Cold sessions E,F never recur, unlike A,B and C.
            identity = f"{key}-{cycle}" if key in "EF" else key
            topic = {"E":"C","F":"D"}.get(key,key)
            length = max(1, repetitions * {"A":2,"B":1,"C":1,"D":1,"E":1,"F":1}[key])
            prompt = prompt_for(topic,length)
            if key in "EF":
                prompt = f"New task {identity}. " + prompt
            result.append((identity,prompt))
    return result

def output_consistency(rows):
    groups=defaultdict(set)
    for row in rows:
        groups[row["prompt_sha256"]].add(row["output_sha256"])
    return {"unique_prompts":len(groups), "mismatch_count":sum(len(v)>1 for v in groups.values()),
            "mismatched_prompt_sha256":[k for k,v in sorted(groups.items()) if len(v)>1]}

def build_fixture(path):
    path.write_text("\n".join(f"int f{i}(int x) {{ return (x ^ {i}) * 17 + x / 3; }}" for i in range(3500)))

def build_job(source, output, rows):
    start = time.perf_counter()
    result = subprocess.run(["cc", "-O2", "-c", str(source), "-o", str(output)],
                            capture_output=True, text=True, timeout=120)
    end=time.perf_counter()
    rows.append({"elapsed_ms": (end-start)*1000, "returncode": result.returncode, "start_s":start,"end_s":end})
    if result.returncode:
        rows[-1]["error"] = result.stderr[-2000:]

def verify_backend(backend, root, repetitions):
    prompt = prompt_for("A", repetitions)
    backend.erase(0)
    baseline = backend.complete(0, prompt).text
    backend.save(0, "verification.kv")
    size = (root/"verification.kv").stat().st_size
    backend.erase(0)
    backend.restore(0, "verification.kv")
    restored = backend.complete(0, prompt).text
    backend.erase(1)
    extended = backend.complete(1, prompt+" she").text
    restored_extended = backend.complete(0, prompt+" she").text
    (root/"verification.kv").unlink()
    backend.erase(0)
    backend.erase(1)
    return {"checkpoint_bytes":size, "same_prompt_match":baseline==restored,
            "extended_prompt_match":extended==restored_extended}

def sustained_build(source, output, rows, stop):
    while not stop.is_set():
        build_job(source,output,rows)
        if rows[-1]["returncode"]:
            return

def percentile(values,p):
    return sorted(values)[max(0, math.ceil(len(values)*p)-1)] if values else None

def aggregate(rows):
    result=[]
    for scenario in sorted({r["scenario"] for r in rows}):
        for policy in POLICIES:
            selected=[r for r in rows if r["policy"]==policy and r["scenario"]==scenario]
            if not selected: continue
            resumed=[r["ttft_ms"] for r in selected if r["resumed"]]
            out={"scenario":scenario,"policy":policy,"requests":len(selected),
                 "resumed":len(resumed),"p50_resume_ms":statistics.median(resumed) if resumed else None,
                 "p95_resume_ms":percentile(resumed,.95),"writes_bytes":sum(r["logical_write_bytes"] for r in selected),
                 "restores":sum(r["action"]=="restore" for r in selected),
                 "max_sampled_rss_kib":max((r.get("memory",{}).get("VmRSS_kib",0) for r in selected),default=0)}
            result.append(out)
    return result

def run(args):
    out=Path(args.out).resolve()
    out.mkdir(parents=True,exist_ok=False)
    binary=str(Path(args.server).resolve())
    model=str(Path(args.model).resolve())
    trace=trace_requests(args.trace,args.cycles,args.prompt_repetitions)
    selected_policies=tuple(args.policies.split(","))
    if len(set(selected_policies))!=len(selected_policies) or not set(selected_policies)<=set(POLICIES):
        raise ValueError("invalid or duplicate policy")
    if "always" not in selected_policies:
        raise ValueError("always policy required for restoration verification")
    manifest={"model_sha256":file_digest(Path(model)), "model_source":args.model_source,
              "server_sha256":file_digest(Path(binary)), "server_release":args.release,
              "platform":platform.platform(), "cpu_count":os.cpu_count(), "threads":args.threads,
              "cpu_only":True,"repeats":args.repeats,"cycles":args.cycles,
              "context_total":args.context,"slots":2,"prompt_repetitions":args.prompt_repetitions,
              "measurement":"actual pretrained inference; CPU; warm filesystem; RSS sampled after requests",
              "trace":args.trace,"trace_requests":len(trace),"policies":selected_policies,
              "checkpoint_quota_mib":args.quota_mib,"checkpoint_write_budget_mib":args.budget_mib,
              "checkpoint_parent":str(Path(args.checkpoint_parent).resolve()) if args.checkpoint_parent else "system temporary directory",
              "sustained_build":args.sustained_build}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2))
    fixture=out/"fixture.c"
    build_fixture(fixture)
    rows=[]; builds=[]; verification=[]
    logs=out/"logs";logs.mkdir()
    for rep in range(args.repeats):
        for scenario in ("idle","build"):
            order=list(selected_policies)
            random.Random(42+rep).shuffle(order)
            if scenario=="build":
                times=[]
                build_job(fixture,out/"solo.o",times)
                if times[0]["returncode"]: raise RuntimeError(times[0])
                builds.append({"repeat":rep,"policy":"solo",**times[0]})
            for policy in order:
                with tempfile.TemporaryDirectory(dir=args.checkpoint_parent) as tmp:
                    root=Path(tmp)
                    with server(binary,model,root,policy,logs/f"{scenario}-{rep}-{policy}.log",args.threads,args.context) as (backend,pid,command):
                        initial_rss=mem_kib(pid); initial_io=io_counts(pid)
                        if policy=="always" and scenario=="idle":
                            verification.append({"repeat":rep,**verify_backend(backend,root,args.prompt_repetitions)})
                        controller=None if policy.startswith("native") else Controller(backend,root,slots=2,policy=policy,
                                        fingerprint=manifest["model_sha256"]+manifest["server_sha256"], quota=args.quota_mib*1024**2, budget=args.budget_mib*1024**2)
                        timings=[]; thread=None; stop_build=threading.Event()
                        if scenario=="build":
                            thread=threading.Thread(target=sustained_build if args.sustained_build else build_job,
                                args=(fixture,out/"concurrent.o",timings,stop_build) if args.sustained_build else (fixture,out/"concurrent.o",timings))
                            thread.start()
                        seen=set()
                        inference_start=time.perf_counter()
                        try:
                            for request_index,(key,prompt) in enumerate(trace):
                                if controller:
                                    row=controller.request(key,prompt,io_pressure())
                                else:
                                    completion=backend.complete(-1,prompt)
                                    row={"session":key,"resumed":key in seen,"action":"native",
                                         "ttft_ms":completion.ttft_ms,"completion_ms":completion.total_ms,
                                         "logical_write_bytes":0,"logical_restore_bytes":0,"output":completion.text}
                                seen.add(key)
                                row.update(repeat=rep,scenario=scenario,policy=policy,request_index=request_index,prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),memory=mem_kib(pid),
                                           output_sha256=hashlib.sha256(row.pop("output").encode()).hexdigest())
                                rows.append(row)
                        finally:
                            inference_end=time.perf_counter()
                            if thread:
                                stop_build.set()
                                thread.join()
                            if controller: controller.purge()
                        if thread:
                            if not timings or any(t["returncode"] for t in timings): raise RuntimeError("build failed")
                            overlap=sum(max(0.,min(inference_end,t["end_s"])-max(inference_start,t["start_s"]))*1000 for t in timings)
                            duration=(inference_end-inference_start)*1000
                            builds.append({"repeat":rep,"policy":policy,"inference_overlap_ms":overlap,
                                "inference_duration_ms":duration,"overlap_fraction":min(1.,overlap/max(duration,1e-9)),
                                "compile_count":len(timings),"elapsed_ms":statistics.median(t["elapsed_ms"] for t in timings),
                                "returncode":0,"start_s":timings[0]["start_s"],"end_s":timings[-1]["end_s"],
                                "compile_times_ms":[t["elapsed_ms"] for t in timings]})
                        manifest.setdefault("run_resources",[]).append({"repeat":rep,"policy":policy,"scenario":scenario,
                            "initial_memory":initial_rss,"final_memory":mem_kib(pid),"initial_io":initial_io,"final_io":io_counts(pid),
                            "command_flags":[x for x in command[1:] if x not in (model,str(root))]})
                (out/"events.jsonl").write_text("".join(json.dumps(r)+"\n" for r in rows))
    summary={"verification":verification,"policies":aggregate(rows),"builds":builds,
             "requests":len(rows),"output_consistency":output_consistency(rows),"qualifications":["Pretrained model, CPU runner; not a consumer GPU benchmark.",
                "RSS includes model, allocator and KV buffers. GPU not measured.",
                "Native means automatic llama-server slot/cache selection. Native-no-ram disables optional RAM cache with the same flag as controller variants; this matches configuration, not empirically equal peak RSS.",
                "Writes are checkpoint host file sizes, not NAND writes; native zero is uninstrumented checkpoint writes.",
                "Compiler wall time may include overlapping work only during request execution."]}
    (out/"summary.json").write_text(json.dumps(summary,indent=2))
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2))
    print("MEMFLUX_RESULT "+json.dumps(summary,separators=(",",":")))
    if not all(v["same_prompt_match"] and v["extended_prompt_match"] for v in verification):
        raise RuntimeError("checkpoint correctness mismatch; inspect before interpreting performance")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--server",required=True)
    p.add_argument("--model",required=True)
    p.add_argument("--model-source",required=True)
    p.add_argument("--release",required=True)
    p.add_argument("--out",required=True)
    p.add_argument("--threads",type=int,default=2)
    p.add_argument("--context",type=int,default=512)
    p.add_argument("--prompt-repetitions",type=int,default=4)
    p.add_argument("--repeats",type=int,default=2)
    p.add_argument("--cycles",type=int,default=3)
    p.add_argument("--trace",choices=("legacy","mixed"),default="legacy")
    p.add_argument("--policies",default=",".join(POLICIES))
    p.add_argument("--quota-mib",type=int,default=128)
    p.add_argument("--budget-mib",type=int,default=256)
    p.add_argument("--checkpoint-parent",help="existing local directory on chosen storage device")
    p.add_argument("--sustained-build",action="store_true")
    args=p.parse_args()
    if not 1<=args.repeats<=5 or not 1<=args.cycles<=10 or not 1<=args.threads<=8 or not 256<=args.context<=4096 or not 1<=args.prompt_repetitions<=30:
        p.error("bounded experiment: repeats 1–5, cycles 1–10, threads 1–8")
    if not 1<=args.quota_mib<=2048 or not 1<=args.budget_mib<=8192:
        p.error("quota 1–2048 MiB, write budget 1–8192 MiB")
    run(args)

if __name__=="__main__":
    main()
