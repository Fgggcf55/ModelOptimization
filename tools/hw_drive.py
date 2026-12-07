"""Run one MoI export with the hardware-breakpoint agent, configured from the command line.

`moi_drive.py` loads a fixed agent file; this writes a one-run agent that carries the
configuration as a JS prelude and then delegates to the same driver, so the ini
backup/restore, dialog handling, reference check and `--restore` guarantee are all the
ones already proven here.

    D:\\工具\\frida-env\\Scripts\\python.exe tools/hw_drive.py ^
        --exec ucrtbase.dll:0x1bda0:stdio_entry,ucrtbase.dll:0x1c310:w_1C310 ^
        --start-at 3 --dst tests/_scratch/_out/hull4_d3.obj ^
        --out tests/_scratch/_out/frida_hull4_d3.jsonl

Each `--exec` item is `module:rva:tag`; `--watch-write` items are `module:rva[:len]:tag`.
RVAs are resolved against the loaded module base by the agent, so an ASLR reboot is not
a problem.  Tags are what the trap log calls the slot.
"""
import argparse
import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

AGENT = REPO / "tools" / "hooks" / "hw_dr.js"
GENERATED = REPO / "tools" / "hooks" / "_hw_run.js"


def split_point(spec, with_length):
    parts = spec.split(":")
    if len(parts) < 3:
        raise SystemExit("bad point %r: want module:rva:tag" % spec)
    module, rva = parts[0], int(parts[1], 0)
    tag = parts[2]
    point = {"module": module, "rva": rva, "tag": tag}
    if with_length and len(parts) > 3:
        point["len"] = int(parts[3], 0)
    return point


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", default="D:/moi_capture/_oracle/hull4.stp")
    ap.add_argument("--dst", required=True)
    ap.add_argument("--angle", default="12")
    ap.add_argument("--out", required=True)
    ap.add_argument("--reference", default="D:/moi_capture/_oracle/hull4_moi.obj")
    ap.add_argument("--exec", default="", help="comma separated module:rva:tag")
    ap.add_argument("--write", default="", help="comma separated module:rva[:len]:tag")
    ap.add_argument("--start-at", type=int, default=3)
    ap.add_argument("--stop-after", type=int, default=0)
    ap.add_argument("--stack-words", type=int, default=18)
    ap.add_argument("--max-traps", type=int, default=400)
    ns = ap.parse_args()

    config = {
        "mode": "dr",
        "exec": [split_point(s, False) for s in ns.exec.split(",") if s.strip()],
        "write": [split_point(s, True) for s in ns.write.split(",") if s.strip()],
        "start_at": ns.start_at,
        "stop_after": ns.stop_after,
        "stack_words": ns.stack_words,
        "max_traps": ns.max_traps,
    }
    if not config["exec"] and not config["write"]:
        raise SystemExit("nothing to arm: pass --exec and/or --write")

    prelude = "const __HW_CONFIG__ = %s;\n" % json.dumps(config)
    GENERATED.write_text(prelude + AGENT.read_text(encoding="utf-8"), encoding="utf-8")

    import moi_drive
    sys.argv = [
        "moi_drive.py",
        "--src", ns.src, "--dst", ns.dst, "--angle", str(ns.angle),
        "--hook", "hooks/_hw_run.js", "--out", ns.out,
        "--reference", ns.reference,
    ]
    return moi_drive.main()


if __name__ == "__main__":
    sys.exit(main())
