"""One-command benchmark: convert each part and score its planar partition.

Every change to the partitioning code has to be judged on more than one part.
Scoring only the honeycomb plate hides regressions elsewhere, and three parts
are enough to catch both directions: a regular opening array (05), a staggered
array (221) and a mostly solid panel (04).

    python tests/_scratch/bench.py

Prints one line per part with the ring score from ``ring_match_auto.py``.  The
first column is what has to go up; the panel's face count is printed next to it
because a partition that "matches" by exploding into thousands of faces is not a
match.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PYTHON = ROOT / "runtime" / "python.exe"

PARTS = [
    ("05 蜂窝板（规则阵列）", "D:/moi_capture/plate.stp",
     "C:/Users/12345/Documents/MoI批量导出/_current/05_前插模块蜂窝板.obj"),
    ("221 后面板蜂窝板（错缝）", "D:/moi_capture/back_plate.stp",
     "D:/moi_capture/batch_rerun/221_后面板蜂窝板.obj"),
    ("04 后面板（平板）", "D:/moi_capture/p04.stp",
     "D:/moi_capture/batch_rerun/04_后面板.obj"),
]

ARGS = ["--polygon-mode", "ngons", "--retain-ratio", "1", "--angle", "12",
        "--surface-angle", "12", "--overwrite"]


def run(command):
    return subprocess.run(command, capture_output=True, text=True, cwd=str(ROOT))


def main():
    out_dir = Path(tempfile.mkdtemp(prefix="bench-"))
    print("%-26s %10s %8s  %s" % ("part", "faces", "score", "detail"))
    for name, step, ref in PARTS:
        if not Path(step).is_file() or not Path(ref).is_file():
            print("%-26s %10s %8s  missing fixture" % (name, "-", "-"))
            continue
        target = out_dir / (Path(step).stem + ".fbx")
        made = run([str(PYTHON), "-m", "forgebridge.convert", step, str(target)] + ARGS)
        if not target.is_file():
            print("%-26s %10s %8s  convert failed" % (name, "-", "-"))
            print(made.stderr.strip().splitlines()[-1:])
            continue
        scored = run([str(PYTHON), str(HERE / "ring_match_auto.py"), str(target), ref, "1000"])
        lines = [l for l in scored.stdout.splitlines() if l.startswith(("total", "ours ", "axis"))]
        faces = next((l.split()[1] for l in lines if l.startswith("ours ")), "?")
        total = next((l for l in lines if l.startswith("total")), "total ?")
        detail = " | ".join(l.strip() for l in lines if l.startswith("axis"))
        print("%-26s %10s %8s  %s" % (name, faces, total.replace("total ", ""), detail))


main()
