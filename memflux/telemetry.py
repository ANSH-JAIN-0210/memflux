import platform, os, shutil
from pathlib import Path

def doctor(path="."):
    result = {"platform":platform.platform(),"python":platform.python_version(),
              "cpu_count":os.cpu_count(),"free_disk_bytes":shutil.disk_usage(path).free}
    try:
        result["meminfo"] = {line.split(":")[0]:line.split(":")[1].strip() for line in Path("/proc/meminfo").read_text().splitlines() if line.split(":")[0] in ("MemTotal","MemAvailable","SwapTotal")}
    except OSError: pass
    return result

def io_pressure():
    try:
        line = Path("/proc/pressure/io").read_text().splitlines()[0]
        return min(1.,float(line.split("avg10=")[1].split()[0])/100)
    except (OSError,ValueError,IndexError): return 0.
