"""Query the decompiled corpora without starting Ghidra.

Every REA round before this one paid a Ghidra import for a question that the
corpus already answers: the `.c` files are plain text named by address, and a
call appears in them as ``FUN_<address>``.  So "who calls this function" is a
text search, and it runs in seconds instead of minutes.

    python tools/xref.py find <regex> [--corpus nmt|lib|all] [--limit N]
    python tools/xref.py callers <address> [--corpus nmt|lib|all]
    python tools/xref.py show <address> [--lines N]
    python tools/xref.py offsets <address> <0xNN> [0xNN ...]

`find` matches the function *name* line, which is the fast way to turn a symbol
from the 06 spec into an address.  `callers` looks for direct calls only: a
virtual or imported call shows up as a computed target and needs `iat_xref.py`
plus the import slot instead.
"""
import argparse
import pathlib
import re
import sys

CORPORA = {
    "nmt": (pathlib.Path(r"D:\工具\rea-moi\nmt-decomp\functions"), "NMTLib (named)"),
    "lib": (pathlib.Path(r"D:\工具\rea-moi\all-decomp\functions"), "moi_lib (unnamed)"),
}
NAME = re.compile(r"^// name: (.+)$", re.M)


def files(which):
    for key, (root, label) in CORPORA.items():
        if which not in ("all", key):
            continue
        if not root.is_dir():
            print("!! corpus missing: %s" % root, file=sys.stderr)
            continue
        for path in sorted(root.iterdir()):
            if path.suffix == ".c":
                yield key, label, path


def read(path):
    return path.read_text(encoding="utf-8", errors="replace")


def name_of(text, fallback):
    m = NAME.search(text)
    return m.group(1) if m else fallback


def find(pattern, which, limit):
    rx = re.compile(pattern, re.I)
    hits = 0
    for _key, label, path in files(which):
        text = read(path)
        name = name_of(text, path.stem)
        if rx.search(name) or rx.search(path.stem):
            print("%-12s %-46s %s" % (path.stem, name[:46], label))
            hits += 1
            if hits >= limit:
                print("... stopping at %d" % limit)
                return 0
    print("# %d name matches" % hits)
    return 0


def callers(address_or_name, which):
    """Who calls this function.

    A named call is rendered as ``IwSurface::FindTessellationSplits`` with the
    argument list on the following line, so the needle must be the *qualified*
    name and must not require a ``(``; an unnamed callee appears as
    ``FUN_<address>(...)``.  A virtual call is a computed target and is invisible
    here -- use ``iat_xref.py`` plus the import slot for those.
    """
    needles = []
    skip = None
    label = address_or_name
    if address_or_name.lower().startswith("0x"):
        text_addr = address_or_name.lower().replace("0x", "")
        needles.append(re.escape("FUN_%s" % text_addr))
        for _key, _lab, path in files("all"):
            if path.stem.lower().endswith(text_addr):
                skip = path
                name = name_of(read(path), "")
                if name and not name.startswith("FUN_"):
                    # Ghidra qualifies a callee in some call sites and not in
                    # others ("IwSurface::FindTessellationSplits" here,
                    # "SubdivideByBlock(...)" there), so the short name is the
                    # only form that catches both; \b keeps SubdivideNode from
                    # matching SubdivideNodeFast.
                    short = name.split("::")[-1]
                    needles.append(r"\b%s\b" % re.escape(short))
                    label = "%s %s" % (address_or_name, name)
                break
    else:
        needles.append(r"\b%s\b" % re.escape(address_or_name))
    rx = re.compile("|".join(needles))
    hits = 0
    for _key, _corpus, path in files(which):
        if skip is not None and path == skip:
            continue
        text = read(path)
        found = rx.findall(text)
        if not found:
            continue
        line = next(ln.strip() for ln in text.splitlines() if rx.search(ln))
        print("%-12s %-44s x%-3d %s" % (path.stem, name_of(text, path.stem)[:44], len(found), line[:60]))
        hits += 1
    print("# %d callers of %s" % (hits, label))
    return 0 if hits else 1


def show(address, lines):
    want = address.lower()
    for _key, _label, path in files("all"):
        if path.stem.lower().endswith(want.replace("0x", "")):
            text = read(path)
            head = [ln for ln in text.splitlines() if ln.startswith("//")]
            body = [ln for ln in text.splitlines() if not ln.startswith("//")]
            print("\n".join(head[:8]))
            print("\n".join(body[:lines]))
            return 0
    print("!! not found: %s" % address, file=sys.stderr)
    return 1


def offsets(address, wanted):
    want = address.lower().replace("0x", "")
    targets = [w.lower() for w in wanted]
    for _key, _label, path in files("all"):
        if not path.stem.lower().endswith(want):
            continue
        text = read(path)
        print("== %s  %s" % (path.stem, name_of(text, path.stem)))
        for offset in targets:
            hits = [ln.strip() for ln in text.splitlines()
                    if re.search(r"\+\s*%s\)" % re.escape(offset), ln, re.I)]
            print("  +%s: %d mention(s)" % (offset, len(hits)))
            for line in hits[:12]:
                print("     " + line[:110])
        return 0
    print("!! not found: %s" % address, file=sys.stderr)
    return 1


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=("find", "callers", "show", "offsets"))
    ap.add_argument("args", nargs="+")
    ap.add_argument("--corpus", default="all", choices=("nmt", "lib", "all"))
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--lines", type=int, default=60)
    ns = ap.parse_args()
    if ns.command == "find":
        return find(ns.args[0], ns.corpus, ns.limit)
    if ns.command == "callers":
        return callers(ns.args[0], ns.corpus)
    if ns.command == "show":
        return show(ns.args[0], ns.lines)
    return offsets(ns.args[0], ns.args[1:])


if __name__ == "__main__":
    sys.exit(main())
