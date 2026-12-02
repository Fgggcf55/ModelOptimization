"""Import the big assembly for its tree names only: does NAUO survive into a row?

    python tests/_scratch/name_probe.py [step] 

Writes the per-part .xbf definitions into a throw-away folder (that is how the
real import works) and prints the names the tree would show.
"""
import sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

SOURCE = sys.argv[1] if len(sys.argv) > 1 else r"C:/Users/12345/Desktop/USSnathonjames01assem.STEP"


def main():
    from forgebridge.cad_source import describe_assembly
    folder = Path(tempfile.mkdtemp(prefix="names-"))
    start = time.perf_counter()
    rows, elapsed = describe_assembly(Path(SOURCE), folder, lambda *a, **k: None)
    print("rows %d  read %.1fs  total %.1fs  folder %s"
          % (len(rows), elapsed, time.perf_counter() - start, folder))
    nauo = [r for r in rows if r["name"].startswith("NAUO")]
    print("rows still named NAUO:", len(nauo))
    for r in nauo[:8]:
        print("   ", r["name"], "| ref", r["reference_name"])
    hull = [r for r in rows if r["name"].startswith("Hull4")]
    print("Hull4 rows:", [(r["id"], r["name"], r["definition"], r["parent"]) for r in hull])
    blank = [r for r in rows if r["name"].startswith("部件 ")]
    print("fallback-named rows:", len(blank), [r["name"] for r in blank[:6]])
    from collections import Counter
    dup = Counter(r["name"] for r in rows)
    print("names used more than once:", [(n, c) for n, c in dup.most_common(6) if c > 1])


if __name__ == "__main__":
    main()
