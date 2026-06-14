#!/usr/bin/env python3
"""gui.py — Tkinter GUI for vm_benchmark (three tabs: Run, Compare, SSH Pipeline)"""

import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

SCRIPT_DIR = Path(__file__).parent


def _load_report(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _overhead_percent(t_native: float, t_vm: float) -> float:
    return (t_vm - t_native) / t_native * 100


def _verdict(overhead: float) -> str:
    if overhead < 0:
        return "VM is faster (check test conditions)"
    elif overhead < 3:
        return "Minimal overhead (< 3%)"
    elif overhead < 10:
        return "Low overhead (3–10%)"
    elif overhead < 25:
        return "Moderate overhead (10–25%)"
    elif overhead < 50:
        return "Significant overhead (25–50%)"
    else:
        return "High overhead (> 50%)"


# ── Run tab ────────────────────────────────────────────────────────────────

class RunTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=10)
        self._proc = None
        self._queue: queue.Queue = queue.Queue()
        self._build()

    def _build(self):
        settings = ttk.LabelFrame(self, text="Settings", padding=8)
        settings.pack(fill=tk.X, pady=(0, 8))

        field_defs = [
            ("Label",       "native"),
            ("Repeats",     "10"),
            ("Timeout (s)", ""),
            ("Workload",    "python3 cpu_workload.py"),
        ]
        self._fields: dict[str, ttk.Entry] = {}
        for i, (name, default) in enumerate(field_defs):
            ttk.Label(settings, text=f"{name}:").grid(row=i, column=0, sticky=tk.W, pady=2, padx=(0, 6))
            e = ttk.Entry(settings, width=40)
            e.insert(0, default)
            e.grid(row=i, column=1, sticky=tk.EW, pady=2)
            self._fields[name] = e

        ttk.Label(settings, text="Output dir:").grid(row=len(field_defs), column=0, sticky=tk.W, pady=2, padx=(0, 6))
        dir_row = ttk.Frame(settings)
        dir_row.grid(row=len(field_defs), column=1, sticky=tk.EW, pady=2)
        self._outdir = ttk.Entry(dir_row, width=33)
        self._outdir.insert(0, str(SCRIPT_DIR / "results"))
        self._outdir.pack(side=tk.LEFT)
        ttk.Button(dir_row, text="…", width=3, command=self._browse_dir).pack(side=tk.LEFT, padx=(4, 0))
        settings.columnconfigure(1, weight=1)

        btn_row = ttk.Frame(self)
        btn_row.pack(fill=tk.X, pady=(0, 8))
        self._run_btn = ttk.Button(btn_row, text="Run", command=self._run)
        self._run_btn.pack(side=tk.LEFT, padx=(0, 4))
        self._stop_btn = ttk.Button(btn_row, text="Stop", command=self._stop, state=tk.DISABLED)
        self._stop_btn.pack(side=tk.LEFT)

        out = ttk.LabelFrame(self, text="Output", padding=4)
        out.pack(fill=tk.BOTH, expand=True)
        self._text = tk.Text(
            out, wrap=tk.WORD, font=("Courier", 11),
            state=tk.DISABLED, bg="#1e1e1e", fg="#d4d4d4",
        )
        sb = ttk.Scrollbar(out, command=self._text.yview)
        self._text.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self._text.pack(fill=tk.BOTH, expand=True)

    def _browse_dir(self):
        d = filedialog.askdirectory(initialdir=self._outdir.get())
        if d:
            self._outdir.delete(0, tk.END)
            self._outdir.insert(0, d)

    def _run(self):
        self._clear()
        label    = self._fields["Label"].get().strip() or "bench"
        repeats  = self._fields["Repeats"].get().strip() or "10"
        timeout  = self._fields["Timeout (s)"].get().strip()
        workload = self._fields["Workload"].get().strip() or "python3 cpu_workload.py"
        outdir   = self._outdir.get().strip() or "results"

        cmd = [sys.executable, str(SCRIPT_DIR / "bench.py"),
               "--repeats", repeats, "--label", label, "--output-dir", outdir]
        if timeout:
            cmd += ["--timeout", timeout]
        cmd += ["--"] + workload.split()
        self._launch(cmd)

    def _stop(self):
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()

    def _launch(self, cmd: list):
        self._run_btn.configure(state=tk.DISABLED)
        self._stop_btn.configure(state=tk.NORMAL)
        env = {**os.environ, "PYTHONUNBUFFERED": "1"}
        self._proc = subprocess.Popen(
            [str(c) for c in cmd],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, cwd=str(SCRIPT_DIR), env=env,
        )
        threading.Thread(target=self._reader, daemon=True).start()
        self._poll()

    def _reader(self):
        for line in self._proc.stdout:
            self._queue.put(line)
        self._proc.wait()
        self._queue.put(None)

    def _poll(self):
        try:
            while True:
                line = self._queue.get_nowait()
                if line is None:
                    self._run_btn.configure(state=tk.NORMAL)
                    self._stop_btn.configure(state=tk.DISABLED)
                    return
                self._append(line)
        except queue.Empty:
            pass
        self.after(50, self._poll)

    def _append(self, text: str):
        self._text.configure(state=tk.NORMAL)
        self._text.insert(tk.END, text)
        self._text.see(tk.END)
        self._text.configure(state=tk.DISABLED)

    def _clear(self):
        self._text.configure(state=tk.NORMAL)
        self._text.delete("1.0", tk.END)
        self._text.configure(state=tk.DISABLED)


# ── Compare tab ────────────────────────────────────────────────────────────

class CompareTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=10)
        self._build()

    def _build(self):
        files = ttk.LabelFrame(self, text="Report Files", padding=8)
        files.pack(fill=tk.X, pady=(0, 8))

        self._native_entry = ttk.Entry(files, width=44)
        self._vm_entry     = ttk.Entry(files, width=44)
        for i, (label, entry) in enumerate([("Native report:", self._native_entry), ("VM report:", self._vm_entry)]):
            ttk.Label(files, text=label).grid(row=i, column=0, sticky=tk.W, pady=2, padx=(0, 6))
            row_frame = ttk.Frame(files)
            row_frame.grid(row=i, column=1, sticky=tk.EW, pady=2)
            entry.pack(in_=row_frame, side=tk.LEFT)
            ttk.Button(row_frame, text="…", width=3,
                       command=lambda e=entry: self._browse(e)).pack(side=tk.LEFT, padx=(4, 0))
        files.columnconfigure(1, weight=1)

        for entry, name in [(self._native_entry, "native"), (self._vm_entry, "vm")]:
            p = SCRIPT_DIR / "results" / f"{name}.report.json"
            if p.exists():
                entry.insert(0, str(p))

        ttk.Button(self, text="Compare", command=self._compare).pack(pady=(0, 8))

        results = ttk.LabelFrame(self, text="Results", padding=8)
        results.pack(fill=tk.BOTH, expand=True)

        self._tree = ttk.Treeview(results, columns=("metric", "native", "vm"), show="headings", height=5)
        for col, text, anchor, width in [
            ("metric", "Metric",          tk.W, 190),
            ("native", "Native",          tk.E, 130),
            ("vm",     "VM",              tk.E, 130),
        ]:
            self._tree.heading(col, text=text)
            self._tree.column(col, width=width, anchor=anchor)
        self._tree.pack(fill=tk.X, pady=(0, 8))

        oh_row = ttk.Frame(results)
        oh_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(oh_row, text="Overhead:").pack(side=tk.LEFT)
        self._oh_label = ttk.Label(oh_row, text="—", font=("TkDefaultFont", 15, "bold"))
        self._oh_label.pack(side=tk.LEFT, padx=8)
        self._verdict_label = ttk.Label(oh_row, text="", foreground="#555555")
        self._verdict_label.pack(side=tk.LEFT)

        self._canvas = tk.Canvas(results, height=90, bg="white", highlightthickness=0)
        self._canvas.pack(fill=tk.X)

    def _browse(self, entry: ttk.Entry):
        p = filedialog.askopenfilename(filetypes=[("JSON files", "*.json")])
        if p:
            entry.delete(0, tk.END)
            entry.insert(0, p)

    def _compare(self):
        np_ = self._native_entry.get().strip()
        vp_ = self._vm_entry.get().strip()
        if not np_ or not vp_:
            messagebox.showerror("Missing files", "Select both report files first.")
            return
        try:
            native_r = _load_report(np_)
            vm_r     = _load_report(vp_)
        except Exception as exc:
            messagebox.showerror("Load error", str(exc))
            return

        ns = native_r["summary"]["wall_time_s"]
        vs = vm_r["summary"]["wall_time_s"]
        t_n, t_v = ns["mean"], vs["mean"]
        oh = _overhead_percent(t_n, t_v)

        for row in self._tree.get_children():
            self._tree.delete(row)
        for metric, nv, vv in [
            ("Mean time (s)",     f"{t_n:.6f}",         f"{t_v:.6f}"),
            ("Min time (s)",      f"{ns['min']:.6f}",   f"{vs['min']:.6f}"),
            ("Max time (s)",      f"{ns['max']:.6f}",   f"{vs['max']:.6f}"),
            ("Std deviation (s)", f"{ns['stdev']:.6f}", f"{vs['stdev']:.6f}"),
            ("Repeats",           str(ns["count"]),      str(vs["count"])),
        ]:
            self._tree.insert("", tk.END, values=(metric, nv, vv))

        color = "#c0392b" if oh > 10 else "#e67e22" if oh > 3 else "#27ae60"
        self._oh_label.configure(text=f"{oh:+.2f}%", foreground=color)
        self._verdict_label.configure(text=_verdict(oh))
        self._draw_bars(t_n, t_v)

    def _draw_bars(self, t_native: float, t_vm: float):
        self._canvas.delete("all")
        self._canvas.update_idletasks()
        w        = self._canvas.winfo_width() or 500
        pad_l    = 90
        pad_r    = 80
        bar_h    = 26
        gap      = 14
        bar_area = w - pad_l - pad_r
        max_v    = max(t_native, t_vm)

        for i, (val, color, label) in enumerate([
            (t_native, "#4a90d9", "Native"),
            (t_vm,     "#e07040", "VM"),
        ]):
            y  = 10 + i * (bar_h + gap)
            bw = int(bar_area * val / max_v)
            self._canvas.create_text(pad_l - 6, y + bar_h // 2, text=label, anchor=tk.E, font=("TkDefaultFont", 10))
            self._canvas.create_rectangle(pad_l, y, pad_l + bw, y + bar_h, fill=color, outline="")
            self._canvas.create_text(pad_l + bw + 6, y + bar_h // 2,
                                     text=f"{val:.4f}s", anchor=tk.W, font=("TkDefaultFont", 10))


# ── SSH Pipeline tab ───────────────────────────────────────────────────────

class SSHPipelineTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=10)
        self._proc = None
        self._queue: queue.Queue = queue.Queue()
        self._build()

    def _build(self):
        settings = ttk.LabelFrame(self, text="SSH Settings", padding=8)
        settings.pack(fill=tk.X, pady=(0, 8))

        field_defs = [
            ("VM Host", "localhost"),
            ("VM Port", "2222"),
            ("VM User", "vboxuser"),
            ("Repeats", "10"),
        ]
        self._fields: dict[str, ttk.Entry] = {}
        for i, (name, default) in enumerate(field_defs):
            ttk.Label(settings, text=f"{name}:").grid(row=i, column=0, sticky=tk.W, pady=2, padx=(0, 6))
            e = ttk.Entry(settings, width=20)
            e.insert(0, default)
            e.grid(row=i, column=1, sticky=tk.W, pady=2)
            self._fields[name] = e

        btn_row = ttk.Frame(self)
        btn_row.pack(fill=tk.X, pady=(0, 8))
        self._run_btn = ttk.Button(btn_row, text="Run Pipeline", command=self._run)
        self._run_btn.pack(side=tk.LEFT, padx=(0, 4))
        self._stop_btn = ttk.Button(btn_row, text="Stop", command=self._stop, state=tk.DISABLED)
        self._stop_btn.pack(side=tk.LEFT)

        out = ttk.LabelFrame(self, text="Output", padding=4)
        out.pack(fill=tk.BOTH, expand=True)
        self._text = tk.Text(
            out, wrap=tk.WORD, font=("Courier", 11),
            state=tk.DISABLED, bg="#1e1e1e", fg="#d4d4d4",
        )
        sb = ttk.Scrollbar(out, command=self._text.yview)
        self._text.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self._text.pack(fill=tk.BOTH, expand=True)

    def _run(self):
        self._clear()
        cmd = [
            sys.executable, str(SCRIPT_DIR / "run_all.py"),
            "--vm-host", self._fields["VM Host"].get().strip(),
            "--vm-port", self._fields["VM Port"].get().strip(),
            "--vm-user", self._fields["VM User"].get().strip(),
            "--repeats", self._fields["Repeats"].get().strip(),
        ]
        self._run_btn.configure(state=tk.DISABLED)
        self._stop_btn.configure(state=tk.NORMAL)
        env = {**os.environ, "PYTHONUNBUFFERED": "1"}
        self._proc = subprocess.Popen(
            [str(c) for c in cmd],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, cwd=str(SCRIPT_DIR), env=env,
        )
        threading.Thread(target=self._reader, daemon=True).start()
        self._poll()

    def _stop(self):
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()

    def _reader(self):
        for line in self._proc.stdout:
            self._queue.put(line)
        self._proc.wait()
        self._queue.put(None)

    def _poll(self):
        try:
            while True:
                line = self._queue.get_nowait()
                if line is None:
                    self._run_btn.configure(state=tk.NORMAL)
                    self._stop_btn.configure(state=tk.DISABLED)
                    return
                self._append(line)
        except queue.Empty:
            pass
        self.after(50, self._poll)

    def _append(self, text: str):
        self._text.configure(state=tk.NORMAL)
        self._text.insert(tk.END, text)
        self._text.see(tk.END)
        self._text.configure(state=tk.DISABLED)

    def _clear(self):
        self._text.configure(state=tk.NORMAL)
        self._text.delete("1.0", tk.END)
        self._text.configure(state=tk.DISABLED)


# ── App ────────────────────────────────────────────────────────────────────

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("VM Benchmark")
        self.geometry("720x580")
        self.minsize(600, 480)
        nb = ttk.Notebook(self)
        nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        nb.add(RunTab(nb),         text="  Run  ")
        nb.add(CompareTab(nb),     text="  Compare  ")
        nb.add(SSHPipelineTab(nb), text="  SSH Pipeline  ")


if __name__ == "__main__":
    App().mainloop()
