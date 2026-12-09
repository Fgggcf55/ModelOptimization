"""Test harness for ForgeBridge 0.10.0.

Every stage call goes through the shipped runtime as a subprocess, exactly like
the GUI worker does, so the tested surface is the real shipped code path.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The repo root is this file's parent, so a clone runs anywhere.  FB_ROOT overrides
# it when the checkout sits beside the shipped runtime instead of inside it, and
# FB_PY points at a different interpreter (a venv with OCP, or the shipped one).
APP = Path(os.environ.get("FB_ROOT") or HERE.parent).resolve()
PY = Path(os.environ.get("FB_PY") or (APP / "runtime" / "python.exe"))
FIX = HERE / "fixtures"
RUNS = HERE / "runs"
RESULTS = HERE / "results"
# Reference exports and their face bindings.  FB_ORACLE, then the copy committed in
# tests/_oracle, then the old capture directory on D:.
ORACLE = Path(os.environ.get("FB_ORACLE") or (HERE / "_oracle"))


def oracle(name):
    """Path of a reference export / owner binding, wherever this machine keeps it."""
    for base in (ORACLE, Path("D:/moi_capture/_oracle"), Path("tests/_scratch/_out")):
        path = base / name
        if path.exists():
            return path
    return ORACLE / name


PREFIX = "FORGEBRIDGE:"


class StageError(RuntimeError):
    def __init__(self, message, *, events, stdout, stderr, seconds, returncode):
        super().__init__(message)
        self.events = events
        self.stdout = stdout
        self.stderr = stderr
        self.seconds = seconds
        self.returncode = returncode


def _peak_memory_sampler(pid, out):
    """Poll the child's peak working set through psapi until it exits."""
    import ctypes
    from ctypes import wintypes

    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    psapi = ctypes.WinDLL("psapi")
    kernel32 = ctypes.WinDLL("kernel32")
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return
    try:
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        while True:
            if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters),
                                          ctypes.sizeof(counters)):
                out.append(counters.PeakWorkingSetSize)
            time.sleep(0.05)
    finally:
        kernel32.CloseHandle(handle)


def run_py(args, *, cwd=None, timeout=1800, home=None, env_extra=None):
    """Run the shipped interpreter. Returns dict with events/stdout/stderr."""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if home is not None:
        env["FORGEBRIDGE_CAD_HOME"] = str(home)
    if env_extra:
        env.update({k: str(v) for k, v in env_extra.items()})
    started = time.perf_counter()
    proc = subprocess.Popen(
        [str(PY), *[str(a) for a in args]],
        cwd=str(cwd or APP),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    samples = []
    sampler = threading.Thread(target=_peak_memory_sampler, args=(proc.pid, samples),
                               daemon=True)
    sampler.start()
    try:
        raw_out, raw_err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        raw_out, raw_err = proc.communicate()
    sampler.join(timeout=2)
    seconds = time.perf_counter() - started
    stdout = raw_out.decode("utf-8", "replace")
    stderr = raw_err.decode("utf-8", "replace")
    events = []
    for line in stdout.splitlines():
        if line.startswith(PREFIX):
            try:
                events.append(json.loads(line[len(PREFIX):]))
            except json.JSONDecodeError:
                events.append({"event": "unparsable", "raw": line})
    return {
        "returncode": proc.returncode,
        "events": events,
        "stdout": stdout,
        "stderr": stderr,
        "seconds": seconds,
        "peak_mb": round(max(samples) / 1048576, 1) if samples else None,
    }


def stage(*args, request=None, request_path=None, home=None, timeout=1800, cwd=None,
          expect_ok=True):
    """Run `python -m forgebridge.staged <args> [--request req]`.

    request: dict written as JSON (path defaults to <cwd>/request.json).
    Returns done.result, or {"ok","error","result",...} when expect_ok=False.
    """
    argv = ["-m", "forgebridge.staged", *[str(a) for a in args]]
    if request is not None:
        path = Path(request_path) if request_path else (HERE / "request.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8")
        argv += ["--request", str(path)]
    out = run_py(argv, home=home, timeout=timeout, cwd=cwd)
    done = next((e for e in out["events"] if e.get("event") == "done"), None)
    error = next((e for e in out["events"] if e.get("event") == "error"), None)
    detail = {k: out[k] for k in ("events", "stdout", "stderr", "seconds", "returncode")}
    if expect_ok:
        if error is not None:
            raise StageError(error.get("message", "error event"), **detail)
        if done is None:
            raise StageError(f"no done event (exit {out['returncode']})", **detail)
        return done["result"]
    return {
        "ok": error is None and done is not None,
        "error": error.get("message") if error else None,
        "result": done["result"] if done else None,
        **detail,
    }


def fresh_run(name):
    """A clean run directory: <runs>/<name>/ with isolated CAD home."""
    path = RUNS / name
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    home = path / "cadhome"
    home.mkdir()
    return path, home


def fixture(name):
    return FIX / name


class Suite:
    """Collects pass/fail checks and writes results/<id>.json."""

    def __init__(self, suite_id, title):
        self.id = suite_id
        self.title = title
        self.checks = []
        self.data = {}
        self.findings = []
        self.started = time.time()

    def finding(self, severity, title, detail=""):
        """Record a defect or a behaviour worth reporting (P1 worst .. P4 note)."""
        self.findings.append({"severity": severity, "title": title, "detail": str(detail)[:4000]})
        print(f"  [FINDING {severity}] {title}")

    def check(self, name, ok, detail=""):
        ok = bool(ok)
        self.checks.append({"check": name, "ok": ok, "detail": str(detail)[:2000]})
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] {name}" + (f"  -- {detail}" if detail and not ok else ""))
        return ok

    def eq(self, name, got, want):
        return self.check(name, got == want, f"got={got!r} want={want!r}")

    def near(self, name, got, want, tol):
        try:
            ok = abs(float(got) - float(want)) <= tol
        except (TypeError, ValueError):
            ok = False
        return self.check(name, ok, f"got={got!r} want={want!r} +-{tol}")

    def note(self, key, value):
        self.data[key] = value

    def finish(self):
        RESULTS.mkdir(parents=True, exist_ok=True)
        failed = [c for c in self.checks if not c["ok"]]
        payload = {
            "suite": self.id,
            "title": self.title,
            "checks": self.checks,
            "data": self.data,
            "findings": self.findings,
            "passed": len(self.checks) - len(failed),
            "failed": len(failed),
            "seconds": round(time.time() - self.started, 2),
        }
        (RESULTS / f"{self.id}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if self.findings:
            existing = []
            path = RESULTS / "findings.json"
            if path.is_file():
                existing = json.loads(path.read_text("utf-8"))
            # One group per suite: a re-run replaces that suite, it does not stack.
            existing = [group for group in existing if group.get("suite") != self.id]
            existing.append({"suite": self.id, "findings": self.findings})
            path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            f"\n{self.id} {self.title}: {payload['passed']} passed, "
            f"{payload['failed']} failed ({payload['seconds']}s)"
        )
        return 1 if failed else 0


def tree_summary(result):
    return [
        {
            "id": r["id"],
            "parent": r["parent"],
            "name": r["name"],
            "definition": r["definition"],
            "cad_faces": r["cad_faces"],
            "span": r.get("reference_span"),
            "color": (r.get("color") or None) and [round(c, 3) for c in r["color"]],
        }
        for r in result["tree"]
    ]


def main_guard(fn):
    try:
        sys.exit(fn())
    except StageError as exc:
        print(f"STAGE ERROR: {exc}")
        print(exc.stderr[-3000:])
        sys.exit(2)
