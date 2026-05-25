#!/usr/bin/env python3
"""
run_all.py — automated Native vs VM comparison over SSH

Usage:
    python3 run_all.py --vm-user vboxuser --vm-port 2222

Steps:
    1. Run bench.py locally (native)
    2. Copy files to the VM via SCP
    3. Run bench.py inside the VM
    4. Retrieve the result
    5. Print Overhead%
"""

import argparse
import json
import math
import os
import subprocess
import sys
from pathlib import Path

VM_HOST     = "localhost"
VM_PORT     = 2222
VM_USER     = "vboxuser"
REPEATS     = 10
RESULTS_DIR = "results"
REMOTE_DIR  = "~/vm_benchmark"

FILES_TO_COPY = [
    "bench.py",
    "cpu_workload.py",
]


def step(msg: str):
    print(f"\n{'='*55}")
    print(f"  {msg}")
    print(f"{'='*55}")


def info(msg: str):
    print(f"  {msg}")


def run_local(cmd: list[str]) -> int:
    result = subprocess.run(cmd)
    return result.returncode


def run_ssh(user: str, host: str, port: int, remote_cmd: str) -> int:
    cmd = [
        "ssh",
        "-p", str(port),
        "-o", "StrictHostKeyChecking=no",
        "-o", "BatchMode=no",
        f"{user}@{host}",
        remote_cmd,
    ]
    result = subprocess.run(cmd)
    return result.returncode


def scp_to_vm(user: str, host: str, port: int, local_path: str, remote_path: str) -> int:
    cmd = [
        "scp",
        "-P", str(port),
        "-o", "StrictHostKeyChecking=no",
        local_path,
        f"{user}@{host}:{remote_path}",
    ]
    result = subprocess.run(cmd, capture_output=True)
    return result.returncode


def scp_from_vm(user: str, host: str, port: int, remote_path: str, local_path: str) -> int:
    cmd = [
        "scp",
        "-P", str(port),
        "-o", "StrictHostKeyChecking=no",
        f"{user}@{host}:{remote_path}",
        local_path,
    ]
    result = subprocess.run(cmd, capture_output=True)
    return result.returncode


def load_mean(json_path: str) -> float:
    with open(json_path, encoding="utf-8") as f:
        report = json.load(f)
    return report["summary"]["wall_time_s"]["mean"]


def load_stats(json_path: str) -> dict:
    with open(json_path, encoding="utf-8") as f:
        report = json.load(f)
    return report["summary"]["wall_time_s"]


def overhead_percent(t_native: float, t_vm: float) -> float:
    return (t_vm - t_native) / t_native * 100


def verdict(overhead: float) -> str:
    if overhead < 0:
        return "VM is faster (check test conditions)"
    elif overhead < 3:
        return "minimal overhead (< 3%)"
    elif overhead < 10:
        return "low overhead (3–10%)"
    elif overhead < 25:
        return "moderate overhead (10–25%)"
    elif overhead < 50:
        return "significant overhead (25–50%)"
    else:
        return "high overhead (> 50%)"


def main():
    parser = argparse.ArgumentParser(description="Native vs VM benchmark")
    parser.add_argument("--vm-user", default=VM_USER,  help=f"SSH user (default: {VM_USER})")
    parser.add_argument("--vm-host", default=VM_HOST,  help=f"SSH host (default: {VM_HOST})")
    parser.add_argument("--vm-port", default=VM_PORT,  type=int, help=f"SSH port (default: {VM_PORT})")
    parser.add_argument("--repeats", default=REPEATS,  type=int, help=f"Repeats (default: {REPEATS})")
    args = parser.parse_args()

    os.makedirs(RESULTS_DIR, exist_ok=True)

    step("Step 1/4: Running benchmark natively (Mac)")
    rc = run_local([
        "python3", "bench.py",
        "--repeats", str(args.repeats),
        "--label", "native",
        "--output-dir", RESULTS_DIR,
        "--", "python3", "cpu_workload.py",
    ])
    if rc != 0:
        print("Error: native benchmark failed")
        sys.exit(1)

    step("Step 2/4: Copying files to VM")
    run_ssh(args.vm_user, args.vm_host, args.vm_port,
            f"mkdir -p {REMOTE_DIR}/results")

    for f in FILES_TO_COPY:
        info(f"Copying {f} → VM:{REMOTE_DIR}/{f}")
        rc = scp_to_vm(args.vm_user, args.vm_host, args.vm_port,
                       f, f"{REMOTE_DIR}/{f}")
        if rc != 0:
            print(f"Error: failed to copy {f}")
            sys.exit(1)
    info("Files copied successfully")

    step("Step 3/4: Running benchmark in VM")
    rc = run_ssh(args.vm_user, args.vm_host, args.vm_port,
                 f"cd {REMOTE_DIR} && python3 bench.py "
                 f"--repeats {args.repeats} "
                 f"--label vm "
                 f"--output-dir results "
                 f"-- python3 cpu_workload.py")
    if rc != 0:
        print("Error: VM benchmark failed")
        sys.exit(1)

    step("Step 4/4: Retrieving results from VM")
    vm_json_local = f"{RESULTS_DIR}/vm.report.json"
    rc = scp_from_vm(args.vm_user, args.vm_host, args.vm_port,
                     f"{REMOTE_DIR}/results/vm.report.json",
                     vm_json_local)
    if rc != 0:
        print("Error: failed to retrieve vm.report.json")
        sys.exit(1)
    info(f"Saved: {vm_json_local}")

    native_json = f"{RESULTS_DIR}/native.report.json"
    t_native = load_mean(native_json)
    t_vm     = load_mean(vm_json_local)
    overhead = overhead_percent(t_native, t_vm)

    native_stats = load_stats(native_json)
    vm_stats     = load_stats(vm_json_local)

    print(f"\n{'='*55}")
    print("  RESULT: Native vs VM")
    print(f"{'='*55}")
    print(f"\n  {'Metric':<25} {'Native':>10} {'VM':>10}")
    print(f"  {'-'*25} {'-'*10} {'-'*10}")
    print(f"  {'Mean time (s)':<25} {t_native:>10.4f} {t_vm:>10.4f}")
    print(f"  {'Min time (s)':<25} {native_stats['min']:>10.4f} {vm_stats['min']:>10.4f}")
    print(f"  {'Max time (s)':<25} {native_stats['max']:>10.4f} {vm_stats['max']:>10.4f}")
    print(f"  {'Std deviation':<25} {native_stats['stdev']:>10.4f} {vm_stats['stdev']:>10.4f}")
    print(f"\n  {'─'*45}")
    print(f"  Overhead = ({t_vm:.4f} - {t_native:.4f}) / {t_native:.4f} × 100%")
    print(f"  Overhead = {overhead:+.2f}%")
    print(f"  Verdict  : {verdict(overhead)}")
    print(f"{'='*55}\n")


if __name__ == "__main__":
    main()