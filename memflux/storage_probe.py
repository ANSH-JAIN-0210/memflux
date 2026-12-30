"""Bounded real filesystem probe. Does not represent LLM inference or raw SSD I/O."""
import argparse
import json
import os
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import tempfile
import time

def compile_job(root, out):
    return subprocess.Popen(["cc","-O2","-c",str(root/"fixture.c"),"-o",str(out)],
                            stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)

def probe(out, repeats):
    if shutil.which("cc") is None: raise RuntimeError("cc required")
    rows=[]
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        # Fixed local synthetic source. No external repository required.
        (root/"fixture.c").write_text("\n".join(f"int f{i}(int x) {{ return (x ^ {i}) * 17 + x / 3; }}" for i in range(3500)))
        data=random.Random(42).randbytes(8*1024**2)
        for repeat in range(repeats):
            order=["solo","write-read"]
            random.Random(42+repeat).shuffle(order)
            for mode in order:
                obj=root/"fixture.o"
                obj.unlink(missing_ok=True)
                start=time.perf_counter()
                job=compile_job(root,obj)
                io_ms=0.; read_ms=0.; byte_count=0
                if mode=="write-read":
                    t=time.perf_counter()
                    with (root/"cache.bin").open("wb") as f:
                        f.write(data)
                        f.flush()
                        os.fsync(f.fileno())
                    io_ms=(time.perf_counter()-t)*1000
                    t=time.perf_counter()
                    assert (root/"cache.bin").read_bytes()==data
                    read_ms=(time.perf_counter()-t)*1000
                    byte_count=len(data)
                    (root/"cache.bin").unlink()
                _,err=job.communicate(timeout=120)
                if job.returncode: raise RuntimeError(err.decode())
                # Parent waits for compiler after I/O; total is an upper bound on compile completion.
                rows.append({"repeat":repeat,"mode":mode,"elapsed_ms":(time.perf_counter()-start)*1000,
                             "fsync_write_ms":io_ms,"warm_read_ms":read_ms,"logical_write_bytes":byte_count})
    result={"description":"Measured local filesystem + compiler fixture. Elapsed time includes parent observation delay; reads may be page cached. Not a physical SSD benchmark.",
            "rows":rows,
            "median_elapsed_ms":{m:statistics.median(r["elapsed_ms"] for r in rows if r["mode"]==m) for m in ("solo","write-read")},
            "median_fsync_ms":statistics.median(r["fsync_write_ms"] for r in rows if r["mode"]=="write-read")}
    Path(out).write_text(json.dumps(result,indent=2))
    print(json.dumps(result["median_elapsed_ms"]))
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",required=True)
    p.add_argument("--repeats",type=int,default=5)
    a=p.parse_args()
    if not 1<=a.repeats<=20: p.error("repeats must be 1–20")
    probe(a.out,a.repeats)
