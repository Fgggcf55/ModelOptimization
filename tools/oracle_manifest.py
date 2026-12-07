"""Inventory the MoI reference meshes so a fixture can be chosen without guessing.

The oracle directory holds 170-odd `.stp`/`.obj` pairs, but a *fixture* needs
three things together: the source STEP, MoI's own export at a named parameter
set, and an owner table binding each MoI polygon to a CAD face (that binding is
what makes per-face comparison possible at all).  Only Hull4 has all three at
every angle today, which is why every conclusion so far is fitted to one part.

    ./runtime/python.exe tools/oracle_manifest.py           # table + markdown
    ./runtime/python.exe tools/oracle_manifest.py --all     # include unpaired

Writes `tests/_scratch/_out/oracle-manifest.md` and prints the shortlist.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "_scratch" / "_out"
ORACLE = pathlib.Path(r"D:\moi_capture\_oracle")


def obj_stats(path):
    verts = faces = tris = 0
    try:
        with open(path, encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                if line.startswith("v "):
                    verts += 1
                elif line.startswith("f "):
                    parts = line.split()
                    faces += 1
                    tris += max(0, len(parts) - 3)
    except OSError:
        return 0, 0, 0
    return verts, faces, tris


def source_of(obj_stem, steps):
    """Which .stp this export came from.

    The oracle is not a 1:1 pairing: a source is exported several times
    (``hull4.stp`` -> ``hull4_moi.obj`` / ``hull4_moi30.obj`` / ...), and the MoI
    exports carry no STEP of their own.  The longest step stem that prefixes the
    export name is the source; an exact match wins outright.
    """
    if obj_stem in steps:
        return obj_stem
    best = ""
    for stem in steps:
        if obj_stem.startswith(stem) and len(stem) > len(best):
            best = stem
    return best


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not ORACLE.is_dir():
        print("!! oracle dir missing: %s" % ORACLE)
        return 1
    owners = {p.stem.lower(): p for p in OUT.glob("moi_owner*.json")}
    steps = {p.stem for p in ORACLE.glob("*.stp")}
    rows = []
    for obj in sorted(ORACLE.glob("*.obj")):
        stem = obj.stem
        owner = owners.get(("moi_owner_" + stem).lower())
        if owner is None and stem.lower() == "hull4_moi":
            owner = owners.get("moi_owner")  # the 12-degree binding has no suffix
        verts, faces, tris = obj_stats(obj)
        source = source_of(stem, steps)
        rows.append({
            "stem": stem,
            "obj": obj.name,
            "source": source,
            "source_mb": round((ORACLE / (source + ".stp")).stat().st_size / 1e6, 2) if source else 0.0,
            "verts": verts,
            "faces": faces,
            "tris": tris,
            "owner": owner.name if owner else "",
        })
    paired = [r for r in rows if r["source"]]
    ready = [r for r in paired if r["owner"]]
    print("%d .obj, %d with a source .stp, %d with an owner table\n"
          % (len(rows), len(paired), len(ready)))
    shown = rows if "--all" in sys.argv else paired
    shown.sort(key=lambda r: r["faces"] or 10 ** 9)
    print("%-20s %-16s %7s %7s %7s  %s" % ("obj stem", "source .stp", "verts", "faces", "tris", "owner"))
    for r in shown:
        print("%-20s %-16s %7d %7d %7d  %s"
              % (r["stem"][:20], r["source"][:16], r["verts"], r["faces"], r["tris"], r["owner"]))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "oracle-manifest.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# MoI reference manifest", "",
             "%d .obj, %d with a source .stp, %d with an owner binding." % (len(rows), len(paired), len(ready)), "",
             "| obj stem | source .stp | verts | faces | tris | owner table |", "|---|---|---|---|---|---|"]
    for r in shown:
        lines.append("| %s | %s | %d | %d | %d | %s |"
                     % (r["stem"], r["source"] or "-", r["verts"], r["faces"], r["tris"], r["owner"] or "-"))
    (OUT / "oracle-manifest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n-> %s" % (OUT / "oracle-manifest.md"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
