import json
import sys
import os


def load_report(path):
    if not os.path.exists(path):
        print(f"Error: file '{path}' not found")
        sys.exit(1)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def get_stats(report):
    return report["summary"]["wall_time_s"]


def overhead_percent(t_native, t_vm):
    return (t_vm - t_native) / t_native * 100


def verdict(overhead):
    if overhead < 0:
        return "VM is faster (unusual, check test conditions)"
    elif overhead < 3:
        return "minimal overhead — VM barely slows things down"
    elif overhead < 10:
        return "low overhead — VM performs well"
    elif overhead < 25:
        return "moderate overhead — typical for virtualization"
    elif overhead < 50:
        return "significant overhead — VM noticeably slower"
    else:
        return "high overhead — possible VM misconfiguration"


def print_separator(char="=", width=55):
    print(char * width)


def main():
    if len(sys.argv) != 3:
        print("Usage:   python3 compare.py <native.json> <vm.json>")
        print("Example: python3 compare.py results/native.report.json results/vm.report.json")
        sys.exit(1)

    native_path = sys.argv[1]
    vm_path = sys.argv[2]

    native = load_report(native_path)
    vm     = load_report(vm_path)

    native_stats = get_stats(native)
    vm_stats     = get_stats(vm)

    t_native = native_stats["mean"]
    t_vm     = vm_stats["mean"]
    overhead = overhead_percent(t_native, t_vm)

    print_separator()
    print("  COMPARISON: Native vs VM")
    print_separator()

    print(f"\n  Command (native): {' '.join(native['command'])}")
    print(f"  Command (vm):     {' '.join(vm['command'])}")

    print(f"\n  {'Metric':<25} {'Native':>12} {'VM':>12}")
    print(f"  {'-'*25} {'-'*12} {'-'*12}")
    print(f"  {'Mean time (s)':<25} {t_native:>12.6f} {t_vm:>12.6f}")
    print(f"  {'Min time (s)':<25} {native_stats['min']:>12.6f} {vm_stats['min']:>12.6f}")
    print(f"  {'Max time (s)':<25} {native_stats['max']:>12.6f} {vm_stats['max']:>12.6f}")
    print(f"  {'Std deviation (s)':<25} {native_stats['stdev']:>12.6f} {vm_stats['stdev']:>12.6f}")
    print(f"  {'Repeats':<25} {native_stats['count']:>12} {vm_stats['count']:>12}")

    print()
    print_separator("-")
    print(f"\n  Overhead = ({t_vm:.6f} - {t_native:.6f}) / {t_native:.6f} × 100%")
    print(f"  Overhead = {overhead:+.2f}%")
    print(f"\n  Verdict: {verdict(overhead)}")
    print()
    print_separator()


if __name__ == "__main__":
    main()
