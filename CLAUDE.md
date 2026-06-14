# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this project does

`vm_benchmark` measures the CPU overhead of running a workload inside a virtual machine (VM) versus natively on macOS. The default workload is SHA256-hashing 200 MB of random data 30 times (`cpu_workload.py`). Results are saved as JSON reports and compared using `Overhead% = ((T_vm - T_native) / T_native) × 100`.

## Running benchmarks

**Quick run (native or inside VM):**
```bash
bash run_experiment.sh native   # on Mac
bash run_experiment.sh vm       # inside the VM
```

**Manual benchmark (custom workload or options):**
```bash
python3 bench.py --repeats 10 --label native --output-dir results -- python3 cpu_workload.py
```

**Compare results after both runs:**
```bash
python3 compare.py results/native.report.json results/vm.report.json
```

**Automated end-to-end pipeline over SSH (requires VM with port forwarding):**
```bash
python3 run_all.py --vm-user vboxuser --vm-host localhost --vm-port 2222 --repeats 10
```

**Tkinter GUI:**
```bash
python3 gui.py
```

No build step or dependency installation is needed — the project uses only Python stdlib.

## Architecture

The data flow is: `bench.py` produces `.report.json` files → `compare.py` (or `run_all.py`, or `gui.py`) reads and diffs them.

**`bench.py`** is the core engine. It accepts any shell command after `--`, runs it N times via `subprocess.Popen`, records wall-clock time per run, optionally collects Linux `perf stat` counters (Linux only, ignored silently on macOS), then writes two output files:
- `<label>.report.json` — full structured report including per-run data and aggregated stats
- `<label>.summary.txt` — human-readable version of the same

**`run_all.py`** automates the full native-vs-VM comparison by: (1) running `bench.py` locally, (2) SCP-ing `bench.py` + `cpu_workload.py` to the VM, (3) SSHing into the VM to run `bench.py` there, (4) SCP-ing the result back, then (5) printing the overhead comparison. Assumes VirtualBox-style port-forwarding (localhost:2222, user `vboxuser`) by default.

**`gui.py`** is a Tkinter notebook with three tabs:
- **Run** — wraps `bench.py` with a form UI; streams subprocess stdout to a dark terminal widget via a background thread + `queue.Queue` + `.after()` polling
- **Compare** — loads two JSON reports, displays a stats table, overhead percentage (color-coded green/orange/red), and a canvas bar chart
- **SSH Pipeline** — wraps `run_all.py` with a form UI; same streaming pattern as Run tab

## Report JSON schema

```json
{
  "label": "native",
  "command": ["python3", "cpu_workload.py"],
  "generated_at": "<ISO-8601>",
  "parameters": { "repeats": 10, "timeout": null, "perf": false, ... },
  "runs": [{ "run_index": 1, "wall_time_s": 1.23, "exit_code": 0, "timed_out": false, "error": null, "perf_counters": null, ... }],
  "summary": {
    "total_runs": 10, "successful_runs": 10, "timed_out_runs": 0, "error_runs": 0,
    "wall_time_s": { "mean": 1.23, "stdev": 0.01, "min": 1.21, "max": 1.25, "count": 10 },
    "perf_counters": { "cycles": { "mean": ..., "stdev": ..., "min": ..., "max": ..., "count": ... } }
  }
}
```

`compare.py` and `run_all.py` both read `report["summary"]["wall_time_s"]["mean"]` as the primary metric. The `perf_counters` key is `null` unless `--perf` was passed and the run was on Linux with `perf` in PATH.
