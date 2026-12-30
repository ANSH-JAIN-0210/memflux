"""Paired, real llama-server experiment on a small pretrained GGUF.

Starts exclusive localhost-only CPU servers; never modifies global caches.
Outputs explicit hardware/environment data, native/controlled comparisons and
correctness checks. Model weights and server binary are supplied by operator.
"""
import argparse
import contextlib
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

POLICIES = ("native", "replay", "always", "adaptive", "adaptive-no-pressure")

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
def server(binary, model, root, policy, log_path, threads):
    endpoint = port()
    help_text = subprocess.run([binary, "--help"], capture_output=True, text=True, timeout=30)
    help_text = help_text.stdout + help_text.stderr
    args = [binary, "-m", model, "--host", "127.0.0.1", "--port", str(endpoint),
            "-np", "2", "-c", "512", "-t", str(threads), "-ngl", "0", "--slots",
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

def prompt_for(k):
    topics = {
        "A": "Lily found a bright green frog beside a quiet pond. She wondered where the frog lived. ",
        "B": "Tom made a paper boat and carried it to the blue river. He wanted to see where it would sail. ",
        "C": "Mia walked through the forest and heard the birds. A small rabbit hid behind a tree. ",
        "D": "Ben baked a cake for his sister. He put a candle on top and waited for her to arrive. ",
    }
    return topics[k] * 4 + "Then"

def build_fixture(path):
    path.write_text("\n".join(f"int f{i}(int x) {{ return (x ^ {i}) * 17 + x / 3; }}" for i in range(3500)))

def build_job(source, output, rows):
    start = time.perf_counter()
    result = subprocess.run(["cc", "-O2", "-c", str(source), "-o", str(output)],
                            capture_output=True, text=True, timeout=120)
    rows.append({"elapsed_ms": (time.perf_counter()-start)*1000, "returncode": result.returncode})
    if result.returncode:
        rows[-1]["error"] = result.stderr[-2000:]

def verify_backend(backend, root):
    prompt = prompt_for("A")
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
                 "resumed":len(resumed),"p50_resume_ms":statistics.median(resumed),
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
    manifest={"model_sha256":file_digest(Path(model)), "model_source":args.model_source,
              "server_sha256":file_digest(Path(binary)), "server_release":args.release,
              "platform":platform.platform(), "cpu_count":os.cpu_count(), "threads":args.threads,
              "cpu_only":True,"repeats":args.repeats,"cycles":args.cycles,
              "context_total":512,"slots":2,
              "measurement":"actual pretrained inference; cloud CPU; warm filesystem; RSS sampled after requests"}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2))
    fixture=out/"fixture.c"
    build_fixture(fixture)
    rows=[]; builds=[]; verification=[]
    logs=out/"logs";logs.mkdir()
    for rep in range(args.repeats):
        for scenario in ("idle","build"):
            order=list(POLICIES)
            random.Random(42+rep).shuffle(order)
            if scenario=="build":
                times=[]
                build_job(fixture,out/"solo.o",times)
                if times[0]["returncode"]: raise RuntimeError(times[0])
                builds.append({"repeat":rep,"policy":"solo",**times[0]})
            for policy in order:
                with tempfile.TemporaryDirectory() as tmp:
                    root=Path(tmp)
                    with server(binary,model,root,policy,logs/f"{scenario}-{rep}-{policy}.log",args.threads) as (backend,pid,command):
                        initial_rss=mem_kib(pid); initial_io=io_counts(pid)
                        if policy=="always" and scenario=="idle":
                            verification.append({"repeat":rep,**verify_backend(backend,root)})
                        controller=None if policy=="native" else Controller(backend,root,slots=2,policy=policy,
                                        fingerprint=manifest["model_sha256"]+manifest["server_sha256"])
                        timings=[]; thread=None
                        if scenario=="build":
                            thread=threading.Thread(target=build_job,args=(fixture,out/"concurrent.o",timings))
                            thread.start()
                        seen=set()
                        try:
                            for key in "ABCADB"*args.cycles:
                                prompt=prompt_for(key)
                                if controller:
                                    row=controller.request(key,prompt,io_pressure())
                                else:
                                    completion=backend.complete(-1,prompt)
                                    row={"session":key,"resumed":key in seen,"action":"native",
                                         "ttft_ms":completion.ttft_ms,"completion_ms":completion.total_ms,
                                         "logical_write_bytes":0,"logical_restore_bytes":0,"output":completion.text}
                                seen.add(key)
                                row.update(repeat=rep,scenario=scenario,policy=policy,memory=mem_kib(pid),
                                           output_sha256=hashlib.sha256(row.pop("output").encode()).hexdigest())
                                rows.append(row)
                        finally:
                            if thread: thread.join()
                            if controller: controller.purge()
                        if thread:
                            if not timings or timings[0]["returncode"]: raise RuntimeError("build failed")
                            builds.append({"repeat":rep,"policy":policy,**timings[0]})
                        manifest.setdefault("run_resources",[]).append({"repeat":rep,"policy":policy,"scenario":scenario,
                            "initial_memory":initial_rss,"final_memory":mem_kib(pid),"initial_io":initial_io,"final_io":io_counts(pid),
                            "command_flags":[x for x in command[1:] if x not in (model,str(root))]})
                (out/"events.jsonl").write_text("".join(json.dumps(r)+"\n" for r in rows))
    summary={"verification":verification,"policies":aggregate(rows),"builds":builds,
             "requests":len(rows),"qualifications":["Tiny pretrained model, CPU cloud runner; not a consumer GPU benchmark.",
                "RSS includes model, allocator and KV buffers. GPU not measured.",
                "Native means automatic llama-server slot/cache selection, not explicit controller slots.",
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
    p.add_argument("--repeats",type=int,default=2)
    p.add_argument("--cycles",type=int,default=3)
    args=p.parse_args()
    if not 1<=args.repeats<=5 or not 1<=args.cycles<=10 or not 1<=args.threads<=8:
        p.error("bounded experiment: repeats 1–5, cycles 1–10, threads 1–8")
    run(args)

if __name__=="__main__":
    main()
