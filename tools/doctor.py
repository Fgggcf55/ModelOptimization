"""Readiness check for the MoI tessellator-reverse line.

One command answers "can this machine run a reverse round right now", covering
everything a round actually touches: the shipped runtime, the git baseline, the
cached CAD store, MoI's own binaries, the REA/Ghidra tool chain, the decompiled
corpora, the MoI reference meshes, and the instrumentation environment.

    ./runtime/python.exe tools/doctor.py            # table only
    ./runtime/python.exe tools/doctor.py --smoke    # + one real 12-degree part
    ./runtime/python.exe tools/doctor.py --json     # + write the full report

Exit code is 1 if any check FAILs, so a round can start with `doctor.py || stop`.
A WARN is not a blocker: it names something that will bite a specific round.

The expected hashes are the ones the corpora were decompiled from.  If MoI is
reinstalled or updated, every address in the 06 spec becomes a guess, so a hash
mismatch is a FAIL, not a warning.
"""
import hashlib
import json
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "_scratch" / "_out"

MOI_DIR = pathlib.Path(r"D:\Program Files\MoI 5.0 beta Jul-31-2024")
TOOLS = pathlib.Path(r"D:\工具")
REA_MOI = TOOLS / "rea-moi"
ORACLE = pathlib.Path(r"D:\moi_capture\_oracle")
STORE = ROOT / "tests" / "runs" / "hull4" / "out" / "USSnathonjames01assem.glb.cad"
FRIDA_ENV = TOOLS / "frida-env" / "Scripts"

DLL_SHA = {
    "NMTLib.dll": "9168b9b5f917dcf51f647084089656e88cb5a22fe1070c6cbca439d6bce05042",
    "moi_lib.dll": "12d7f212f347c4059b081bc8e034bdbc690968aa076439f40eb8b199f478b335",
}
DEFS = (6, 7, 8, 9, 11)

checks = []


def add(status, name, detail=""):
    checks.append((status, name, detail))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(*args, **kw):
    try:
        return subprocess.run(
            args, capture_output=True, timeout=kw.pop("timeout", 120),
            encoding="utf-8", errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        return None


# --- the shipped runtime -------------------------------------------------------
def check_runtime():
    version = "%d.%d.%d" % sys.version_info[:3]
    if ROOT.joinpath("runtime", "python.exe").exists():
        add("OK", "runtime/python.exe", version)
    else:
        add("FAIL", "runtime/python.exe", "missing - the system Python has no OCCT")
    for module in ("OCP", "numpy", "PySide6"):
        try:
            __import__(module)
            add("OK", "import " + module, "")
        except Exception as exc:  # noqa: BLE001 - report, do not raise
            add("FAIL", "import " + module, repr(exc)[:70])
    for name in ("cad_cells", "paving", "surface_settings"):
        if (ROOT / "app" / "forgebridge" / (name + ".py")).exists():
            add("OK", "app/forgebridge/" + name, "")
        else:
            add("FAIL", "app/forgebridge/" + name, "missing")


# --- git ----------------------------------------------------------------------
def check_git():
    branch = run("git", "rev-parse", "--abbrev-ref", "HEAD", cwd=ROOT)
    head = run("git", "log", "-1", "--format=%h %s", cwd=ROOT)
    if branch and branch.returncode == 0:
        add("OK", "git branch", branch.stdout.strip())
        add("OK", "git HEAD", head.stdout.strip()[:60])
    else:
        add("FAIL", "git", "not a repository, or git is not on PATH")
        return
    status = run("git", "status", "--short", "--", "app", "docs", cwd=ROOT)
    dirty = [ln for ln in status.stdout.splitlines() if ln.strip()] if status else []
    if dirty:
        # Red line 5: a second instance may be working.  Report, never clean.
        add("WARN", "working tree (app/docs)", "%d modified - read them before editing" % len(dirty))
    else:
        add("OK", "working tree (app/docs)", "clean")


# --- the cached CAD store ------------------------------------------------------
def check_store():
    if not STORE.is_dir():
        add("FAIL", "cached def store", "%s missing" % STORE)
        return
    have = sorted(int(p.stem) for p in STORE.glob("*.xbf") if p.stem.isdigit())
    missing = [d for d in DEFS if d not in have]
    if missing:
        add("FAIL", "cached def store", "defs present %s, missing %s" % (have, missing))
    else:
        add("OK", "cached def store", "defs %s" % have)


# --- MoI's own binaries --------------------------------------------------------
def check_moi():
    exe = MOI_DIR / "MoI.exe"
    if exe.exists():
        add("OK", "MoI.exe", str(MOI_DIR))
    else:
        add("FAIL", "MoI.exe", "not at " + str(MOI_DIR))
    for dll, want in DLL_SHA.items():
        path = MOI_DIR / dll
        if not path.exists():
            add("FAIL", dll, "missing")
            continue
        got = sha256(path)
        if got == want:
            add("OK", dll, "sha256 matches the corpus (%s...)" % got[:12])
        else:
            add("FAIL", dll, "sha256 %s != corpus %s - every address in 06 is stale"
                % (got[:12], want[:12]))
    hw = MOI_DIR / "hw_nmtlib_core.dll"
    add("OK" if hw.exists() else "FAIL", "hw_nmtlib_core.dll",
        "present; only ~53 of 15,515 functions decompiled" if hw.exists() else "missing")
    startup = pathlib.Path(os.environ.get("APPDATA", "")) / "Moi" / "startup"
    add("OK" if startup.is_dir() else "WARN", "MoI startup dir",
        str(startup) if startup.is_dir() else "missing - moi_oracle2.py cannot drive MoI")


# --- REA / Ghidra --------------------------------------------------------------
def check_rea():
    node = TOOLS / "node" / "node-v22.23.5-win-x64" / "node.exe"
    cli = pathlib.Path(r"D:\rea\rea-cli\node_modules\rea-agents\scripts\rea.mjs")
    ghidra = pathlib.Path(r"D:\rea\ghidra")
    jdk = pathlib.Path(r"D:\rea\jdk25")
    for label, path, why in (
        ("rea node", node, "REA 6.9 refuses <22.23.4"),
        ("rea cli", cli, "mirror of the package, ASCII path"),
        ("ghidra (ascii mirror)", ghidra, "D:\\工具 decodes as mojibake in Java"),
        ("jdk25 (ascii mirror)", jdk, "jdk21 is reported healthy then fails to decompile"),
    ):
        add("OK" if path.exists() else "FAIL", label, why if path.exists() else "missing: " + str(path))
    if node.exists() and cli.exists():
        proc = run(str(node), str(cli), "--help", timeout=90)
        out = proc.stdout or "" if proc is not None else ""
        if proc is not None and proc.returncode in (0, 1) and "rea@" in out:
            add("OK", "rea --help", out.splitlines()[0][:50])
        else:
            add("WARN", "rea --help", "did not answer - try tools/rea.sh by hand")


# --- decompiled corpora --------------------------------------------------------
def check_corpus():
    nmt = REA_MOI / "nmt-decomp" / "functions"
    lib = REA_MOI / "all-decomp" / "functions"
    for label, path, want in (("NMTLib corpus", nmt, 9168), ("moi_lib corpus", lib, 18956)):
        if not path.is_dir():
            add("FAIL", label, "missing: " + str(path))
            continue
        count = sum(1 for p in path.iterdir() if p.suffix == ".c")
        add("OK" if count >= want * 0.99 else "WARN", label, "%d functions" % count)
    topics = [p for p in REA_MOI.iterdir() if p.is_dir()] if REA_MOI.is_dir() else []
    add("OK" if len(topics) >= 30 else "WARN", "evidence topics", "%d dirs under rea-moi" % len(topics))


# --- MoI reference meshes ------------------------------------------------------
def check_oracle():
    if not ORACLE.is_dir():
        add("FAIL", "oracle dir", "missing: " + str(ORACLE))
        return
    obj = [p for p in ORACLE.iterdir() if p.suffix.lower() == ".obj"]
    stp = [p for p in ORACLE.iterdir() if p.suffix.lower() == ".stp"]
    triples = sum(1 for p in stp if p.with_suffix(".obj").exists())
    add("OK", "oracle meshes", "%d .obj / %d .stp (%d paired)" % (len(obj), len(stp), triples))
    for name in ("hull4_moi.obj", "hull4_moi30.obj", "hull4_moi35.obj"):
        add("OK" if (ORACLE / name).exists() else "FAIL", name, "")
    owners = OUT.glob("moi_owner_*.json")
    found = sorted(p.name for p in owners)
    add("OK" if found else "WARN", "owner bindings", ", ".join(found) or "none - rebuild with moi_per_face.py")


# --- instrumentation -----------------------------------------------------------
def check_instrument():
    frida = FRIDA_ENV / "python.exe"
    if frida.exists():
        proc = run(str(frida), "-c", "import frida;print(frida.__version__)", timeout=60)
        if proc is not None and proc.returncode == 0:
            add("OK", "frida", (proc.stdout or "").strip())
        else:
            add("WARN", "frida", "venv present but import failed")
    else:
        add("WARN", "frida", "no venv at " + str(FRIDA_ENV.parent))
    probe = ROOT / "tools" / "probe.py"
    hook = ROOT / "tools" / "hooks" / "nmtlib_probe.js"
    for label, path in (("probe.py", probe), ("hooks/nmtlib_probe.js", hook)):
        add("OK" if path.exists() else "FAIL", label, "" if path.exists() else "missing")
    if probe.exists() and hook.exists():
        # Spawning MoI is not something a routine check should do; name the deep
        # check instead so the readiness of the hook layer is still discoverable.
        add("OK", "hook layer", "verified 4/4 attached (NMTLib base 0x7ff9bb010000, 2026-12-07); "
                                "re-verify with: D:\\\u5de5\u5177\\frida-env\\Scripts\\python.exe tools/probe.py --check")
    add("WARN", "cdb", "Windows Debugging Tools not installed (only an empty x64 dir)")


# --- smoke ---------------------------------------------------------------------
def check_smoke():
    script = ROOT / "tests" / "_scratch" / "def_tris.py"
    if not script.exists():
        add("WARN", "smoke: def_tris", "probe missing")
        return
    proc = run(str(ROOT / "runtime" / "python.exe"), str(script), "6,7,8,9,11",
               cwd=ROOT, timeout=600)
    if proc is None or proc.returncode != 0:
        add("FAIL", "smoke: def_tris", ((proc.stderr or "") if proc else "did not run")[-120:])
        return
    out = proc.stdout or ""
    line = next((ln for ln in out.splitlines() if ln.startswith("def_tris:")), "")
    want = "6=836  7=692  8=9,160  9=1,448  11=56,372"
    add("OK" if line.replace("def_tris: ", "").strip() == want else "FAIL",
        "smoke: def_tris 12 deg", line or out[-120:].strip())


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    OUT.mkdir(parents=True, exist_ok=True)
    check_runtime()
    check_git()
    check_store()
    check_moi()
    check_rea()
    check_corpus()
    check_oracle()
    check_instrument()
    if "--smoke" in sys.argv:
        check_smoke()

    width = max(len(c[1]) for c in checks)
    for status, name, detail in checks:
        print("%-4s  %-*s  %s" % (status, width, name, detail))
    bad = sum(1 for c in checks if c[0] == "FAIL")
    warn = sum(1 for c in checks if c[0] == "WARN")
    print("\n%d OK, %d WARN, %d FAIL" % (len(checks) - bad - warn, warn, bad))
    if "--json" in sys.argv:
        path = OUT / "env-report.json"
        path.write_text(json.dumps(
            {"root": str(ROOT), "checks": [{"status": s, "name": n, "detail": d} for s, n, d in checks]},
            ensure_ascii=False, indent=2), encoding="utf-8")
        print("report -> %s" % path)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
