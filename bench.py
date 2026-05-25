import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_PERF_EVENTS = [
    "cycles",
    "instructions",
    "context-switches",
    "cpu-migrations",
    "page-faults",
]


def _mean(values: List[float]) -> float:
    return sum(values) / len(values) if values else float("nan")


def _stdev(values: List[float], mean: Optional[float] = None) -> float:
    if len(values) < 2:
        return float("nan")
    m = mean if mean is not None else _mean(values)
    variance = sum((v - m) ** 2 for v in values) / (len(values) - 1)
    return math.sqrt(variance)


def compute_stats(values: List[float]) -> Dict[str, float]:
    if not values:
        return {"mean": float("nan"), "stdev": float("nan"),
                "min": float("nan"), "max": float("nan"), "count": 0}
    m = _mean(values)
    return {
        "mean": m,
        "stdev": _stdev(values, m),
        "min": min(values),
        "max": max(values),
        "count": len(values),
    }


PERF_LINE_RE = re.compile(
    r"^\s*"
    r"(?P<value>[\d,]+(?:\.\d+)?|<not counted>|<not supported>)"
    r"\s+"
    r"(?P<event>[^\s#]+)"
)


def parse_perf_output(perf_stderr: str) -> Dict[str, Optional[float]]:
    """Parse `perf stat` stderr output into a dict of event -> float (or None)."""
    counters: Dict[str, Optional[float]] = {}
    for line in perf_stderr.splitlines():
        m = PERF_LINE_RE.match(line)
        if not m:
            continue
        raw_value = m.group("value")
        event = m.group("event").rstrip(",").strip()
        if raw_value in ("<not counted>", "<not supported>"):
            counters[event] = None
        else:
            try:
                counters[event] = float(raw_value.replace(",", ""))
            except ValueError:
                counters[event] = None
    return counters


def run_once(
    cmd: List[str],
    timeout: Optional[float],
    capture_stdout: bool,
    capture_stderr: bool,
    use_shell: bool,
    perf_prefix: Optional[List[str]],
) -> Dict[str, Any]:
    """Execute the workload once and return a result dict."""
    full_cmd = (perf_prefix or []) + cmd
    stdout_pipe = subprocess.PIPE if capture_stdout else subprocess.DEVNULL
    stderr_pipe = subprocess.PIPE

    timed_out = False
    exit_code: Optional[int] = None
    perf_counters: Optional[Dict[str, Optional[float]]] = None

    t_start = time.perf_counter()
    try:
        proc = subprocess.Popen(
            full_cmd,
            stdout=stdout_pipe,
            stderr=stderr_pipe,
            shell=use_shell,
            text=True,
        )
        try:
            stdout_raw, stderr_raw = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.kill()
            stdout_raw, stderr_raw = proc.communicate()
        exit_code = proc.returncode
    except FileNotFoundError as exc:
        t_end = time.perf_counter()
        return {
            "wall_time_s": t_end - t_start,
            "exit_code": None,
            "timed_out": False,
            "error": str(exc),
            "stdout": "",
            "stderr": "",
            "perf_counters": None,
        }

    t_end = time.perf_counter()
    wall_time = t_end - t_start

    stdout_data = stdout_raw or ""
    stderr_data = stderr_raw or ""

    perf_section = ""
    workload_stderr = stderr_data
    if perf_prefix:
        marker = "Performance counter stats"
        idx = stderr_data.find(marker)
        if idx != -1:
            perf_section = stderr_data[idx:]
            workload_stderr = stderr_data[:idx]
            perf_counters = parse_perf_output(perf_section)

    if not capture_stderr:
        workload_stderr = ""

    return {
        "wall_time_s": wall_time,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "error": None,
        "stdout": stdout_data if capture_stdout else "",
        "stderr": workload_stderr,
        "perf_counters": perf_counters,
    }


def build_report(
    label: str,
    cmd: List[str],
    runs: List[Dict[str, Any]],
    args_dict: Dict[str, Any],
) -> Dict[str, Any]:
    """Assemble the full JSON report structure."""
    successful_runs = [r for r in runs if not r["timed_out"] and r["error"] is None]
    times = [r["wall_time_s"] for r in successful_runs]

    perf_summary: Dict[str, Dict[str, float]] = {}
    if successful_runs and successful_runs[0]["perf_counters"] is not None:
        all_events: set = set()
        for r in successful_runs:
            if r["perf_counters"]:
                all_events.update(r["perf_counters"].keys())
        for event in sorted(all_events):
            vals = [
                r["perf_counters"][event]
                for r in successful_runs
                if r["perf_counters"] and event in r["perf_counters"]
                and r["perf_counters"][event] is not None
            ]
            perf_summary[event] = compute_stats(vals)  # type: ignore[arg-type]

    return {
        "label": label,
        "command": cmd,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "parameters": args_dict,
        "runs": runs,
        "summary": {
            "total_runs": len(runs),
            "successful_runs": len(successful_runs),
            "timed_out_runs": sum(1 for r in runs if r["timed_out"]),
            "error_runs": sum(1 for r in runs if r["error"] is not None),
            "wall_time_s": compute_stats(times),
            "perf_counters": perf_summary,
        },
    }


def format_summary_text(report: Dict[str, Any]) -> str:
    """Produce a human-readable summary string."""
    lines = []
    sep = "=" * 60
    lines.append(sep)
    lines.append(f"  Benchmark Report: {report['label']}")
    lines.append(sep)
    lines.append(f"  Command   : {' '.join(report['command'])}")
    lines.append(f"  Generated : {report['generated_at']}")
    lines.append("")

    s = report["summary"]
    lines.append("  Run Counts")
    lines.append(f"    Total      : {s['total_runs']}")
    lines.append(f"    Successful : {s['successful_runs']}")
    lines.append(f"    Timed-out  : {s['timed_out_runs']}")
    lines.append(f"    Errors     : {s['error_runs']}")
    lines.append("")

    wt = s["wall_time_s"]
    lines.append("  Wall-Clock Time (seconds)")
    lines.append(f"    Mean  : {wt['mean']:.6f}")
    lines.append(f"    StDev : {wt['stdev']:.6f}" if not math.isnan(wt["stdev"]) else "    StDev : N/A")
    lines.append(f"    Min   : {wt['min']:.6f}")
    lines.append(f"    Max   : {wt['max']:.6f}")
    lines.append(f"    Count : {wt['count']}")
    lines.append("")

    if s["perf_counters"]:
        lines.append("  Performance Counters")
        for event, stats in s["perf_counters"].items():
            lines.append(f"    [{event}]")
            lines.append(f"      Mean  : {stats['mean']:.0f}")
            lines.append(f"      StDev : {stats['stdev']:.0f}" if not math.isnan(stats["stdev"]) else "      StDev : N/A")
            lines.append(f"      Min   : {stats['min']:.0f}")
            lines.append(f"      Max   : {stats['max']:.0f}")
        lines.append("")

    lines.append("  Per-Run Wall Times")
    for i, run in enumerate(report["runs"], 1):
        status = "TIMEOUT" if run["timed_out"] else (
            f"ERR({run['error']})" if run["error"] else f"exit={run['exit_code']}"
        )
        lines.append(f"    #{i:>3}  {run['wall_time_s']:.6f}s  [{status}]")
    lines.append(sep)
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bench.py",
        description="Repeatedly run a workload and report timing + perf stats.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
        add_help=False,
    )
    parser.add_argument("-h", "--help", action="help", help="Show this help and exit.")
    parser.add_argument("--repeats", type=int, default=10, metavar="N")
    parser.add_argument("--timeout", type=float, default=None, metavar="SECONDS")
    parser.add_argument("--label", default="bench", metavar="LABEL")
    parser.add_argument("--output-dir", default=".", metavar="DIR")
    parser.add_argument("--perf", action="store_true")
    parser.add_argument("--perf-events", default=None, metavar="EVENTS")
    parser.add_argument("--no-stdout", action="store_true")
    parser.add_argument("--no-stderr", action="store_true")
    parser.add_argument("--shell", action="store_true")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]

    if "--" in argv:
        sep_idx = argv.index("--")
        bench_argv = argv[:sep_idx]
        workload_cmd = argv[sep_idx + 1:]
    else:
        bench_argv = argv
        workload_cmd = []

    parser = build_parser()
    args = parser.parse_args(bench_argv)

    if not workload_cmd:
        parser.error("No workload command specified. Provide the command after '--'.")

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    perf_prefix: Optional[List[str]] = None
    if args.perf:
        if sys.platform != "linux":
            print("WARNING: --perf is only supported on Linux. Ignoring.", file=sys.stderr)
        elif not shutil.which("perf"):
            print("WARNING: 'perf' not found in PATH. Ignoring --perf.", file=sys.stderr)
        else:
            events = args.perf_events or ",".join(DEFAULT_PERF_EVENTS)
            perf_prefix = ["perf", "stat", "-e", events]

    print(f"bench.py — Workload Benchmark")
    print(f"  Command   : {' '.join(workload_cmd)}")
    print(f"  Repeats   : {args.repeats}")
    print(f"  Timeout   : {args.timeout or 'none'}")
    print(f"  Perf stat : {'yes' if perf_prefix else 'no'}")
    print(f"  Label     : {args.label}")
    print(f"  Output    : {out_dir.resolve()}")
    print()

    runs: List[Dict[str, Any]] = []
    for i in range(1, args.repeats + 1):
        result = run_once(
            cmd=workload_cmd,
            timeout=args.timeout,
            capture_stdout=not args.no_stdout,
            capture_stderr=not args.no_stderr,
            use_shell=args.shell,
            perf_prefix=perf_prefix,
        )
        result["run_index"] = i
        runs.append(result)
        print(f"  Run {i}/{args.repeats} ... {result['wall_time_s']:.4f}s")

    args_dict = {
        "repeats": args.repeats,
        "timeout": args.timeout,
        "perf": args.perf,
        "perf_events": args.perf_events,
        "shell": args.shell,
    }

    report = build_report(args.label, workload_cmd, runs, args_dict)

    json_path = out_dir / f"{args.label}.report.json"
    summary_path = out_dir / f"{args.label}.summary.txt"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    summary_text = format_summary_text(report)
    summary_path.write_text(summary_text + "\n", encoding="utf-8")

    print()
    print(summary_text)
    print()
    print(f"  Reports written to:")
    print(f"    {json_path.resolve()}")
    print(f"    {summary_path.resolve()}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
